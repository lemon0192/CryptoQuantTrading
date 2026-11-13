"""Tests for P7-C PaperExecutionSession reusing Phase 4 virtual execution & forbidding live keys."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.backtest import ExecutionRule, OrderSide, run_backtest
from cryptoquanttrading.core.paper import (
    PaperAccountConfig,
    PaperExecutionSession,
)
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy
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
_T0 = datetime(2026, 6, 1, 0, tzinfo=UTC)


def _candles() -> list[Candle]:
    prices = [
        ("100", "102"),
        ("102", "110"),
        ("110", "120"),
    ]
    items: list[Candle] = []
    for i, (op, cl) in enumerate(prices):
        t = _T0 + timedelta(hours=i)
        items.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=t,
                open=Decimal(op),
                high=Decimal(cl) + Decimal("2"),
                low=Decimal(op) - Decimal("2"),
                close=Decimal(cl),
                volume=Decimal("100"),
                available_at=t + timedelta(hours=1),
            )
        )
    return items


def test_paper_account_config_blocks_live_flags_keys_and_endpoints() -> None:
    with pytest.raises(SimulationError, match="live_trading_enabled"):
        PaperAccountConfig(
            account_id="acc-live",
            market=_BTC,
            timeframe=_TF,
            live_trading_enabled=True,
        )
    with pytest.raises(SimulationError, match="exchange_api_key_configured"):
        PaperAccountConfig(
            account_id="acc-keys",
            market=_BTC,
            timeframe=_TF,
            exchange_api_key_configured=True,
        )
    with pytest.raises(SimulationError, match="live_order_endpoint"):
        PaperAccountConfig(
            account_id="acc-url",
            market=_BTC,
            timeframe=_TF,
            live_order_endpoint="https://api.bybit.com/v5/order/create",
        )


def test_paper_execution_reuses_p4_t_plus_1_fills_fees_and_matches_backtest() -> None:
    candles = _candles()
    rule = ExecutionRule(
        fee_bps=Decimal("10"),
        slippage_bps=Decimal("5"),
        qty_step=Decimal("0.0001"),
        min_order_notional=Decimal("10"),
    )
    cfg = PaperAccountConfig(
        account_id="paper-001",
        market=_BTC,
        timeframe=_TF,
        initial_cash=Decimal("1000"),
        execution_rule=rule,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    paper = PaperExecutionSession(cfg, opened_at=candles[0].open_time)

    # Bar 0 queues BUY 100%, Bar 1 executes at open 102 and holds, Bar 2 exits to FLAT (queues exit)
    a0 = paper.step_bar(candles[0], target_weight=Decimal("1"), strategy_id="buy_and_hold")
    assert a0.queued_order is not None
    assert a0.queued_order.side is OrderSide.BUY
    assert a0.fill is None  # T+1 fill only!

    a1 = paper.step_bar(candles[1], target_weight=Decimal("1"), strategy_id="buy_and_hold")
    assert a1.fill is not None
    assert a1.fill.side is OrderSide.BUY
    assert a1.cumulative_fees > Decimal("0")
    assert a1.position_qty_after > Decimal("0")

    a2 = paper.step_bar(candles[2], target_weight=Decimal("1"), strategy_id="buy_and_hold")
    assert a2.equity_point.equity > Decimal("1000")

    # Compare directly against Phase 4 run_backtest(BuyAndHoldStrategy) with identical parameters!
    p4_result = run_backtest(
        candles,
        BuyAndHoldStrategy(availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION),
        _BTC,
        _TF,
        initial_cash=Decimal("1000"),
        execution_rule=rule,
    )
    paper_result = paper.build_result()
    assert paper_result.final_cash == p4_result.final_cash
    assert paper_result.final_position.quantity == p4_result.final_position.quantity
    assert paper_result.total_fees == p4_result.total_fees
    assert paper_result.final_equity == p4_result.final_equity
