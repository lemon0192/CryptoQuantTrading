"""Tests for P8-F BlindReplayViewModel, anti-leak GPU axes, lock-before-reveal & BlindReplayView QML."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import SimulationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui import BlindReplayViewModel, UIStatusKind
from phase12_helpers import BASE, MARKET, TF, batch, candle


def _seed_snapshot(data_dir: Path, closes: list[str]) -> str:
    cat = SQLiteCatalog(data_dir)
    bars = [candle(idx, price=c) for idx, c in enumerate(closes)]
    cat.save_batch(MARKET, TF, batch(*bars))
    record, _ = create_snapshot(cat, MARKET, TF, BASE, BASE + TF.duration * len(closes))
    return str(record["id"])


def _require_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QCoreApplication, QObject
        from PySide6.QtGui import QGuiApplication
    except ImportError as exc:
        if os.environ.get("CQT_REQUIRE_UI_DEPS") == "1":
            pytest.fail(f"PySide6-Essentials is required when CQT_REQUIRE_UI_DEPS=1: {exc}")
        pytest.skip(f"PySide6-Essentials not installed: {exc}")
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(["pytest-ui-blind-replay"])
    return app, QCoreApplication, QObject


def test_blind_replay_zero_future_axis_or_indicator_leak_on_future_spike(tmp_path: Path) -> None:
    _require_qt()
    from cryptoquanttrading.ui.chart_scenegraph import FinancialPlotItem

    dir_base = tmp_path / "base"
    dir_spike = tmp_path / "spike"
    snap_base = _seed_snapshot(dir_base, ["100", "102", "104", "103", "105", "106", "107", "108"])
    snap_spike = _seed_snapshot(dir_spike, ["100", "102", "104", "103", "99999", "88888", "77777", "66666"])

    vm_base = BlindReplayViewModel(dir_base)
    vm_spike = BlindReplayViewModel(dir_spike)
    st_base = vm_base.start_session(
        snapshot_id=snap_base,
        initial_revealed_bars=4,
        blind_mode=True,
        blind_label="MASKED-TOKEN-X",
    )
    st_spike = vm_spike.start_session(
        snapshot_id=snap_spike,
        initial_revealed_bars=4,
        blind_mode=True,
        blind_label="MASKED-TOKEN-X",
    )

    plot_base = FinancialPlotItem()
    plot_spike = FinancialPlotItem()
    plot_base.set_frame(st_base.chart_frame)
    plot_spike.set_frame(st_spike.chart_frame)

    # Identical PlotItem bounds, rendered bar count, SMA, and masked display despite 1000x future spike
    assert plot_base.renderedBarCount == 4
    assert plot_spike.renderedBarCount == 4
    assert plot_base.axisMin == plot_spike.axisMin
    assert plot_base.axisMax == plot_spike.axisMax
    assert st_base.chart_frame == st_spike.chart_frame
    assert st_base.sma_fast_text == st_spike.sma_fast_text
    assert st_base.sma_slow_text == st_spike.sma_slow_text
    assert st_base.masked_display == st_spike.masked_display
    assert st_base.masked_display["symbol"] == "MASKED-TOKEN-X"
    assert str(st_base.masked_display["as_of"]).startswith("2000-01-01")
    assert st_base.masked_display["remaining_steps"] == 4


def test_blind_replay_qml_lock_before_reveal_and_post_reveal_seal(tmp_path: Path) -> None:
    _, qcore, qobject = _require_qt()
    from cryptoquanttrading.ui.bridge import ResearchAppController, create_qml_engine

    cfg_app = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    snap = _seed_snapshot(cfg_app.data_dir, ["100", "102", "104", "105", "112", "118", "124"])

    ctrl = ResearchAppController(config=cfg_app)
    engine, _ = create_qml_engine(config=cfg_app, controller=ctrl)
    try:
        win = engine.rootObjects()[0]
        ctrl.selectTab(4)
        qcore.processEvents()

        plot = win.findChild(qobject, "blindCandlePlot")
        score_txt = win.findChild(qobject, "blindScorecardText")
        assert plot is not None
        assert score_txt is not None

        ctrl.blindReplay.startReplay(snap, 4, True, "BLIND-ASSET-01")
        deadline = time.monotonic() + 5.0
        while ctrl.busy and time.monotonic() < deadline:
            qcore.processEvents()
            time.sleep(0.01)

        assert ctrl.blindReplay.phase == "awaiting_prediction_lock"
        assert plot.property("renderedBarCount") == 4
        assert ctrl.blindReplay.maskedDisplay["symbol"] == "BLIND-ASSET-01"

        # Trying to reveal next bar BEFORE locking forecast is blocked safely
        ctrl.blindReplay.revealNextBar()
        assert ctrl.statusKind == UIStatusKind.ERROR.value
        assert "must lock pre-outcome prediction" in ctrl.statusDetail
        ctrl.clearStatus()

        # Lock prediction -> now advancing reveals bar 5 and permanently seals fc-step4
        ctrl.blindReplay.lockPrediction(
            "fc-step4",
            "0.70",
            "0.20",
            "0.10",
            "Drops below 102",
            "Momentum continuation expected",
        )
        assert ctrl.blindReplay.phase == "locked_ready_to_reveal"

        ctrl.blindReplay.revealNextBar()
        qcore.processEvents()
        assert plot.property("renderedBarCount") == 5
        assert ctrl.blindReplay.phase == "awaiting_prediction_lock"
        assert len(ctrl.blindReplay.predictions) == 1
        assert ctrl.blindReplay.predictions[0]["sealed"] is True
        assert ctrl.blindReplay.predictions[0]["realized_outcome"] == "up"
        assert ctrl.blindReplay.scorecard["evaluated_count"] == 1
        assert "Evaluated=1" in score_txt.property("text")

        # Attempting to re-lock or overwrite sealed prediction is rejected
        ctrl.blindReplay.lockPrediction(
            "fc-step4",
            "0.10",
            "0.80",
            "0.10",
            "Tamper attempt",
            "Post-reveal rewrite attempt",
        )
        assert ctrl.statusKind == UIStatusKind.ERROR.value
        with pytest.raises(SimulationError):
            ctrl.blindReplay._vm.verify_sealed_immutable("fc-step4")
    finally:
        ctrl.shutdown()
        del engine
