"""Tests for P4-A chronological events, T+1 open execution rules, and fill contracts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.backtest import (
    ExecutionRule,
    Fill,
    OrderIntent,
    OrderSide,
    TimeEventKind,
    TimelineEvent,
    validate_chronological_events,
    validate_execution_timing,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import SimulationError, ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _bar(index: int, *, open_p: str = "100", close_p: str = "105") -> Candle:
    op = Decimal(open_p)
    cl = Decimal(close_p)
    return Candle(
        market=_BTC,
        timeframe=_TF,
        open_time=_T0 + _TF.duration * index,
        open=op,
        high=max(op, cl) + Decimal("2"),
        low=min(op, cl) - Decimal("2"),
        close=cl,
        volume=Decimal("10"),
    )


def test_t_plus_1_open_execution_blocks_same_bar_lookahead() -> None:
    bar0 = _bar(0)
    bar1 = _bar(1, open_p="106", close_p="110")
    order = OrderIntent(
        order_id="ord-1",
        market=_BTC,
        timeframe=_TF,
        side=OrderSide.BUY,
        signal_known_at=bar0.close_time,  # 01:00 UTC
        created_at=bar0.close_time,
        target_weight=Decimal("1"),
        reason="sma_cross_long",
        strategy_id="sma_cross",
    )

    with pytest.raises(SimulationError, match="anti-lookahead violation"):
        validate_execution_timing(order, bar0)  # bar0 opened at 00:00 < 01:00

    validate_execution_timing(order, bar1)  # bar1 opens at 01:00 >= 01:00

    with pytest.raises(SimulationError, match="anti-lookahead violation"):
        Fill(
            fill_id="fill-bad",
            order_id="ord-1",
            market=_BTC,
            side=OrderSide.BUY,
            signal_known_at=bar0.close_time,
            bar_open_time=bar0.open_time,
            executed_at=bar0.close_time,
            reference_price=Decimal("100"),
            fill_price=Decimal("100.05"),
            quantity=Decimal("1"),
            notional=Decimal("100.05"),
            fee=Decimal("0.1"),
        )


def test_execution_rule_adverse_slippage_and_fill_guards() -> None:
    rule = ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5"))
    assert rule.adverse_fill_price(Decimal("1000"), OrderSide.BUY) == Decimal("1000.5000")
    assert rule.adverse_fill_price(Decimal("1000"), OrderSide.SELL) == Decimal("999.5000")

    bar1 = _bar(1, open_p="1000")
    with pytest.raises(SimulationError, match="BUY fill_price cannot be more favorable"):
        Fill(
            fill_id="fill-bad-slip",
            order_id="ord-1",
            market=_BTC,
            side=OrderSide.BUY,
            signal_known_at=bar1.open_time,
            bar_open_time=bar1.open_time,
            executed_at=bar1.open_time,
            reference_price=Decimal("1000"),
            fill_price=Decimal("999"),
            quantity=Decimal("1"),
            notional=Decimal("999"),
            fee=Decimal("1"),
        )

    with pytest.raises(ValidationError, match="simulation_only"):
        OrderIntent(
            order_id="ord-live",
            market=_BTC,
            timeframe=_TF,
            side=OrderSide.BUY,
            signal_known_at=bar1.open_time,
            created_at=bar1.open_time,
            target_weight=Decimal("1"),
            reason="live",
            strategy_id="sma_cross",
            simulation_only=False,
        )


def test_timeline_events_enforce_monotonic_order_and_immutability() -> None:
    e0 = TimelineEvent(0, _T0, TimeEventKind.BAR_CLOSE, {"bar": 0})
    e1 = TimelineEvent(1, _T0 + timedelta(hours=1), TimeEventKind.SIGNAL_GENERATED, {"weight": Decimal("1")})
    validate_chronological_events((e0, e1))

    with pytest.raises(FrozenInstanceError):
        e0.sequence = 2  # type: ignore[misc]

    backward = TimelineEvent(2, _T0, TimeEventKind.FILL)
    with pytest.raises(SimulationError, match="moved backward"):
        validate_chronological_events((e0, e1, backward))

    dup_seq = TimelineEvent(1, _T0 + timedelta(hours=2), TimeEventKind.FILL)
    with pytest.raises(SimulationError, match="strictly increasing"):
        validate_chronological_events((e0, e1, dup_seq))
