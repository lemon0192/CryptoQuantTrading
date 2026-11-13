"""Tests for P8-C BacktestViewModel parity, cooperative cancellation, and BacktestView QML."""

from __future__ import annotations

import os
import time
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.data.analytics import run_snapshot_report
from cryptoquanttrading.data.backtest import run_snapshot_backtest
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui import (
    BacktestRunConfig,
    BacktestViewModel,
    CancellationToken,
    TaskCancelledError,
    UIStatusKind,
)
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
        app = QGuiApplication(["pytest-ui-backtest"])
    return app, QCoreApplication, QObject


def test_backtest_viewmodel_matches_snapshot_backtest_and_report_parity(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap_id = _seed_snapshot(
        data_dir,
        ["100.00", "102.00", "98.00", "105.00", "112.00", "118.00", "115.00", "122.00"],
    )
    vm = BacktestViewModel(data_dir)
    strategies = vm.list_strategies()
    assert any(s["strategy_id"] == "sma_cross" for s in strategies)

    progress_seen: list[int] = []
    cfg = BacktestRunConfig.from_strings(
        snapshot_id=snap_id,
        strategy_id="sma_cross",
        parameters_text="fast_period=2, slow_period=4",
        initial_cash="10000",
        fee_bps="10",
        slippage_bps="5",
        include_stress=True,
    )
    out = vm.run_backtest(
        cfg,
        progress_cb=lambda cur, _tot, _msg: progress_seen.append(cur),
    )
    assert progress_seen and progress_seen[-1] == 8

    cat = SQLiteCatalog(data_dir)
    expected_bt = run_snapshot_backtest(
        cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 2, "slow_period": 4},
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
    )
    expected_rep = run_snapshot_report(
        cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 2, "slow_period": 4},
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        include_stress=True,
    )

    assert out.backtest.final_equity == expected_bt.final_equity
    assert out.backtest.total_fees == expected_bt.total_fees
    assert out.backtest.fills == expected_bt.fills
    assert out.report.returns.cumulative_return == expected_rep.returns.cumulative_return
    assert out.report.drawdown.max_drawdown == expected_rep.drawdown.max_drawdown
    assert len(out.report.stress_scenarios) == len(expected_rep.stress_scenarios)


def test_backtest_viewmodel_cancels_mid_run_without_corrupting_catalog(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap_id = _seed_snapshot(data_dir, ["100", "101", "102", "103", "104", "105"])
    vm = BacktestViewModel(data_dir)
    cfg = BacktestRunConfig.from_strings(snapshot_id=snap_id, strategy_id="buy_and_hold")

    token = CancellationToken()

    def _abort_on_second(cur: int, _tot: int, _msg: str) -> None:
        if cur >= 2:
            token.cancel()

    with pytest.raises(TaskCancelledError):
        vm.run_backtest(cfg, token=token, progress_cb=_abort_on_second)

    # Snapshot ledger remains verified and completely readable after cancellation
    assert len(SQLiteCatalog(data_dir).list_snapshots()) == 1


def test_qml_backtest_view_runs_in_background_and_handles_invalid_inputs(tmp_path: Path) -> None:
    _, qcore, qobject = _require_qt()
    from cryptoquanttrading.ui.bridge import ResearchAppController, create_qml_engine

    cfg_app = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    snap_id = _seed_snapshot(cfg_app.data_dir, ["100", "105", "110", "120", "115", "125"])

    ctrl = ResearchAppController(config=cfg_app)
    engine, _ = create_qml_engine(config=cfg_app, controller=ctrl)
    try:
        win = engine.rootObjects()[0]
        ctrl.selectTab(1)
        qcore.processEvents()

        final_eq_text = win.findChild(qobject, "btFinalEquityText")
        assert final_eq_text is not None

        # Invalid numeric config fails gracefully cleanly into error status
        ctrl.backtest.executeBacktest(
            snap_id,
            "buy_and_hold",
            "",
            "not-a-number",
            "10000",
            "10",
            "5",
            False,
        )
        assert ctrl.statusKind == UIStatusKind.ERROR.value
        ctrl.clearStatus()

        # Valid async backtest
        ctrl.backtest.executeBacktest(
            snap_id,
            "buy_and_hold",
            "",
            "1",
            "10000",
            "10",
            "5",
            False,
        )
        deadline = time.monotonic() + 5.0
        while (ctrl.busy or not ctrl.backtest.runHistory) and time.monotonic() < deadline:
            qcore.processEvents()
            time.sleep(0.01)

        assert ctrl.statusKind == UIStatusKind.READY.value
        assert len(ctrl.backtest.runHistory) == 1
        assert final_eq_text.property("text") == ctrl.backtest.summaryMetrics["final_equity"]
    finally:
        ctrl.shutdown()
        del engine
