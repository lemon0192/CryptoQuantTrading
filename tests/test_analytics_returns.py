"""Tests for P5-A cumulative/annualized return, drawdown series, MDD, and recovery periods."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.analytics import (
    MetricStatus,
    MetricValue,
    analyze_drawdowns,
    analyze_returns,
    compute_drawdown_summary,
    compute_return_metrics,
)
from cryptoquanttrading.core.backtest import ExecutionRule, run_backtest
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class _Pt:
    timestamp: datetime
    equity: Decimal


def _daily_candle(day_idx: int, open_: str, close: str) -> Candle:
    opened = _BASE + timedelta(days=day_idx)
    o = Decimal(open_)
    c = Decimal(close)
    return Candle(
        market=_BTC,
        timeframe=Timeframe.DAY_1,
        open_time=opened,
        open=o,
        high=max(o, c) + Decimal("5"),
        low=min(o, c) - Decimal("5"),
        close=c,
        volume=Decimal("100"),
    )


def test_cumulative_and_annualized_return_match_hand_calculation() -> None:
    # Over 730 days (2 exact years of 365d calendar), 10000 -> 12100 = +21% cumulative, +10% CAGR.
    pts = [
        _Pt(_BASE, Decimal("10000")),
        _Pt(_BASE + timedelta(days=365), Decimal("11000")),
        _Pt(_BASE + timedelta(days=730), Decimal("12100")),
    ]
    metrics = compute_return_metrics(pts)
    assert metrics.initial_equity == Decimal("10000")
    assert metrics.final_equity == Decimal("12100")
    assert metrics.total_pnl == Decimal("2100")
    assert metrics.cumulative_return == Decimal("0.21")
    assert metrics.annualized_return.status is MetricStatus.CALCULATED
    assert metrics.annualized_return.value == Decimal("0.1")

    # Half-year (182.5 days = 4380 hours): 10000 -> 11000 (+10%) => (1.1)^2 - 1 = 0.21
    half_year_pts = [
        _Pt(_BASE, Decimal("10000")),
        _Pt(_BASE + timedelta(hours=4380), Decimal("11000")),
    ]
    half_metrics = compute_return_metrics(half_year_pts)
    assert half_metrics.cumulative_return == Decimal("0.1")
    assert half_metrics.annualized_return.value == Decimal("0.21")


def test_single_point_or_zero_duration_marks_annualized_return_na() -> None:
    single = compute_return_metrics([_Pt(_BASE, Decimal("10000"))], initial_equity=Decimal("10000"))
    assert single.cumulative_return == Decimal("0")
    assert single.annualized_return.status is MetricStatus.NA
    assert single.annualized_return.display == "N/A"
    assert single.annualized_return.reason is not None

    with pytest.raises(ValidationError, match="reason"):
        MetricValue(status=MetricStatus.NA, value=None, reason=" ")
    with pytest.raises(ValidationError, match="cannot hold a numeric value"):
        MetricValue.na("ok").__class__(status=MetricStatus.NA, value=Decimal("0"), reason="bad")


def test_drawdown_mdd_and_recovery_durations_match_hand_calculation() -> None:
    # Peak1=100(d0), flat(d1), Peak2=120(d2), dip=90(d3 -> dd=0.25),
    # bounce=108(d4 -> dd=0.10), recover=120(d5), new peak=150(d6),
    # second unrecovered dip=135(d7 -> dd=0.10).
    pts = [
        _Pt(_BASE + timedelta(days=0), Decimal("100")),
        _Pt(_BASE + timedelta(days=1), Decimal("100")),
        _Pt(_BASE + timedelta(days=2), Decimal("120")),
        _Pt(_BASE + timedelta(days=3), Decimal("90")),
        _Pt(_BASE + timedelta(days=4), Decimal("108")),
        _Pt(_BASE + timedelta(days=5), Decimal("120")),
        _Pt(_BASE + timedelta(days=6), Decimal("150")),
        _Pt(_BASE + timedelta(days=7), Decimal("135")),
    ]
    dd = compute_drawdown_summary(pts)

    assert dd.max_drawdown == Decimal("0.25")
    assert len(dd.episodes) == 2

    ep1 = dd.episodes[0]
    assert ep1.peak_at == _BASE + timedelta(days=2)
    assert ep1.trough_at == _BASE + timedelta(days=3)
    assert ep1.recovered is True
    assert ep1.recovered_at == _BASE + timedelta(days=5)
    assert ep1.max_drawdown == Decimal("0.25")
    assert ep1.peak_to_trough_bars == 1
    assert ep1.peak_to_recovery == timedelta(days=3)
    assert ep1.trough_to_recovery == timedelta(days=2)
    assert ep1.peak_to_recovery_bars == 3
    assert ep1.trough_to_recovery_bars == 2

    ep2 = dd.episodes[1]
    assert ep2.recovered is False
    assert ep2.recovered_at is None
    assert ep2.max_drawdown == Decimal("0.1")

    assert dd.max_drawdown_episode == ep1
    assert dd.longest_recovery_duration == timedelta(days=3)
    assert dd.longest_recovery_bars == 3
    assert dd.longest_trough_to_recovery_duration == timedelta(days=2)
    assert dd.longest_trough_to_recovery_bars == 2
    assert dd.still_underwater is True
    assert dd.active_drawdown == Decimal("0.1")
    assert dd.active_drawdown_duration == timedelta(days=1)
    assert dd.active_drawdown_bars == 1
    assert [p.drawdown for p in dd.series] == [
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
        Decimal("0.25"),
        Decimal("0.1"),
        Decimal("0"),
        Decimal("0"),
        Decimal("0.1"),
    ]


def test_unrecovered_single_drawdown_leaves_recovery_duration_honestly_none() -> None:
    pts = [
        _Pt(_BASE + timedelta(days=0), Decimal("100")),
        _Pt(_BASE + timedelta(days=1), Decimal("80")),
        _Pt(_BASE + timedelta(days=2), Decimal("90")),
    ]
    dd = compute_drawdown_summary(pts)
    assert dd.max_drawdown == Decimal("0.2")
    assert dd.longest_recovery_duration is None
    assert dd.longest_recovery_bars is None
    assert dd.longest_recovery_reason is not None
    assert dd.still_underwater is True
    assert dd.active_drawdown == Decimal("0.1")
    assert dd.active_drawdown_duration == timedelta(days=2)


def test_analyze_backtest_result_returns_and_drawdowns() -> None:
    strategy = BuyAndHoldStrategy()
    rule = ExecutionRule(
        fee_bps=Decimal("0"),
        slippage_bps=Decimal("0"),
        min_order_notional=Decimal("1"),
        min_qty=Decimal("0.0001"),
        qty_step=Decimal("0.0001"),
    )
    candles = [
        _daily_candle(0, "100", "100"),
        _daily_candle(1, "100", "120"),  # T+1 buys 100 @ 100 => MTM 12000
        _daily_candle(2, "120", "90"),   # MTM 9000 -> drawdown 1 - 9000/12000 = 0.25
        _daily_candle(3, "90", "120"),   # MTM 12000 -> recovered!
    ]
    res = run_backtest(
        candles,
        strategy,
        _BTC,
        Timeframe.DAY_1,
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    ret = analyze_returns(res)
    dd = analyze_drawdowns(res)

    assert ret.elapsed == timedelta(days=4)
    assert ret.cumulative_return == Decimal("0.2")
    assert ret.annualized_return.status is MetricStatus.CALCULATED
    assert dd.max_drawdown == Decimal("0.25")
    assert dd.still_underwater is False
    assert dd.longest_recovery_duration == timedelta(days=2)
    assert dd.longest_recovery_bars == 2
