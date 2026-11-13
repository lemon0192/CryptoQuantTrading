"""Tests for P8-D Viewport culling, LTTB/OHLC downsampling, GPU SceneGraph FinancialPlotItem & ChartsView."""

from __future__ import annotations

import os
import time
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui import (
    BacktestRunConfig,
    BacktestViewModel,
    build_strategy_comparison_rows,
    downsample_lttb,
    downsample_ohlc,
    frame_from_backtest_output,
)
from cryptoquanttrading.ui.chart_viewport import RenderPoint
from phase12_helpers import BASE, MARKET, TF, batch, candle


def _seed_snapshot(data_dir: Path, closes: list[str], *, start_offset: int = 0) -> str:
    cat = SQLiteCatalog(data_dir)
    bars = [candle(idx + start_offset, price=c) for idx, c in enumerate(closes)]
    cat.save_batch(MARKET, TF, batch(*bars))
    start_ts = BASE + TF.duration * start_offset
    end_ts = start_ts + TF.duration * len(closes)
    record, _ = create_snapshot(cat, MARKET, TF, start_ts, end_ts)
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
        app = QGuiApplication(["pytest-ui-charts"])
    return app, QCoreApplication, QObject


def test_ohlc_and_lttb_downsampling_preserve_extrema_and_bounds() -> None:
    candles = []
    points = []
    for idx in range(1_500):
        px = "500.00" if idx == 412 else ("50.00" if idx == 987 else f"{100 + (idx % 30):.2f}")
        c = candle(idx, price=px)
        candles.append(c)
        val = 15_000.0 if idx == 611 else (8_000.0 if idx == 1_205 else 10_000.0 + (idx % 40))
        points.append(RenderPoint(x_pos=idx, timestamp_ms=idx * 60_000, value_f=val, exact_text=f"{val:.2f}"))

    down_bars = downsample_ohlc(candles, max_bars=120)
    assert len(down_bars) == 120
    assert max(b.high_f for b in down_bars) >= 500.0
    assert min(b.low_f for b in down_bars) <= 50.0
    assert down_bars[0].open_f == float(candles[0].open)
    assert down_bars[-1].close_f == float(candles[-1].close)

    down_pts = downsample_lttb(points, max_points=120)
    assert len(down_pts) == 120
    assert down_pts[0] == points[0]
    assert down_pts[-1] == points[-1]
    assert any(p.value_f == 15_000.0 for p in down_pts)
    assert any(p.value_f == 8_000.0 for p in down_pts)


def test_frame_from_backtest_output_ledger_parity_and_comparison_warnings(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap1 = _seed_snapshot(
        data_dir,
        ["100", "98", "96", "105", "112", "118", "110", "124", "130", "126", "135"],
    )
    snap2 = _seed_snapshot(
        data_dir,
        ["200", "205", "202", "210", "215", "220"],
        start_offset=20,
    )
    vm = BacktestViewModel(data_dir)
    out_a = vm.run_backtest(
        BacktestRunConfig.from_strings(
            snapshot_id=snap1,
            strategy_id="sma_cross",
            parameters_text="fast_period=2, slow_period=4",
            initial_cash="10000",
            fee_bps="10",
            slippage_bps="5",
        )
    )
    out_b = vm.run_backtest(
        BacktestRunConfig.from_strings(
            snapshot_id=snap1,
            strategy_id="buy_and_hold",
            initial_cash="10000",
            fee_bps="10",
            slippage_bps="5",
        )
    )

    frame = frame_from_backtest_output(out_a)
    assert frame.total_bars_available == 11
    assert frame.latest_equity_text == str(out_a.backtest.final_equity)
    assert frame.max_drawdown_text == f"{(out_a.report.drawdown.max_drawdown * Decimal('100')):.2f}%"
    assert frame.cumulative_return_text == f"{(out_a.report.returns.cumulative_return * Decimal('100')):.2f}%"
    assert len(frame.markers) == len(out_a.backtest.fills)
    for marker, fill in zip(frame.markers, out_a.backtest.fills, strict=True):
        assert marker.fill_id == fill.fill_id
        assert marker.price_text == str(fill.fill_price)

    rows_same, warns_same = build_strategy_comparison_rows([out_a, out_b])
    assert len(rows_same) == 2
    assert warns_same == []

    out_diff = vm.run_backtest(
        BacktestRunConfig.from_strings(
            snapshot_id=snap2,
            strategy_id="buy_and_hold",
            initial_cash="5000",
            fee_bps="25",
            slippage_bps="0",
        )
    )
    _, warns_diff = build_strategy_comparison_rows([out_a, out_diff])
    assert len(warns_diff) == 3
    assert any("different snapshots" in w for w in warns_diff)
    assert any("different initial capital" in w for w in warns_diff)
    assert any("different fee/slippage" in w for w in warns_diff)


def test_financial_plot_item_scenegraph_and_lookup_no_rebuild(tmp_path: Path) -> None:
    _require_qt()
    from cryptoquanttrading.ui.chart_scenegraph import FinancialPlotItem, _render_item_once

    data_dir = tmp_path / "data"
    snap = _seed_snapshot(data_dir, ["100", "105", "102", "110", "115", "120", "118", "128"])
    out = BacktestViewModel(data_dir).run_backtest(
        BacktestRunConfig.from_strings(
            snapshot_id=snap,
            strategy_id="sma_cross",
            parameters_text="fast_period=2, slow_period=3",
        )
    )
    frame = frame_from_backtest_output(out)

    for kind in ("candles", "equity", "drawdown"):
        item = FinancialPlotItem()
        item.plotKind = kind
        item.set_frame(frame)
        root = _render_item_once(item, 640.0, 280.0)
        assert root is not None
        assert root.childCount() == 4
        assert item.renderedBarCount == 8
        info = item.lookupAtX(320.0)
        assert info["valid"] is True
        # Verify vertices are actually written into C++ QSGGeometry (not dropped via copy mutation).
        first_child = root.firstChild()
        assert first_child is not None
        geom = first_child.geometry()
        pts = geom.vertexDataAsPoint2D()
        assert len(pts) >= 3
        assert any(0.0 < pt.x <= 640.0 and 0.0 <= pt.y <= 280.0 for pt in pts)

        # Collapsing size clears cached SG nodes cleanly and re-rendering recreates them safely.
        assert _render_item_once(item, 0.0, 0.0) is None
        root2 = _render_item_once(item, 640.0, 280.0)
        assert root2 is not None
        assert root2.childCount() == 4


def test_qml_charts_view_zoom_pan_run_switch_and_comparison(tmp_path: Path) -> None:
    _, qcore, qobject = _require_qt()
    from cryptoquanttrading.ui.bridge import ResearchAppController, create_qml_engine

    cfg_app = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    closes = [str(100 + (i % 15)) for i in range(40)]
    snap = _seed_snapshot(cfg_app.data_dir, closes)

    ctrl = ResearchAppController(config=cfg_app)
    engine, _ = create_qml_engine(config=cfg_app, controller=ctrl)
    try:
        win = engine.rootObjects()[0]
        ctrl.selectTab(2)
        qcore.processEvents()

        candle_plot = win.findChild(qobject, "gpuCandlePlot")
        equity_plot = win.findChild(qobject, "gpuEquityPlot")
        dd_plot = win.findChild(qobject, "gpuDrawdownPlot")
        summary_txt = win.findChild(qobject, "chartsLedgerSummaryText")
        warn_txt = win.findChild(qobject, "comparisonWarningText")
        assert candle_plot is not None
        assert equity_plot is not None
        assert dd_plot is not None
        assert summary_txt is not None
        assert warn_txt is not None

        def _wait_ready() -> None:
            deadline = time.monotonic() + 5.0
            while ctrl.busy and time.monotonic() < deadline:
                qcore.processEvents()
                time.sleep(0.01)

        ctrl.backtest.executeBacktest(snap, "buy_and_hold", "", "1", "10000", "10", "5", False)
        _wait_ready()
        first_run_id = ctrl.charts.activeRunId
        assert first_run_id != ""
        assert candle_plot.property("renderedBarCount") == 40
        assert equity_plot.property("renderedBarCount") == 40
        assert dd_plot.property("renderedBarCount") == 40
        assert warn_txt.property("visible") is False

        # Zoom in -> fewer visible bars; pan left -> window shifts; reset -> restores full range
        ctrl.charts.zoomFactor(0.4)
        qcore.processEvents()
        zoomed_count = candle_plot.property("renderedBarCount")
        assert 8 <= zoomed_count < 40
        prev_range = ctrl.charts.visibleBarRangeText
        ctrl.charts.panBars(-8)
        assert ctrl.charts.visibleBarRangeText != prev_range
        ctrl.charts.resetZoom()
        assert candle_plot.property("renderedBarCount") == 40

        # Second run with mismatched initial cash populates comparison table + fairness warning
        ctrl.backtest.executeBacktest(snap, "sma_cross", "fast_period=2, slow_period=5", "1", "20000", "10", "5", False)
        _wait_ready()
        assert len(ctrl.charts.comparisonRows) == 2
        assert ctrl.charts.activeRunId != first_run_id
        assert warn_txt.property("visible") is True
        assert "초기 자본금" in warn_txt.property("text")

        # Switching back to first run updates ledger summary text deterministically
        ctrl.charts.selectRun(first_run_id)
        qcore.processEvents()
        assert ctrl.charts.activeRunId == first_run_id
        assert ctrl.charts.latestEquityText in summary_txt.property("text")
    finally:
        ctrl.shutdown()
        del engine
