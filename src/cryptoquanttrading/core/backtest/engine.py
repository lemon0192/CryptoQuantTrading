"""Deterministic T+1 spot Long/Flat backtest engine (P4-D)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType

from cryptoquanttrading.core.backtest.clock import (
    MarketClock,
    SimulatedMarketClock,
)
from cryptoquanttrading.core.backtest.contracts import (
    ExecutionRule,
    Fill,
    OrderIntent,
    OrderSide,
    RejectedOrder,
    TimeEventKind,
    TimelineEvent,
    validate_chronological_events,
)
from cryptoquanttrading.core.backtest.execution import execute_order_at_bar
from cryptoquanttrading.core.backtest.ledger import EquityPoint, Position, SpotWalletLedger
from cryptoquanttrading.core.strategies import Observation, PureStrategy, Signal
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
    effective_available_at,
)
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_ENGINE_VERSION = "0.4.0"


@dataclass(frozen=True, slots=True)
class CompletedTrade:
    """Closed or partially closed position slice reconciled against wallet cost basis."""

    trade_id: str
    exit_fill_id: str
    market: Market
    entry_started_at: datetime
    exited_at: datetime
    quantity: Decimal
    avg_entry_price: Decimal
    exit_price: Decimal
    gross_pnl: Decimal
    fees: Decimal
    net_pnl: Decimal

    def as_dict(self) -> dict[str, object]:
        return {
            "trade_id": self.trade_id,
            "exit_fill_id": self.exit_fill_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "entry_started_at": self.entry_started_at.isoformat(),
            "exited_at": self.exited_at.isoformat(),
            "quantity": str(self.quantity),
            "avg_entry_price": str(self.avg_entry_price),
            "exit_price": str(self.exit_price),
            "gross_pnl": str(self.gross_pnl),
            "fees": str(self.fees),
            "net_pnl": str(self.net_pnl),
        }


@dataclass(frozen=True, slots=True)
class OpenPositionValuation:
    """Honest mark-to-market valuation of an open position without fake exit trades."""

    market: Market
    evaluated_at: datetime
    quantity: Decimal
    avg_entry_price: Decimal
    mark_price: Decimal
    market_value: Decimal
    cost_basis: Decimal
    unrealized_pnl: Decimal
    entry_fees_allocated: Decimal

    def as_dict(self) -> dict[str, object]:
        return {
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "evaluated_at": self.evaluated_at.isoformat(),
            "quantity": str(self.quantity),
            "avg_entry_price": str(self.avg_entry_price),
            "mark_price": str(self.mark_price),
            "market_value": str(self.market_value),
            "cost_basis": str(self.cost_basis),
            "unrealized_pnl": str(self.unrealized_pnl),
            "entry_fees_allocated": str(self.entry_fees_allocated),
        }


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """Reproducible output of a deterministic backtest or incremental replay session."""

    engine_version: str
    strategy_id: str
    strategy_version: str
    config_hash: str
    parameters: Mapping[str, object]
    market: Market
    timeframe: Timeframe
    availability_mode: AvailabilityMode
    snapshot_id: str | None
    snapshot_sha256: str | None
    execution_rule: ExecutionRule
    initial_cash: Decimal
    final_cash: Decimal
    final_position: Position
    open_position: OpenPositionValuation | None
    final_equity: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    total_fees: Decimal
    net_pnl: Decimal
    signals: tuple[Signal, ...]
    orders: tuple[OrderIntent, ...]
    fills: tuple[Fill, ...]
    completed_trades: tuple[CompletedTrade, ...]
    rejected_orders: tuple[RejectedOrder, ...]
    pending_order_at_end: OrderIntent | None
    equity_curve: tuple[EquityPoint, ...]
    events: tuple[TimelineEvent, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "engine_version": self.engine_version,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "config_hash": self.config_hash,
            "parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.parameters.items()
            },
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "availability_mode": self.availability_mode.value,
            "snapshot_id": self.snapshot_id,
            "snapshot_sha256": self.snapshot_sha256,
            "execution_rule": self.execution_rule.as_dict(),
            "initial_cash": str(self.initial_cash),
            "final_cash": str(self.final_cash),
            "final_position_qty": str(self.final_position.quantity),
            "final_position_avg_cost": str(self.final_position.avg_cost),
            "open_position": self.open_position.as_dict() if self.open_position else None,
            "final_equity": str(self.final_equity),
            "realized_pnl": str(self.realized_pnl),
            "unrealized_pnl": str(self.unrealized_pnl),
            "total_fees": str(self.total_fees),
            "net_pnl": str(self.net_pnl),
            "signal_count": len(self.signals),
            "order_count": len(self.orders),
            "fill_count": len(self.fills),
            "completed_trade_count": len(self.completed_trades),
            "rejected_order_count": len(self.rejected_orders),
            "pending_order_at_end": (
                self.pending_order_at_end.as_dict() if self.pending_order_at_end else None
            ),
            "fills": [f.as_dict() for f in self.fills],
            "completed_trades": [t.as_dict() for t in self.completed_trades],
            "rejected_orders": [r.as_dict() for r in self.rejected_orders],
            "equity_curve": [pt.as_dict() for pt in self.equity_curve],
        }


@dataclass(frozen=True, slots=True)
class BarStepOutcome:
    """Single-bar incremental step outcome for Backtest and Paper consumers."""

    bar: Candle
    fill: Fill | None
    rejected_order: RejectedOrder | None
    signal: Signal | None
    queued_order: OrderIntent | None
    equity_point: EquityPoint


class VirtualExecutionSession:
    """Causal bar-by-bar simulation core holding only past history."""

    def __init__(
        self,
        *,
        strategy: PureStrategy,
        market: Market,
        timeframe: Timeframe,
        initial_cash: Decimal,
        opened_at: datetime,
        execution_rule: ExecutionRule | None = None,
        availability_mode: AvailabilityMode | None = None,
        snapshot_id: str | None = None,
        snapshot_sha256: str | None = None,
        market_clock: MarketClock | None = None,
    ) -> None:
        _utc_aware(opened_at, "opened_at")
        if market_clock is not None and not isinstance(market_clock, MarketClock):
            raise ValidationError("market_clock must implement MarketClock")
        self._strategy = strategy
        self._market = market
        self._timeframe = timeframe
        self._rule = execution_rule if execution_rule is not None else ExecutionRule()
        self._mode = (
            availability_mode
            if availability_mode is not None
            else strategy.config.availability_mode
        )
        if snapshot_id is not None and (
            not isinstance(snapshot_id, str) or not snapshot_id.strip()
        ):
            raise ValidationError("snapshot_id must be a non-empty string when provided")
        self._snapshot_id = snapshot_id
        self._snapshot_sha256 = snapshot_sha256
        self._clock: MarketClock = (
            market_clock if market_clock is not None else SimulatedMarketClock(opened_at)
        )
        self._wallet = SpotWalletLedger(
            market=market, initial_cash=initial_cash, opened_at=opened_at
        )

        self._timeframe_duration = timeframe.duration
        self._history: list[Candle] = []
        self._available_history: list[Candle] = []
        self._available_gaps = 0
        self._observed_map: dict[datetime, datetime] = {}
        self._available_observed: dict[datetime, datetime] = {}
        self._empty_observed_proxy: Mapping[datetime, datetime] = MappingProxyType({})
        self._observed_proxy: Mapping[datetime, datetime] = MappingProxyType(self._available_observed)
        self._strategy_cache: dict[object, object] = {}
        self._pending_order: OrderIntent | None = None
        self._signals: list[Signal] = []
        self._orders: list[OrderIntent] = []
        self._fills: list[Fill] = []
        self._trades: list[CompletedTrade] = []
        self._rejected: list[RejectedOrder] = []
        self._equity_curve: list[EquityPoint] = []
        self._events: list[TimelineEvent] = []
        self._order_seq = 0
        self._fill_seq = 0
        self._trade_seq = 0

        self._entry_started_at: datetime | None = None
        self._open_fee_pool = _ZERO

    @property
    def clock(self) -> MarketClock:
        return self._clock

    @property
    def history_count(self) -> int:
        return len(self._history)

    @property
    def cash(self) -> Decimal:
        return self._wallet.cash

    @property
    def position(self) -> Position:
        return self._wallet.position

    def _record_event(self, timestamp: datetime, kind: TimeEventKind, detail: dict[str, object]) -> None:
        self._events.append(
            TimelineEvent(
                sequence=len(self._events),
                timestamp=timestamp,
                kind=kind,
                detail=detail,
            )
        )

    def advance_one_bar(
        self,
        bar: Candle,
        *,
        observed_at: datetime | None = None,
        decision_at: datetime | None = None,
    ) -> BarStepOutcome:
        """Advance simulation strictly by one completed bar `bar` without future visibility."""
        if not isinstance(bar, Candle):
            raise ValidationError("bar must be a Candle")
        if bar.market != self._market or bar.timeframe != self._timeframe:
            raise SimulationError("bar mismatches session market/timeframe")
        if self._history and bar.open_time <= self._history[-1].open_time:
            raise SimulationError("session bars must arrive in strictly ascending open_time order")
        if observed_at is not None:
            _utc_aware(observed_at, "observed_at")
        if decision_at is not None:
            _utc_aware(decision_at, "decision_at")

        avail = effective_available_at(bar, mode=self._mode, observed_at=observed_at)
        target_eval_time = max(avail, bar.close_time) if avail is not None else bar.close_time
        decision_eval_time = (
            max(target_eval_time, decision_at) if decision_at is not None else target_eval_time
        )
        # Pre-check clock reachability before mutating wallet, history, or event log.
        self._clock.ensure_reachable(bar.open_time)
        self._clock.ensure_reachable(decision_eval_time)

        if observed_at is not None:
            self._observed_map[bar.open_time] = observed_at

        step_fill: Fill | None = None
        step_rejected: RejectedOrder | None = None
        self._clock.advance_to(bar.open_time)

        # Phase 1: Execute any pending order scheduled from prior closed signal on T+1 open.
        if self._pending_order is not None and bar.open_time >= self._pending_order.signal_known_at:
            order = self._pending_order
            self._pending_order = None
            pre_pos = self._wallet.position
            self._fill_seq += 1
            outcome = execute_order_at_bar(
                order,
                bar,
                self._wallet,
                self._rule,
                fill_id=f"fill-{self._fill_seq}",
            )
            if isinstance(outcome, Fill):
                step_fill = outcome
                self._fills.append(outcome)
                if outcome.side is OrderSide.BUY:
                    if pre_pos.quantity == _ZERO:
                        self._entry_started_at = outcome.executed_at
                    self._open_fee_pool += outcome.fee
                else:
                    proportion = (
                        _ONE
                        if pre_pos.quantity == outcome.quantity
                        else outcome.quantity / pre_pos.quantity
                    )
                    entry_fee_part = (
                        self._open_fee_pool
                        if pre_pos.quantity == outcome.quantity
                        else self._open_fee_pool * proportion
                    )
                    self._open_fee_pool -= entry_fee_part
                    cost_released = (
                        pre_pos.cost_basis
                        if pre_pos.quantity == outcome.quantity
                        else pre_pos.cost_basis * proportion
                    )
                    gross = outcome.notional - cost_released
                    fees = entry_fee_part + outcome.fee
                    self._trade_seq += 1
                    entry_ts = self._entry_started_at or outcome.executed_at
                    self._trades.append(
                        CompletedTrade(
                            trade_id=f"trade-{self._trade_seq}",
                            exit_fill_id=outcome.fill_id,
                            market=self._market,
                            entry_started_at=entry_ts,
                            exited_at=outcome.executed_at,
                            quantity=outcome.quantity,
                            avg_entry_price=pre_pos.avg_cost,
                            exit_price=outcome.fill_price,
                            gross_pnl=gross,
                            fees=fees,
                            net_pnl=gross - fees,
                        )
                    )
                    if self._wallet.position.quantity == _ZERO:
                        self._entry_started_at = None
                        self._open_fee_pool = _ZERO
                self._record_event(
                    outcome.executed_at,
                    TimeEventKind.FILL,
                    {
                        "order_id": outcome.order_id,
                        "fill_id": outcome.fill_id,
                        "side": outcome.side.value,
                        "price": outcome.fill_price,
                        "qty": outcome.quantity,
                        "fee": outcome.fee,
                    },
                )
            elif isinstance(outcome, RejectedOrder):
                step_rejected = outcome
                self._rejected.append(outcome)
                self._record_event(
                    outcome.attempted_at,
                    TimeEventKind.ORDER_REJECTED,
                    {"order_id": outcome.order_id, "reason": outcome.reason},
                )

        # Phase 2: Incorporate current bar close into causal history and evaluate strategy.
        self._clock.advance_to(bar.close_time)
        self._history.append(bar)
        close_ev_ts = (
            max(bar.close_time, self._events[-1].timestamp)
            if self._events
            else bar.close_time
        )
        close_detail: dict[str, object] = {"close": bar.close}
        if close_ev_ts > bar.close_time:
            close_detail["bar_close_time"] = bar.close_time.isoformat()
        self._record_event(close_ev_ts, TimeEventKind.BAR_CLOSE, close_detail)

        step_signal: Signal | None = None
        queued_order: OrderIntent | None = None
        valuation_time = close_ev_ts

        if avail is not None:
            as_of = decision_eval_time
            self._clock.advance_to(as_of)
            valuation_time = as_of
            if (
                self._available_history
                and self._available_history[-1].open_time + self._timeframe_duration != bar.open_time
            ):
                self._available_gaps += 1
            self._available_history.append(bar)
            if observed_at is not None:
                self._available_observed[bar.open_time] = observed_at
            obs_proxy = self._observed_proxy if self._available_observed else self._empty_observed_proxy
            obs = Observation._from_verified_sequence(
                market=self._market,
                timeframe=self._timeframe,
                as_of=as_of,
                candles=tuple(self._available_history),
                availability_mode=self._mode,
                observed_proxy=obs_proxy,
                snapshot_id=self._snapshot_id,
                prevalidated_gaps=self._available_gaps,
                session_cache=self._strategy_cache,
            )
            step_signal = self._strategy.evaluate(obs)
            if step_signal.target_weight > self._strategy.config.max_weight:
                raise SimulationError("strategy signal exceeded configured max_weight")
            self._signals.append(step_signal)
            self._record_event(
                as_of,
                TimeEventKind.SIGNAL_GENERATED,
                {
                    "strategy_id": step_signal.strategy_id,
                    "side": step_signal.side.value,
                    "target_weight": step_signal.target_weight,
                    "reason": step_signal.reason,
                },
            )

            close_equity = self._wallet.cash + self._wallet.position.quantity * bar.close
            current_weight = (
                (self._wallet.position.quantity * bar.close) / close_equity
                if close_equity > _ZERO
                else _ZERO
            )
            desired_weight = step_signal.target_weight
            weight_diff = desired_weight - current_weight
            needs_trade = False
            order_side: OrderSide | None = None
            if desired_weight == _ZERO and self._wallet.position.quantity > _ZERO:
                needs_trade = True
                order_side = OrderSide.SELL
            elif desired_weight > _ZERO and self._wallet.position.quantity == _ZERO:
                needs_trade = True
                order_side = OrderSide.BUY
            elif abs(weight_diff) > self._rule.min_weight_delta:
                if weight_diff > _ZERO:
                    needs_trade = True
                    order_side = OrderSide.BUY
                elif weight_diff < _ZERO and self._wallet.position.quantity > _ZERO:
                    needs_trade = True
                    order_side = OrderSide.SELL

            if needs_trade and order_side is not None:
                self._order_seq += 1
                queued_order = OrderIntent(
                    order_id=f"ord-{self._order_seq}",
                    market=self._market,
                    timeframe=self._timeframe,
                    side=order_side,
                    signal_known_at=as_of,
                    created_at=as_of,
                    target_weight=desired_weight,
                    reason=step_signal.reason,
                    strategy_id=step_signal.strategy_id,
                )
                self._pending_order = queued_order
                self._orders.append(queued_order)
                self._record_event(
                    as_of,
                    TimeEventKind.ORDER_INTENT,
                    {
                        "order_id": queued_order.order_id,
                        "side": queued_order.side.value,
                        "target_weight": queued_order.target_weight,
                    },
                )
            elif (
                self._pending_order is not None
                and desired_weight == _ZERO
                and self._wallet.position.quantity == _ZERO
            ):
                self._pending_order = None

        # Phase 3: Mark-to-market valuation at bar evaluation checkpoint.
        point = self._wallet.equity_point(valuation_time, bar.close)
        self._equity_curve.append(point)
        self._wallet.verify_reconciliation(mark_price=bar.close)
        self._record_event(
            valuation_time,
            TimeEventKind.MARK_TO_MARKET,
            {"equity": point.equity, "cash": point.cash},
        )
        return BarStepOutcome(
            bar=bar,
            fill=step_fill,
            rejected_order=step_rejected,
            signal=step_signal,
            queued_order=queued_order,
            equity_point=point,
        )

    def build_result(self) -> BacktestResult:
        """Assemble immutable backtest summary without fabricating closing trades."""
        if not self._history:
            raise SimulationError("cannot build backtest result without at least one bar")
        last_bar = self._history[-1]
        self._wallet.verify_reconciliation(mark_price=last_bar.close, full_audit=True)
        final_point = self._equity_curve[-1]
        validate_chronological_events(self._events)

        open_val: OpenPositionValuation | None = None
        if self._wallet.position.quantity > _ZERO:
            open_val = OpenPositionValuation(
                market=self._market,
                evaluated_at=last_bar.close_time,
                quantity=self._wallet.position.quantity,
                avg_entry_price=self._wallet.position.avg_cost,
                mark_price=last_bar.close,
                market_value=self._wallet.position.market_value(last_bar.close),
                cost_basis=self._wallet.position.cost_basis,
                unrealized_pnl=self._wallet.position.unrealized_pnl(last_bar.close),
                entry_fees_allocated=self._open_fee_pool,
            )

        return BacktestResult(
            engine_version=_ENGINE_VERSION,
            strategy_id=self._strategy.config.strategy_id,
            strategy_version=self._strategy.config.strategy_version,
            config_hash=self._strategy.config.config_hash,
            parameters=self._strategy.config.parameters,
            market=self._market,
            timeframe=self._timeframe,
            availability_mode=self._mode,
            snapshot_id=self._snapshot_id,
            snapshot_sha256=self._snapshot_sha256,
            execution_rule=self._rule,
            initial_cash=self._wallet.initial_cash,
            final_cash=self._wallet.cash,
            final_position=self._wallet.position,
            open_position=open_val,
            final_equity=final_point.equity,
            realized_pnl=self._wallet.realized_pnl,
            unrealized_pnl=final_point.unrealized_pnl,
            total_fees=self._wallet.total_fees,
            net_pnl=final_point.equity - self._wallet.initial_cash,
            signals=tuple(self._signals),
            orders=tuple(self._orders),
            fills=tuple(self._fills),
            completed_trades=tuple(self._trades),
            rejected_orders=tuple(self._rejected),
            pending_order_at_end=self._pending_order,
            equity_curve=tuple(self._equity_curve),
            events=tuple(self._events),
        )


def run_backtest(
    candles: Sequence[Candle],
    strategy: PureStrategy,
    market: Market,
    timeframe: Timeframe,
    *,
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode | None = None,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    snapshot_id: str | None = None,
    snapshot_sha256: str | None = None,
    market_clock: MarketClock | None = None,
) -> BacktestResult:
    """Run a deterministic historical backtest over `candles` via causal bar advancement."""
    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    if not ordered:
        raise SimulationError("cannot run backtest on empty candle sequence")

    session = VirtualExecutionSession(
        strategy=strategy,
        market=market,
        timeframe=timeframe,
        initial_cash=initial_cash,
        opened_at=ordered[0].open_time,
        execution_rule=execution_rule,
        availability_mode=availability_mode,
        snapshot_id=snapshot_id,
        snapshot_sha256=snapshot_sha256,
        market_clock=market_clock,
    )
    for bar in ordered:
        obs_t = (
            observed_at_by_open_time.get(bar.open_time)
            if observed_at_by_open_time is not None
            else None
        )
        session.advance_one_bar(bar, observed_at=obs_t)
    return session.build_result()
