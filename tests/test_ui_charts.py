"""Tests for P8-D Viewport culling, LTTB/OHLC downsampling & comparison rows."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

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
