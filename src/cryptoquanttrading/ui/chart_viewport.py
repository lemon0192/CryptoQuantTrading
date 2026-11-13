"""Viewport culling, OHLC/LTTB downsampling, and ledger-exact chart frames (P8-D / P8-F)."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from cryptoquanttrading.core.backtest import EquityPoint, Fill, OrderSide
from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.ui.backtest_vm import BacktestRunOutput


@dataclass(frozen=True, slots=True)
class RenderCandle:
    """Display-ready OHLC bar after viewport windowing and optional aggregation."""

    open_ms: int
    open_f: float
    high_f: float
    low_f: float
    close_f: float
    bullish: bool


@dataclass(frozen=True, slots=True)
class RenderMarker:
    """Buy/sell fill marker anchored cleanly to ledger price and bar index."""

    bar_pos: int
    timestamp_ms: int
    price_f: float
    is_buy: bool
    fill_id: str
    qty_text: str
    price_text: str
    fee_text: str


@dataclass(frozen=True, slots=True)
class RenderPoint:
    """Single scalar point on equity or drawdown curve."""

    x_pos: int
    timestamp_ms: int
    value_f: float
    exact_text: str


@dataclass(frozen=True, slots=True)
class ChartFrame:
    """Strictly clipped chart snapshot matching exact underlying ledger metrics."""

    total_bars_available: int
    window_start: int
    window_end: int
    candles: tuple[RenderCandle, ...]
    markers: tuple[RenderMarker, ...]
    equity_points: tuple[RenderPoint, ...]
    drawdown_points: tuple[RenderPoint, ...]
    min_price: float
    max_price: float
    min_equity: float
    max_equity: float
    max_drawdown_pct: float
    latest_equity_text: str
    max_drawdown_text: str
    cumulative_return_text: str
    blind_cutoff_applied: bool = False
    visible_until_iso: str = ""


def _to_ms(dt: datetime) -> int:
    return round(dt.timestamp() * 1000)


def downsample_ohlc(
    candles: Sequence[Candle],
    *,
    max_bars: int = 320,
) -> tuple[RenderCandle, ...]:
    """Aggregate candles into `max_bars` OHLC-preserving buckets without losing extrema."""
    if max_bars < 2:
        raise ValidationError("max_bars must be >= 2")
    n = len(candles)
    if n == 0:
        return ()
    if n <= max_bars:
        return tuple(
            RenderCandle(
                open_ms=_to_ms(c.open_time),
                open_f=float(c.open),
                high_f=float(c.high),
                low_f=float(c.low),
                close_f=float(c.close),
                bullish=c.close >= c.open,
            )
            for c in candles
        )

    out: list[RenderCandle] = []
    step = n / max_bars
    for bucket in range(max_bars):
        lo_idx = int(bucket * step)
        hi_idx = min(n, int((bucket + 1) * step))
        if hi_idx <= lo_idx:
            hi_idx = min(n, lo_idx + 1)
        chunk = candles[lo_idx:hi_idx]
        first = chunk[0]
        last = chunk[-1]
        hi = max(float(c.high) for c in chunk)
        lo = min(float(c.low) for c in chunk)
        open_f = float(first.open)
        close_f = float(last.close)
        out.append(
            RenderCandle(
                open_ms=_to_ms(first.open_time),
                open_f=open_f,
                high_f=hi,
                low_f=lo,
                close_f=close_f,
                bullish=close_f >= open_f,
            )
        )
    return tuple(out)


def downsample_lttb(
    points: Sequence[RenderPoint],
    *,
    max_points: int = 320,
) -> tuple[RenderPoint, ...]:
    """Largest-Triangle-Three-Buckets downsampling preserving visual curve extrema."""
    if max_points < 3:
        raise ValidationError("max_points must be >= 3")
    n = len(points)
    if n <= max_points:
        return tuple(points)

    sampled: list[RenderPoint] = [points[0]]
    bucket_size = (n - 2) / (max_points - 2)
    a_idx = 0
    for i in range(max_points - 2):
        avg_start = int((i + 1) * bucket_size) + 1
        avg_end = min(int((i + 2) * bucket_size) + 1, n)
        if avg_end <= avg_start:
            avg_end = min(n, avg_start + 1)
        avg_len = max(1, avg_end - avg_start)
        avg_x = sum(p.x_pos for p in points[avg_start:avg_end]) / avg_len
        avg_y = sum(p.value_f for p in points[avg_start:avg_end]) / avg_len

        range_start = int(i * bucket_size) + 1
        range_end = min(int((i + 1) * bucket_size) + 1, n - 1)
        if range_end <= range_start:
            range_end = range_start + 1

        ax = float(points[a_idx].x_pos)
        ay = points[a_idx].value_f
        best_area = -1.0
        best_idx = range_start
        for idx in range(range_start, range_end):
            bx = float(points[idx].x_pos)
            by = points[idx].value_f
            area = abs((ax - avg_x) * (by - ay) - (ax - bx) * (avg_y - ay)) * 0.5
            if area > best_area:
                best_area = area
                best_idx = idx
        sampled.append(points[best_idx])
        a_idx = best_idx

    sampled.append(points[-1])
    return tuple(sampled)


def _pad_bounds(low: float, high: float) -> tuple[float, float]:
    span = high - low
    if span <= 1e-12:
        margin = max(abs(high) * 0.02, 1.0)
        return low - margin, high + margin
    margin = span * 0.06
    return low - margin, high + margin


def _nearest_ms_index(ms_points: Sequence[int], target_ms: int) -> int:
    """Return index of nearest timestamp using O(log M) binary search with lower-index tie break."""
    hi = bisect_left(ms_points, target_ms)
    if hi <= 0:
        return 0
    if hi >= len(ms_points):
        return len(ms_points) - 1
    lo = hi - 1
    return lo if (target_ms - ms_points[lo]) <= (ms_points[hi] - target_ms) else hi


def build_chart_frame(
    candles: Sequence[Candle],
    *,
    fills: Sequence[Fill] = (),
    equity_curve: Sequence[EquityPoint] = (),
    drawdown_series: Sequence[tuple[datetime, Decimal]] = (),
    window_start: int | None = None,
    window_end: int | None = None,
    max_bars: int = 240,
    visible_until: datetime | None = None,
    _skip_summary_metrics: bool = False,
) -> ChartFrame:
    """Slice strictly visible causal range, compute isolated axis bounds, and downsample cleanly.

    Notice: If `visible_until` is set, bars/fills/equity/drawdown AFTER `visible_until`
    are stripped BEFORE calculating `min_price`/`max_price`/`min_equity`/`max_equity`,
    preventing any visual axis-scale future leak (P8-F).
    """
    if len(candles) <= 1 or all(
        candles[idx].open_time <= candles[idx + 1].open_time for idx in range(len(candles) - 1)
    ):
        ordered_candles = tuple(candles) if not isinstance(candles, tuple) else candles
    else:
        ordered_candles = tuple(sorted(candles, key=lambda c: c.open_time))
    if visible_until is not None:
        ordered_candles = tuple(c for c in ordered_candles if c.close_time <= visible_until)

    total = len(ordered_candles)
    if total == 0:
        return ChartFrame(
            total_bars_available=0,
            window_start=0,
            window_end=0,
            candles=(),
            markers=(),
            equity_points=(),
            drawdown_points=(),
            min_price=0.0,
            max_price=1.0,
            min_equity=0.0,
            max_equity=1.0,
            max_drawdown_pct=0.0,
            latest_equity_text="-",
            max_drawdown_text="-",
            cumulative_return_text="-",
            blind_cutoff_applied=visible_until is not None,
            visible_until_iso=visible_until.isoformat() if visible_until is not None else "",
        )

    end_idx = total if window_end is None else max(1, min(total, window_end))
    start_idx = (
        max(0, end_idx - max_bars)
        if window_start is None
        else max(0, min(end_idx - 1, window_start))
    )
    visible_candles = ordered_candles[start_idx:end_idx]
    down_candles = downsample_ohlc(visible_candles, max_bars=max_bars)

    min_p = min(c.low_f for c in down_candles)
    max_p = max(c.high_f for c in down_candles)
    p_lo, p_hi = _pad_bounds(min_p, max_p)

    win_first_ms = _to_ms(visible_candles[0].open_time)
    win_last_ms = _to_ms(visible_candles[-1].close_time)
    markers: list[RenderMarker] = []
    if down_candles:
        ms_points = [c.open_ms for c in down_candles]
        for fill in fills:
            if visible_until is not None and fill.executed_at > visible_until:
                continue
            f_ms = _to_ms(fill.executed_at)
            if win_first_ms <= f_ms <= win_last_ms:
                pos = _nearest_ms_index(ms_points, f_ms)
                markers.append(
                    RenderMarker(
                        bar_pos=pos,
                        timestamp_ms=f_ms,
                        price_f=float(fill.fill_price),
                        is_buy=fill.side is OrderSide.BUY,
                        fill_id=fill.fill_id,
                        qty_text=str(fill.quantity),
                        price_text=str(fill.fill_price),
                        fee_text=str(fill.fee),
                    )
                )

    filtered_eq = (
        equity_curve
        if visible_until is None
        else [pt for pt in equity_curve if pt.timestamp <= visible_until]
    )
    eq_slice = filtered_eq[start_idx:end_idx] if len(filtered_eq) >= total else filtered_eq
    raw_eq = [
        RenderPoint(
            x_pos=idx,
            timestamp_ms=_to_ms(pt.timestamp),
            value_f=float(pt.equity),
            exact_text=str(pt.equity),
        )
        for idx, pt in enumerate(eq_slice)
    ]
    down_eq = downsample_lttb(raw_eq, max_points=max_bars)
    if down_eq:
        eq_lo, eq_hi = _pad_bounds(
            min(p.value_f for p in down_eq),
            max(p.value_f for p in down_eq),
        )
    else:
        eq_lo, eq_hi = 0.0, 1.0

    filtered_dd = (
        drawdown_series
        if visible_until is None
        else [(ts, val) for ts, val in drawdown_series if ts <= visible_until]
    )
    dd_slice = filtered_dd[start_idx:end_idx] if len(filtered_dd) >= total else filtered_dd
    hundred_dec = Decimal("100")
    raw_dd = [
        RenderPoint(
            x_pos=idx,
            timestamp_ms=_to_ms(ts),
            value_f=float(val * hundred_dec),
            exact_text=f"{(val * hundred_dec):.2f}%",
        )
        for idx, (ts, val) in enumerate(dd_slice)
    ]
    down_dd = downsample_lttb(raw_dd, max_points=max_bars)
    max_dd_pct = max((p.value_f for p in down_dd), default=0.0)

    latest_eq_str = str(filtered_eq[-1].equity) if filtered_eq else "-"
    if _skip_summary_metrics:
        cum_str = "-"
        mdd_full = Decimal("0")
    else:
        if filtered_eq and filtered_eq[0].equity > Decimal("0"):
            cum_pct = ((filtered_eq[-1].equity / filtered_eq[0].equity) - Decimal("1")) * hundred_dec
            cum_str = f"{cum_pct:.2f}%"
        else:
            cum_str = "-"
        mdd_full = max((val for _, val in filtered_dd), default=Decimal("0")) * hundred_dec

    return ChartFrame(
        total_bars_available=total,
        window_start=start_idx,
        window_end=end_idx,
        candles=down_candles,
        markers=tuple(markers),
        equity_points=down_eq,
        drawdown_points=down_dd,
        min_price=p_lo,
        max_price=p_hi,
        min_equity=eq_lo,
        max_equity=eq_hi,
        max_drawdown_pct=max(1.0, max_dd_pct),
        latest_equity_text=latest_eq_str,
        max_drawdown_text=f"{mdd_full:.2f}%",
        cumulative_return_text=cum_str,
        blind_cutoff_applied=visible_until is not None,
        visible_until_iso=visible_until.isoformat() if visible_until is not None else "",
    )


def frame_from_backtest_output(
    output: BacktestRunOutput,
    *,
    window_start: int | None = None,
    window_end: int | None = None,
    max_bars: int = 240,
) -> ChartFrame:
    """Construct ChartFrame directly matching ledger equity, drawdown, and fills."""
    dd_pairs = [(pt.timestamp, pt.drawdown) for pt in output.report.drawdown.series]
    frame = build_chart_frame(
        output.candles,
        fills=output.backtest.fills,
        equity_curve=output.backtest.equity_curve,
        drawdown_series=dd_pairs,
        window_start=window_start,
        window_end=window_end,
        max_bars=max_bars,
        _skip_summary_metrics=True,
    )
    exact_ret = f"{(output.report.returns.cumulative_return * Decimal('100')):.2f}%"
    exact_mdd = f"{(output.report.drawdown.max_drawdown * Decimal('100')):.2f}%"
    return ChartFrame(
        total_bars_available=frame.total_bars_available,
        window_start=frame.window_start,
        window_end=frame.window_end,
        candles=frame.candles,
        markers=frame.markers,
        equity_points=frame.equity_points,
        drawdown_points=frame.drawdown_points,
        min_price=frame.min_price,
        max_price=frame.max_price,
        min_equity=frame.min_equity,
        max_equity=frame.max_equity,
        max_drawdown_pct=max(1.0, float(output.report.drawdown.max_drawdown * Decimal("100"))),
        latest_equity_text=str(output.backtest.final_equity),
        max_drawdown_text=exact_mdd,
        cumulative_return_text=exact_ret,
        blind_cutoff_applied=False,
        visible_until_iso="",
    )


def build_strategy_comparison_rows(
    runs: Sequence[BacktestRunOutput],
) -> tuple[list[dict[str, object]], list[str]]:
    """Build multi-run comparison table aligned with Phase 6 fairness warnings."""
    rows = [r.summary_dict() for r in runs]
    warnings: list[str] = []
    if len(runs) >= 2:
        snapshots = {r.snapshot_id for r in runs}
        initial_cashes = {r.backtest.initial_cash for r in runs}
        fees = {(r.backtest.execution_rule.fee_bps, r.backtest.execution_rule.slippage_bps) for r in runs}
        if len(snapshots) > 1:
            warnings.append("Comparison mismatch: runs use different snapshots")
        if len(initial_cashes) > 1:
            warnings.append("Comparison mismatch: runs use different initial capital")
        if len(fees) > 1:
            warnings.append("Comparison mismatch: runs use different fee/slippage assumptions")
    return rows, warnings
