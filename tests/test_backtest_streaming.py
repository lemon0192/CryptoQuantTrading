"""Tests for P4-E injectable MarketClock, advance_one_bar streaming, and causality."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.backtest import (
    ExecutionRule,
    LiveMarketClock,
    MarketClock,
    SimulatedMarketClock,
    VirtualExecutionSession,
    run_backtest,
)
from cryptoquanttrading.core.strategies import (
    DonchianBreakoutStrategy,
    RsiMeanReversionStrategy,
    SmaCrossStrategy,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _bars(specs: list[tuple[str, str]], *, start_offset: int = 0) -> tuple[Candle, ...]:
    out: list[Candle] = []
    for idx, (op_s, cl_s) in enumerate(specs):
        op = Decimal(op_s)
        cl = Decimal(cl_s)
        out.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=_T0 + _TF.duration * (start_offset + idx),
                open=op,
                high=max(op, cl) + Decimal("2"),
                low=min(op, cl) - Decimal("2"),
                close=cl,
                volume=Decimal("10"),
            )
        )
    return tuple(out)


def test_incremental_advance_one_bar_matches_batch_run_backtest() -> None:
    bars = _bars([
        ("100", "100"),
        ("100", "95"),
        ("95", "90"),
        ("90", "92"),
        ("92", "110"),
        ("112", "125"),
        ("125", "105"),
        ("102", "88"),
    ])
    rule = ExecutionRule(
        fee_bps=Decimal("10"),
        slippage_bps=Decimal("5"),
        min_order_notional=Decimal("10"),
        min_qty=Decimal("0.01"),
        qty_step=Decimal("0.01"),
    )
    strategies = [
        SmaCrossStrategy(fast_period=2, slow_period=3),
        DonchianBreakoutStrategy(entry_period=2, exit_period=2),
        RsiMeanReversionStrategy(period=2, oversold=Decimal("30"), overbought=Decimal("70")),
    ]

    for strategy in strategies:
        batch = run_backtest(
            bars,
            strategy,
            _BTC,
            _TF,
            initial_cash=Decimal("5000"),
            execution_rule=rule,
        )

        clock = SimulatedMarketClock(bars[0].open_time)
        assert isinstance(clock, MarketClock)
        session = VirtualExecutionSession(
            strategy=strategy,
            market=_BTC,
            timeframe=_TF,
            initial_cash=Decimal("5000"),
            opened_at=bars[0].open_time,
            execution_rule=rule,
            market_clock=clock,
        )
        for bar in bars:
            session.advance_one_bar(bar)
        streamed = session.build_result()

        assert streamed.fills == batch.fills
        assert streamed.completed_trades == batch.completed_trades
        assert streamed.rejected_orders == batch.rejected_orders
        assert streamed.equity_curve == batch.equity_curve
        assert streamed.events == batch.events
        assert streamed.final_equity == batch.final_equity
        assert streamed.net_pnl == batch.net_pnl


def test_prefix_streaming_needs_no_future_data_and_divergent_futures_preserve_prefix() -> None:
    prefix = _bars([
        ("100", "100"),
        ("100", "100"),
        ("100", "110"),
        ("112", "120"),
        ("120", "115"),
    ])
    future_bull = _bars([("130", "160"), ("165", "200")], start_offset=len(prefix))
    future_bear = _bars([("70", "50"), ("45", "30")], start_offset=len(prefix))

    strategy = SmaCrossStrategy(fast_period=2, slow_period=3)
    rule = ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5"))

    # Run incremental session on prefix only (future bars do not exist yet)
    s_prefix = VirtualExecutionSession(
        strategy=strategy,
        market=_BTC,
        timeframe=_TF,
        initial_cash=Decimal("1000"),
        opened_at=prefix[0].open_time,
        execution_rule=rule,
    )
    for b in prefix:
        s_prefix.advance_one_bar(b)
    r_prefix = s_prefix.build_result()

    r_bull = run_backtest(prefix + future_bull, strategy, _BTC, _TF, initial_cash=Decimal("1000"), execution_rule=rule)
    r_bear = run_backtest(prefix + future_bear, strategy, _BTC, _TF, initial_cash=Decimal("1000"), execution_rule=rule)

    assert r_prefix.equity_curve == r_bull.equity_curve[: len(prefix)] == r_bear.equity_curve[: len(prefix)]
    assert r_prefix.fills == tuple(f for f in r_bull.fills if f.executed_at <= prefix[-1].close_time)
    assert r_prefix.fills == tuple(f for f in r_bear.fills if f.executed_at <= prefix[-1].close_time)


def test_market_clocks_enforce_monotonicity_and_block_future_bars() -> None:
    sim_clock = SimulatedMarketClock(_T0)
    sim_clock.advance_to(_T0 + timedelta(hours=1))
    with pytest.raises(SimulationError, match="cannot move backward"):
        sim_clock.advance_to(_T0)

    bars = _bars([("100", "105"), ("106", "112")])
    # Live clock frozen at b0 close time: allows bar0, blocks bar1 (which closes in the future!)
    now_holder = [bars[0].close_time]
    live_clock = LiveMarketClock(clock_fn=lambda: now_holder[0])
    assert isinstance(live_clock, MarketClock)

    session = VirtualExecutionSession(
        strategy=SmaCrossStrategy(fast_period=1, slow_period=2),
        market=_BTC,
        timeframe=_TF,
        initial_cash=Decimal("1000"),
        opened_at=bars[0].open_time,
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        market_clock=live_clock,
    )
    session.advance_one_bar(bars[0], observed_at=bars[0].close_time)
    assert session.history_count == 1

    with pytest.raises(SimulationError, match="ahead of live market clock"):
        session.advance_one_bar(bars[1], observed_at=bars[1].close_time)

    # Advance live clock cleanly to bar1 close + 2s: now step succeeds identically
    now_holder[0] = bars[1].close_time + timedelta(seconds=2)
    step = session.advance_one_bar(bars[1], observed_at=now_holder[0])
    assert step.signal is not None
    assert step.equity_point.timestamp == now_holder[0]
