"""Chronological event, order intent, execution rule, and fill contracts (P4-A).

All backtest and forward paper execution share these contracts:
- Signals finalized at bar T close (`signal.known_at`) can only execute on bar
  T+1 open (`bar.open_time >= signal.known_at`) or later.
- Adverse slippage and bidirectional fees are enforced explicitly.
- All records are strictly `simulation_only=True` with zero live order capability.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from cryptoquanttrading.domain.models import Candle, Market, Timeframe, _utc_aware
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TEN_THOUSAND = Decimal("10000")


def _finite_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"{name} must be a finite Decimal")
    return value


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(StrEnum):
    FILLED = "filled"
    REJECTED = "rejected"


class TimeEventKind(StrEnum):
    BAR_CLOSE = "bar_close"
    SIGNAL_GENERATED = "signal_generated"
    ORDER_INTENT = "order_intent"
    FILL = "fill"
    ORDER_REJECTED = "order_rejected"
    MARK_TO_MARKET = "mark_to_market"


@dataclass(frozen=True, slots=True)
class TimelineEvent:
    """Strictly sequenced point-in-time simulation event."""

    sequence: int
    timestamp: datetime
    kind: TimeEventKind
    detail: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.sequence, bool) or not isinstance(self.sequence, int) or self.sequence < 0:
            raise ValidationError("event.sequence must be an integer >= 0")
        _utc_aware(self.timestamp, "event.timestamp")
        if not isinstance(self.kind, TimeEventKind):
            raise ValidationError("event.kind must be a TimeEventKind")
        if not isinstance(self.detail, Mapping):
            raise ValidationError("event.detail must be a mapping")
        object.__setattr__(self, "detail", MappingProxyType(dict(sorted(self.detail.items()))))

    def as_dict(self) -> dict[str, object]:
        return {
            "sequence": self.sequence,
            "timestamp": self.timestamp.isoformat(),
            "kind": self.kind.value,
            "detail": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.detail.items()
            },
        }


def validate_chronological_events(events: Sequence[TimelineEvent]) -> None:
    """Reject any non-monotonic sequence number or backward timestamp jump."""
    prev: TimelineEvent | None = None
    for ev in events:
        if not isinstance(ev, TimelineEvent):
            raise ValidationError("events must contain TimelineEvent instances")
        if prev is not None:
            if ev.sequence <= prev.sequence:
                raise SimulationError("timeline event sequence must be strictly increasing")
            if ev.timestamp < prev.timestamp:
                raise SimulationError(
                    "timeline event timestamp moved backward: "
                    f"{ev.timestamp.isoformat()} < {prev.timestamp.isoformat()}"
                )
        prev = ev


@dataclass(frozen=True, slots=True)
class ExecutionRule:
    """Deterministic cost, slippage, and lot-sizing parameters shared by Backtest/Paper."""

    fee_bps: Decimal = Decimal("10")
    slippage_bps: Decimal = Decimal("5")
    min_order_notional: Decimal = Decimal("10")
    min_qty: Decimal = Decimal("0.000001")
    qty_step: Decimal = Decimal("0.000001")
    min_weight_delta: Decimal = Decimal("0")
    fill_on_next_open: bool = True

    def __post_init__(self) -> None:
        fee = _finite_decimal(self.fee_bps, "fee_bps")
        slip = _finite_decimal(self.slippage_bps, "slippage_bps")
        min_notional = _finite_decimal(self.min_order_notional, "min_order_notional")
        min_q = _finite_decimal(self.min_qty, "min_qty")
        step = _finite_decimal(self.qty_step, "qty_step")
        delta = _finite_decimal(self.min_weight_delta, "min_weight_delta")
        if fee < _ZERO or fee > Decimal("1000"):
            raise ValidationError("fee_bps must be within [0, 1000]")
        if slip < _ZERO or slip > Decimal("1000"):
            raise ValidationError("slippage_bps must be within [0, 1000]")
        if min_notional < _ZERO:
            raise ValidationError("min_order_notional must be >= 0")
        if min_q <= _ZERO:
            raise ValidationError("min_qty must be > 0")
        if step <= _ZERO:
            raise ValidationError("qty_step must be > 0")
        if delta < _ZERO or delta > _ONE:
            raise ValidationError("min_weight_delta must be within [0, 1]")
        if self.fill_on_next_open is not True:
            raise ValidationError("MVP execution requires fill_on_next_open=True (anti-lookahead)")

    @property
    def fee_rate(self) -> Decimal:
        return self.fee_bps / _TEN_THOUSAND

    @property
    def slippage_rate(self) -> Decimal:
        return self.slippage_bps / _TEN_THOUSAND

    def adverse_fill_price(self, open_price: Decimal, side: OrderSide) -> Decimal:
        """Apply adverse slippage on `open_price`: higher on BUY, lower on SELL."""
        price = _finite_decimal(open_price, "open_price")
        if price <= _ZERO:
            raise ValidationError("open_price must be positive")
        if not isinstance(side, OrderSide):
            raise ValidationError("side must be an OrderSide")
        slip = self.slippage_rate
        if side is OrderSide.BUY:
            return price * (_ONE + slip)
        return price * (_ONE - slip)

    def as_dict(self) -> dict[str, object]:
        return {
            "fee_bps": str(self.fee_bps),
            "slippage_bps": str(self.slippage_bps),
            "min_order_notional": str(self.min_order_notional),
            "min_qty": str(self.min_qty),
            "qty_step": str(self.qty_step),
            "min_weight_delta": str(self.min_weight_delta),
            "fill_on_next_open": self.fill_on_next_open,
        }


@dataclass(frozen=True, slots=True)
class OrderIntent:
    """Target-weight virtual rebalance intention created after bar T close."""

    order_id: str
    market: Market
    timeframe: Timeframe
    side: OrderSide
    signal_known_at: datetime
    created_at: datetime
    target_weight: Decimal
    reason: str
    strategy_id: str
    simulation_only: bool = True

    def __post_init__(self) -> None:
        _non_empty(self.order_id, "order_id")
        if not isinstance(self.market, Market):
            raise ValidationError("order.market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("order.timeframe must be a Timeframe")
        if not isinstance(self.side, OrderSide):
            raise ValidationError("order.side must be an OrderSide")
        _utc_aware(self.signal_known_at, "signal_known_at")
        _utc_aware(self.created_at, "created_at")
        if self.created_at < self.signal_known_at:
            raise SimulationError("order_intent.created_at cannot precede signal_known_at")
        weight = _finite_decimal(self.target_weight, "target_weight")
        if weight < _ZERO or weight > _ONE:
            raise ValidationError("order.target_weight must be within [0, 1]")
        _non_empty(self.reason, "order.reason")
        _non_empty(self.strategy_id, "order.strategy_id")
        if self.simulation_only is not True:
            raise ValidationError("OrderIntent cannot set simulation_only=False")

    def as_dict(self) -> dict[str, object]:
        return {
            "order_id": self.order_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "side": self.side.value,
            "signal_known_at": self.signal_known_at.isoformat(),
            "created_at": self.created_at.isoformat(),
            "target_weight": str(self.target_weight),
            "strategy_id": self.strategy_id,
            "reason": self.reason,
            "simulation_only": self.simulation_only,
        }


@dataclass(frozen=True, slots=True)
class Fill:
    """Executed virtual trade occurring strictly at or after T+1 bar open."""

    fill_id: str
    order_id: str
    market: Market
    side: OrderSide
    signal_known_at: datetime
    bar_open_time: datetime
    executed_at: datetime
    reference_price: Decimal
    fill_price: Decimal
    quantity: Decimal
    notional: Decimal
    fee: Decimal
    simulation_only: bool = True

    def __post_init__(self) -> None:
        _non_empty(self.fill_id, "fill_id")
        _non_empty(self.order_id, "order_id")
        if not isinstance(self.market, Market):
            raise ValidationError("fill.market must be a Market")
        if not isinstance(self.side, OrderSide):
            raise ValidationError("fill.side must be an OrderSide")
        _utc_aware(self.signal_known_at, "signal_known_at")
        _utc_aware(self.bar_open_time, "bar_open_time")
        _utc_aware(self.executed_at, "executed_at")
        if self.bar_open_time < self.signal_known_at:
            raise SimulationError(
                "anti-lookahead violation: execution bar opened before signal_known_at"
            )
        if self.executed_at < self.signal_known_at or self.executed_at < self.bar_open_time:
            raise SimulationError(
                "fill.executed_at cannot precede signal_known_at or bar_open_time"
            )
        ref = _finite_decimal(self.reference_price, "reference_price")
        price = _finite_decimal(self.fill_price, "fill_price")
        qty = _finite_decimal(self.quantity, "quantity")
        notional = _finite_decimal(self.notional, "notional")
        fee = _finite_decimal(self.fee, "fee")
        if ref <= _ZERO or price <= _ZERO or qty <= _ZERO or notional <= _ZERO:
            raise ValidationError("fill prices, quantity, and notional must be positive")
        if fee < _ZERO:
            raise ValidationError("fill.fee cannot be negative")
        if self.side is OrderSide.BUY and price < ref:
            raise SimulationError("BUY fill_price cannot be more favorable than reference_price")
        if self.side is OrderSide.SELL and price > ref:
            raise SimulationError("SELL fill_price cannot be more favorable than reference_price")
        if self.simulation_only is not True:
            raise ValidationError("Fill cannot set simulation_only=False")

    def as_dict(self) -> dict[str, object]:
        return {
            "fill_id": self.fill_id,
            "order_id": self.order_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "side": self.side.value,
            "signal_known_at": self.signal_known_at.isoformat(),
            "bar_open_time": self.bar_open_time.isoformat(),
            "executed_at": self.executed_at.isoformat(),
            "reference_price": str(self.reference_price),
            "fill_price": str(self.fill_price),
            "quantity": str(self.quantity),
            "notional": str(self.notional),
            "fee": str(self.fee),
            "simulation_only": self.simulation_only,
        }


@dataclass(frozen=True, slots=True)
class RejectedOrder:
    """Explicit record for orders blocked by balance, minimum notional, or step rules."""

    order_id: str
    market: Market
    side: OrderSide
    signal_known_at: datetime
    attempted_at: datetime
    reason: str
    requested_qty: Decimal | None = None
    requested_notional: Decimal | None = None

    def __post_init__(self) -> None:
        _non_empty(self.order_id, "order_id")
        if not isinstance(self.market, Market):
            raise ValidationError("rejected.market must be a Market")
        if not isinstance(self.side, OrderSide):
            raise ValidationError("rejected.side must be an OrderSide")
        _utc_aware(self.signal_known_at, "signal_known_at")
        _utc_aware(self.attempted_at, "attempted_at")
        if self.attempted_at < self.signal_known_at:
            raise SimulationError("rejected.attempted_at cannot precede signal_known_at")
        _non_empty(self.reason, "rejected.reason")

    def as_dict(self) -> dict[str, object]:
        return {
            "order_id": self.order_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "side": self.side.value,
            "signal_known_at": self.signal_known_at.isoformat(),
            "attempted_at": self.attempted_at.isoformat(),
            "reason": self.reason,
            "requested_qty": str(self.requested_qty) if self.requested_qty is not None else None,
            "requested_notional": (
                str(self.requested_notional) if self.requested_notional is not None else None
            ),
        }


def validate_execution_timing(order: OrderIntent, execution_bar: Candle) -> None:
    """Enforce that signals known at bar T can only execute at T+1 bar open or later."""
    if execution_bar.market != order.market or execution_bar.timeframe != order.timeframe:
        raise SimulationError("execution bar mismatches order market/timeframe")
    if execution_bar.open_time < order.signal_known_at:
        raise SimulationError(
            "anti-lookahead violation: signal known at "
            f"{order.signal_known_at.isoformat()} cannot fill at bar open "
            f"{execution_bar.open_time.isoformat()}"
        )
