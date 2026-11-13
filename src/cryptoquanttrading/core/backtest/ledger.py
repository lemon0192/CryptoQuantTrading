"""Spot Long/Flat virtual wallet and double-entry reconciliation ledger (P4-B)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.backtest.contracts import Fill, OrderSide
from cryptoquanttrading.domain.models import Market, _utc_aware
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")


class LedgerEntryKind(StrEnum):
    INITIAL_DEPOSIT = "initial_deposit"
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class Position:
    """Immutable spot position state; short balances are forbidden."""

    market: Market
    quantity: Decimal = _ZERO
    cost_basis: Decimal = _ZERO

    def __post_init__(self) -> None:
        if not isinstance(self.market, Market):
            raise ValidationError("position.market must be a Market")
        if not isinstance(self.quantity, Decimal) or not self.quantity.is_finite():
            raise ValidationError("position.quantity must be a finite Decimal")
        if not isinstance(self.cost_basis, Decimal) or not self.cost_basis.is_finite():
            raise ValidationError("position.cost_basis must be a finite Decimal")
        if self.quantity < _ZERO or self.cost_basis < _ZERO:
            raise SimulationError("spot position quantity and cost_basis cannot be negative")
        if self.quantity == _ZERO and self.cost_basis != _ZERO:
            raise SimulationError("flat position must have zero cost_basis")

    @property
    def avg_cost(self) -> Decimal:
        if self.quantity == _ZERO:
            return _ZERO
        return self.cost_basis / self.quantity

    def market_value(self, mark_price: Decimal) -> Decimal:
        return self.quantity * mark_price

    def unrealized_pnl(self, mark_price: Decimal) -> Decimal:
        return self.market_value(mark_price) - self.cost_basis


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """Immutable cash & asset flow audit record."""

    sequence: int
    timestamp: datetime
    kind: LedgerEntryKind
    cash_delta: Decimal
    qty_delta: Decimal
    fee: Decimal
    cash_after: Decimal
    qty_after: Decimal
    order_id: str | None = None
    fill_id: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "sequence": self.sequence,
            "timestamp": self.timestamp.isoformat(),
            "kind": self.kind.value,
            "cash_delta": str(self.cash_delta),
            "qty_delta": str(self.qty_delta),
            "fee": str(self.fee),
            "cash_after": str(self.cash_after),
            "qty_after": str(self.qty_after),
            "order_id": self.order_id,
            "fill_id": self.fill_id,
        }


@dataclass(frozen=True, slots=True)
class EquityPoint:
    """Point-in-time portfolio valuation record."""

    timestamp: datetime
    mark_price: Decimal
    cash: Decimal
    position_qty: Decimal
    position_value: Decimal
    equity: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    total_fees: Decimal

    def as_dict(self) -> dict[str, object]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "mark_price": str(self.mark_price),
            "cash": str(self.cash),
            "position_qty": str(self.position_qty),
            "position_value": str(self.position_value),
            "equity": str(self.equity),
            "realized_pnl": str(self.realized_pnl),
            "unrealized_pnl": str(self.unrealized_pnl),
            "total_fees": str(self.total_fees),
        }


class SpotWalletLedger:
    """Strict spot Long/Flat accounting ledger preventing overdraft or duplicate fills."""

    def __init__(
        self,
        *,
        market: Market,
        initial_cash: Decimal,
        opened_at: datetime,
    ) -> None:
        if not isinstance(market, Market):
            raise ValidationError("market must be a Market")
        if not isinstance(initial_cash, Decimal) or not initial_cash.is_finite() or initial_cash <= _ZERO:
            raise ValidationError("initial_cash must be a positive finite Decimal")
        _utc_aware(opened_at, "opened_at")

        self._market = market
        self._initial_cash = initial_cash
        self._cash = initial_cash
        self._position = Position(market=market)
        self._realized_pnl = _ZERO
        self._total_fees = _ZERO
        self._last_timestamp = opened_at
        self._seen_order_ids: set[str] = set()
        self._seen_fill_ids: set[str] = set()
        self._fills: list[Fill] = []
        self._entries_cash_sum = initial_cash
        self._entries_qty_sum = _ZERO
        self._entries_fee_sum = _ZERO
        self._entries: list[LedgerEntry] = [
            LedgerEntry(
                sequence=0,
                timestamp=opened_at,
                kind=LedgerEntryKind.INITIAL_DEPOSIT,
                cash_delta=initial_cash,
                qty_delta=_ZERO,
                fee=_ZERO,
                cash_after=initial_cash,
                qty_after=_ZERO,
            )
        ]

    @property
    def market(self) -> Market:
        return self._market

    @property
    def initial_cash(self) -> Decimal:
        return self._initial_cash

    @property
    def cash(self) -> Decimal:
        return self._cash

    @property
    def position(self) -> Position:
        return self._position

    @property
    def realized_pnl(self) -> Decimal:
        return self._realized_pnl

    @property
    def total_fees(self) -> Decimal:
        return self._total_fees

    @property
    def fills(self) -> tuple[Fill, ...]:
        return tuple(self._fills)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    def has_order(self, order_id: str) -> bool:
        return order_id in self._seen_order_ids

    def apply_fill(self, fill: Fill) -> None:
        """Apply an immutable Fill atomically; reject duplicates or negative balances."""
        if not isinstance(fill, Fill):
            raise ValidationError("fill must be a Fill")
        if fill.market != self._market:
            raise SimulationError("fill market mismatches wallet market")
        if fill.order_id in self._seen_order_ids:
            raise SimulationError(f"duplicate order_id rejected by ledger: {fill.order_id}")
        if fill.fill_id in self._seen_fill_ids:
            raise SimulationError(f"duplicate fill_id rejected by ledger: {fill.fill_id}")
        if fill.executed_at < self._last_timestamp:
            raise SimulationError("ledger timestamp cannot move backward")

        if fill.side is OrderSide.BUY:
            total_outflow = fill.notional + fill.fee
            if total_outflow > self._cash:
                raise SimulationError(
                    f"insufficient cash for BUY fill: need {total_outflow}, have {self._cash}"
                )
            new_cash = self._cash - total_outflow
            new_qty = self._position.quantity + fill.quantity
            new_cost = self._position.cost_basis + fill.notional
            cash_delta = -total_outflow
            qty_delta = fill.quantity
            kind = LedgerEntryKind.BUY
        else:
            if fill.quantity > self._position.quantity:
                raise SimulationError(
                    f"insufficient position for SELL fill: sell {fill.quantity}, hold {self._position.quantity}"
                )
            proportion = fill.quantity / self._position.quantity
            cost_released = (
                self._position.cost_basis
                if fill.quantity == self._position.quantity
                else self._position.cost_basis * proportion
            )
            net_proceeds = fill.notional - fill.fee
            if self._cash + net_proceeds < _ZERO:
                raise SimulationError("SELL proceeds minus fee cannot produce negative cash")
            new_cash = self._cash + net_proceeds
            new_qty = self._position.quantity - fill.quantity
            new_cost = _ZERO if new_qty == _ZERO else self._position.cost_basis - cost_released
            self._realized_pnl += fill.notional - cost_released
            cash_delta = net_proceeds
            qty_delta = -fill.quantity
            kind = LedgerEntryKind.SELL

        self._cash = new_cash
        self._position = Position(market=self._market, quantity=new_qty, cost_basis=new_cost)
        self._total_fees += fill.fee
        self._last_timestamp = fill.executed_at
        self._seen_order_ids.add(fill.order_id)
        self._seen_fill_ids.add(fill.fill_id)
        self._fills.append(fill)
        self._entries_cash_sum += cash_delta
        self._entries_qty_sum += qty_delta
        self._entries_fee_sum += fill.fee
        self._entries.append(
            LedgerEntry(
                sequence=len(self._entries),
                timestamp=fill.executed_at,
                kind=kind,
                cash_delta=cash_delta,
                qty_delta=qty_delta,
                fee=fill.fee,
                cash_after=new_cash,
                qty_after=new_qty,
                order_id=fill.order_id,
                fill_id=fill.fill_id,
            )
        )
        self.verify_reconciliation()

    def equity_point(self, timestamp: datetime, mark_price: Decimal) -> EquityPoint:
        _utc_aware(timestamp, "timestamp")
        if not isinstance(mark_price, Decimal) or not mark_price.is_finite() or mark_price <= _ZERO:
            raise ValidationError("mark_price must be a positive finite Decimal")
        pos_val = self._position.market_value(mark_price)
        equity = self._cash + pos_val
        unrealized = self._position.unrealized_pnl(mark_price)
        return EquityPoint(
            timestamp=timestamp,
            mark_price=mark_price,
            cash=self._cash,
            position_qty=self._position.quantity,
            position_value=pos_val,
            equity=equity,
            realized_pnl=self._realized_pnl,
            unrealized_pnl=unrealized,
            total_fees=self._total_fees,
        )

    def verify_reconciliation(
        self,
        mark_price: Decimal | None = None,
        *,
        full_audit: bool = False,
    ) -> None:
        """Verify ledger cash/asset/PnL accounting identities with tight decimal check."""
        if full_audit:
            sum_cash = sum((e.cash_delta for e in self._entries), start=_ZERO)
            sum_qty = sum((e.qty_delta for e in self._entries), start=_ZERO)
            sum_fees = sum((e.fee for e in self._entries), start=_ZERO)
        else:
            sum_cash = self._entries_cash_sum
            sum_qty = self._entries_qty_sum
            sum_fees = self._entries_fee_sum
        if self._cash < _ZERO:
            raise SimulationError("negative cash balance detected")
        if self._position.quantity < _ZERO:
            raise SimulationError("negative asset position detected")
        if sum_cash != self._cash or sum_qty != self._position.quantity or sum_fees != self._total_fees:
            raise SimulationError("ledger entry flow mismatch against wallet state")
        if mark_price is not None:
            point = self.equity_point(self._last_timestamp, mark_price)
            expected_equity = (
                self._initial_cash
                + point.realized_pnl
                + point.unrealized_pnl
                - point.total_fees
            )
            if abs(point.equity - expected_equity) > Decimal("1e-18"):
                raise SimulationError(
                    f"accounting identity mismatch: equity={point.equity}, expected={expected_equity}"
                )
