"""Tests for P4-C fees, slippage, min notional/qty, and boundary rejections."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.backtest import (
    ExecutionRule,
    Fill,
    OrderIntent,
    OrderSide,
    RejectedOrder,
    SpotWalletLedger,
    execute_order_at_bar,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _bar(index: int, open_p: str) -> Candle:
    op = Decimal(open_p)
    return Candle(
        market=_BTC,
        timeframe=_TF,
        open_time=_T0 + _TF.duration * index,
        open=op,
        high=op + Decimal("2"),
        low=op - Decimal("2"),
        close=op,
        volume=Decimal("10"),
    )


def test_execution_hand_calculated_buy_with_slippage_fee_and_step() -> None:
    # Hand calculation:
    # initial_cash = 1000, open = 100, slip = 100 bps (1%) -> fill_price = 101
    # fee = 10 bps (0.001) -> max_notional = 1000 / 1.001 = 999.000999...
    # raw_qty = 9.891098999..., floor(step=0.01) -> 9.89
    # notional = 9.89 * 101 = 998.89, fee = 0.99889
    # remaining cash = 1000 - 998.89 - 0.99889 = 0.11111
    rule = ExecutionRule(
        fee_bps=Decimal("10"),
        slippage_bps=Decimal("100"),
        min_order_notional=Decimal("10"),
        min_qty=Decimal("0.01"),
        qty_step=Decimal("0.01"),
    )
    wallet = SpotWalletLedger(market=_BTC, initial_cash=Decimal("1000"), opened_at=_T0)
    bar1 = _bar(1, "100")
    order = OrderIntent(
        order_id="o1",
        market=_BTC,
        timeframe=_TF,
        side=OrderSide.BUY,
        signal_known_at=bar1.open_time,
        created_at=bar1.open_time,
        target_weight=Decimal("1"),
        reason="enter",
        strategy_id="buy_and_hold",
    )
    res = execute_order_at_bar(order, bar1, wallet, rule, fill_id="f1")
    assert isinstance(res, Fill)
    assert res.fill_price == Decimal("101.00")
    assert res.quantity == Decimal("9.89")
    assert res.notional == Decimal("998.8900")
    assert res.fee == Decimal("0.9988900")
    assert wallet.cash == Decimal("0.1111100")
    assert wallet.position.quantity == Decimal("9.89")


def test_execution_exact_cash_boundary_and_one_cent_short_rejection() -> None:
    rule = ExecutionRule(
        fee_bps=Decimal("10"),
        slippage_bps=Decimal("0"),
        min_order_notional=Decimal("10"),
        min_qty=Decimal("1"),
        qty_step=Decimal("1"),
    )
    bar1 = _bar(1, "10")
    order = OrderIntent(
        order_id="o-exact",
        market=_BTC,
        timeframe=_TF,
        side=OrderSide.BUY,
        signal_known_at=bar1.open_time,
        created_at=bar1.open_time,
        target_weight=Decimal("1"),
        reason="boundary",
        strategy_id="buy_and_hold",
    )

    # Exact cash: 10 notional + 0.01 fee = 10.01 -> fills with 0 cash remaining
    w_exact = SpotWalletLedger(market=_BTC, initial_cash=Decimal("10.01"), opened_at=_T0)
    ok = execute_order_at_bar(order, bar1, w_exact, rule, fill_id="f-ok")
    assert isinstance(ok, Fill)
    assert w_exact.cash == Decimal("0.000")

    # One cent short: 10.00 cannot cover 10 + 0.01 fee at qty_step=1 -> rejected cleanly
    w_short = SpotWalletLedger(market=_BTC, initial_cash=Decimal("10.00"), opened_at=_T0)
    rej = execute_order_at_bar(order, bar1, w_short, rule, fill_id="f-rej")
    assert isinstance(rej, RejectedOrder)
    assert rej.reason == "insufficient_cash_or_below_qty_step"
    assert w_short.cash == Decimal("10.00")


def test_execution_rejects_below_min_notional_min_qty_and_flat_sell() -> None:
    rule = ExecutionRule(
        fee_bps=Decimal("0"),
        slippage_bps=Decimal("0"),
        min_order_notional=Decimal("20"),
        min_qty=Decimal("0.5"),
        qty_step=Decimal("0.1"),
    )
    bar1 = _bar(1, "10")

    # cash=15 -> max qty=1.5 -> notional=15 < 20 min_order_notional
    w1 = SpotWalletLedger(market=_BTC, initial_cash=Decimal("15"), opened_at=_T0)
    rej_notional = execute_order_at_bar(
        OrderIntent("o1", _BTC, _TF, OrderSide.BUY, bar1.open_time, bar1.open_time, Decimal("1"), "r", "s"),
        bar1,
        w1,
        rule,
        fill_id="f1",
    )
    assert isinstance(rej_notional, RejectedOrder)
    assert rej_notional.reason == "below_min_order_notional"

    # cash=4 -> max qty=0.4 < 0.5 min_qty
    w2 = SpotWalletLedger(market=_BTC, initial_cash=Decimal("4"), opened_at=_T0)
    rej_qty = execute_order_at_bar(
        OrderIntent("o2", _BTC, _TF, OrderSide.BUY, bar1.open_time, bar1.open_time, Decimal("1"), "r", "s"),
        bar1,
        w2,
        rule,
        fill_id="f2",
    )
    assert isinstance(rej_qty, RejectedOrder)
    assert rej_qty.reason == "below_min_qty"

    # Sell when already flat
    rej_sell = execute_order_at_bar(
        OrderIntent(
            "o3",
            _BTC,
            _TF,
            OrderSide.SELL,
            _T0 + timedelta(hours=1),
            _T0 + timedelta(hours=1),
            Decimal("0"),
            "exit",
            "s",
        ),
        bar1,
        w1,
        rule,
        fill_id="f3",
    )
    assert isinstance(rej_sell, RejectedOrder)
    assert rej_sell.reason == "no_position_to_sell"
