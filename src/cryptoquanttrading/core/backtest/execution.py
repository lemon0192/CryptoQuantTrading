"""Deterministic virtual execution broker: fees, slippage, lot step, and rejections (P4-C)."""

from __future__ import annotations

from decimal import ROUND_FLOOR, Decimal

from cryptoquanttrading.core.backtest.contracts import (
    ExecutionRule,
    Fill,
    OrderIntent,
    OrderSide,
    RejectedOrder,
    validate_execution_timing,
)
from cryptoquanttrading.core.backtest.ledger import SpotWalletLedger
from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import SimulationError

_ZERO = Decimal("0")
_ONE = Decimal("1")


def _floor_to_step(raw_qty: Decimal, step: Decimal) -> Decimal:
    if raw_qty <= _ZERO:
        return _ZERO
    steps = (raw_qty / step).to_integral_value(rounding=ROUND_FLOOR)
    return steps * step


def execute_order_at_bar(
    order: OrderIntent,
    bar: Candle,
    wallet: SpotWalletLedger,
    rule: ExecutionRule,
    *,
    fill_id: str,
) -> Fill | RejectedOrder | None:
    """Attempt to execute `order` at `bar.open` with adverse slippage, fees, and bounds."""
    validate_execution_timing(order, bar)
    if wallet.has_order(order.order_id):
        raise SimulationError(f"duplicate order_id submitted to execution: {order.order_id}")

    ref_price = bar.open
    pos_qty = wallet.position.quantity
    if order.side is OrderSide.SELL and pos_qty <= _ZERO:
        return RejectedOrder(
            order_id=order.order_id,
            market=order.market,
            side=order.side,
            signal_known_at=order.signal_known_at,
            attempted_at=bar.open_time,
            reason="no_position_to_sell",
            requested_qty=_ZERO,
            requested_notional=_ZERO,
        )

    equity_at_open = wallet.cash + pos_qty * ref_price
    current_value = pos_qty * ref_price
    current_weight = current_value / equity_at_open if equity_at_open > _ZERO else _ZERO

    if abs(order.target_weight - current_weight) <= rule.min_weight_delta:
        return None

    target_value = equity_at_open * order.target_weight

    if order.side is OrderSide.BUY:
        desired_spend = target_value - current_value
        if desired_spend <= _ZERO:
            return None
        fill_price = rule.adverse_fill_price(ref_price, OrderSide.BUY)
        fee_multiplier = _ONE + rule.fee_rate
        max_affordable_notional = wallet.cash / fee_multiplier
        capped_notional = min(desired_spend, max_affordable_notional)
        qty = _floor_to_step(capped_notional / fill_price, rule.qty_step)
        while qty > _ZERO and (qty * fill_price * fee_multiplier) > wallet.cash:
            qty = max(_ZERO, qty - rule.qty_step)

        if qty <= _ZERO:
            return RejectedOrder(
                order_id=order.order_id,
                market=order.market,
                side=order.side,
                signal_known_at=order.signal_known_at,
                attempted_at=bar.open_time,
                reason="insufficient_cash_or_below_qty_step",
                requested_qty=_ZERO,
                requested_notional=desired_spend,
            )
    else:
        reduce_value = current_value - target_value
        if reduce_value <= _ZERO:
            return None
        fill_price = rule.adverse_fill_price(ref_price, OrderSide.SELL)
        raw_sell_qty = (
            pos_qty
            if order.target_weight == _ZERO
            else min(reduce_value / fill_price, pos_qty)
        )
        qty = _floor_to_step(raw_sell_qty, rule.qty_step)
        if qty <= _ZERO:
            return RejectedOrder(
                order_id=order.order_id,
                market=order.market,
                side=order.side,
                signal_known_at=order.signal_known_at,
                attempted_at=bar.open_time,
                reason="below_qty_step",
                requested_qty=raw_sell_qty,
                requested_notional=reduce_value,
            )

    notional = qty * fill_price
    if qty < rule.min_qty:
        return RejectedOrder(
            order_id=order.order_id,
            market=order.market,
            side=order.side,
            signal_known_at=order.signal_known_at,
            attempted_at=bar.open_time,
            reason="below_min_qty",
            requested_qty=qty,
            requested_notional=notional,
        )
    if notional < rule.min_order_notional:
        return RejectedOrder(
            order_id=order.order_id,
            market=order.market,
            side=order.side,
            signal_known_at=order.signal_known_at,
            attempted_at=bar.open_time,
            reason="below_min_order_notional",
            requested_qty=qty,
            requested_notional=notional,
        )

    fee = notional * rule.fee_rate
    if order.side is OrderSide.BUY and (notional + fee) > wallet.cash:
        return RejectedOrder(
            order_id=order.order_id,
            market=order.market,
            side=order.side,
            signal_known_at=order.signal_known_at,
            attempted_at=bar.open_time,
            reason="insufficient_cash_including_fee",
            requested_qty=qty,
            requested_notional=notional,
        )

    fill = Fill(
        fill_id=fill_id,
        order_id=order.order_id,
        market=order.market,
        side=order.side,
        signal_known_at=order.signal_known_at,
        bar_open_time=bar.open_time,
        executed_at=bar.open_time,
        reference_price=ref_price,
        fill_price=fill_price,
        quantity=qty,
        notional=notional,
        fee=fee,
    )
    wallet.apply_fill(fill)
    return fill
