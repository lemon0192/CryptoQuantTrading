"""Paper wallet & virtual execution runner reusing Phase 4 VirtualExecutionSession (P7-C)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from cryptoquanttrading.core.analytics import PerformanceReport, build_performance_report
from cryptoquanttrading.core.backtest import (
    BacktestResult,
    BarStepOutcome,
    CompletedTrade,
    EquityPoint,
    ExecutionRule,
    Fill,
    MarketClock,
    OrderIntent,
    Position,
    RejectedOrder,
    TimelineEvent,
    VirtualExecutionSession,
)
from cryptoquanttrading.core.strategies import (
    Observation,
    PureStrategy,
    Signal,
    SignalSide,
    StrategyConfig,
)
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value.strip()


@dataclass(frozen=True, slots=True)
class PaperAccountConfig:
    """Simulation-only paper account configuration strictly blocking live trading paths."""

    account_id: str
    market: Market
    timeframe: Timeframe
    initial_cash: Decimal = Decimal("10000")
    execution_rule: ExecutionRule = field(default_factory=ExecutionRule)
    availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED
    snapshot_id: str | None = None
    snapshot_sha256: str | None = None
    live_trading_enabled: bool = False
    exchange_api_key_configured: bool = False
    live_order_endpoint: str | None = None

    def __post_init__(self) -> None:
        _non_empty(self.account_id, "account_id")
        if not isinstance(self.market, Market):
            raise ValidationError("market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("timeframe must be a Timeframe")
        if not isinstance(self.execution_rule, ExecutionRule):
            raise ValidationError("execution_rule must be an ExecutionRule")
        if not isinstance(self.availability_mode, AvailabilityMode):
            raise ValidationError("availability_mode must be an AvailabilityMode")
        if self.live_trading_enabled is not False:
            raise SimulationError(
                "live_trading_enabled must remain False: real-money execution is prohibited"
            )
        if self.exchange_api_key_configured is not False:
            raise SimulationError(
                "exchange_api_key_configured must remain False: trading API keys are prohibited"
            )
        if self.live_order_endpoint is not None:
            raise SimulationError(
                "live_order_endpoint must remain None: exchange order network paths prohibited"
            )


@dataclass(frozen=True, slots=True)
class PaperStepAudit:
    """Single-bar paper trading record tracing decision -> P4 fill -> balance -> fees."""

    step_index: int
    account_id: str
    bar: Candle
    as_of: datetime
    requested_strategy_id: str
    requested_weight: Decimal
    reason: str
    fill: Fill | None
    rejected_order: RejectedOrder | None
    queued_order: OrderIntent | None
    equity_point: EquityPoint
    cash_after: Decimal
    position_qty_after: Decimal
    cumulative_fees: Decimal
    risk_managed: bool = False
    risk_status: str = "unmanaged_manual_simulation"

    def as_dict(self) -> dict[str, object]:
        return {
            "step_index": self.step_index,
            "account_id": self.account_id,
            "bar_open_time": self.bar.open_time.isoformat(),
            "bar_close_time": self.bar.close_time.isoformat(),
            "as_of": self.as_of.isoformat(),
            "requested_strategy_id": self.requested_strategy_id,
            "requested_weight": str(self.requested_weight),
            "reason": self.reason,
            "fill": self.fill.as_dict() if self.fill else None,
            "rejected_order": self.rejected_order.as_dict() if self.rejected_order else None,
            "queued_order": self.queued_order.as_dict() if self.queued_order else None,
            "equity_point": self.equity_point.as_dict(),
            "cash_after": str(self.cash_after),
            "position_qty_after": str(self.position_qty_after),
            "cumulative_fees": str(self.cumulative_fees),
            "risk_managed": self.risk_managed,
            "risk_status": self.risk_status,
            "simulation_only": True,
        }


@dataclass(slots=True)
class _QueuedDecisionSlot:
    strategy_id: str = "paper_wait"
    strategy_version: str = "1.0.0"
    target_weight: Decimal = _ZERO
    reason: str = "Initial WAIT state"


class _CoordinatorTargetAdapter(PureStrategy):
    """Pure adapter translating validated target weights into causal P4 Signals."""

    def __init__(
        self,
        *,
        slot: _QueuedDecisionSlot,
        availability_mode: AvailabilityMode,
    ) -> None:
        self._slot = slot
        self._config = StrategyConfig(
            strategy_id="paper_coordinator_adapter",
            strategy_version="0.7.0",
            parameters={},
            max_weight=_ONE,
            availability_mode=availability_mode,
        )

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return 1

    def evaluate(self, observation: Observation) -> Signal:
        side = SignalSide.LONG if self._slot.target_weight > _ZERO else SignalSide.FLAT
        return Signal(
            strategy_id=self._slot.strategy_id,
            strategy_version=self._slot.strategy_version,
            market=observation.market,
            timeframe=observation.timeframe,
            known_at=observation.as_of,
            target_weight=self._slot.target_weight,
            side=side,
            reason=self._slot.reason,
            observation_as_of=observation.as_of,
        )


class PaperExecutionSession:
    """Spot virtual wallet and P4 order/fill/cost runner for replay and forward paper."""

    def __init__(
        self,
        config: PaperAccountConfig,
        *,
        opened_at: datetime,
        market_clock: MarketClock | None = None,
    ) -> None:
        if not isinstance(config, PaperAccountConfig):
            raise ValidationError("config must be a PaperAccountConfig")
        self._config = config
        self._slot = _QueuedDecisionSlot()
        adapter = _CoordinatorTargetAdapter(
            slot=self._slot,
            availability_mode=config.availability_mode,
        )
        self._session = VirtualExecutionSession(
            strategy=adapter,
            market=config.market,
            timeframe=config.timeframe,
            initial_cash=config.initial_cash,
            opened_at=opened_at,
            execution_rule=config.execution_rule,
            availability_mode=config.availability_mode,
            snapshot_id=config.snapshot_id,
            snapshot_sha256=config.snapshot_sha256,
            market_clock=market_clock,
        )
        self._audits: list[PaperStepAudit] = []
        self._cumulative_fees = _ZERO

    @property
    def config(self) -> PaperAccountConfig:
        return self._config

    @property
    def cash(self) -> Decimal:
        return self._session.cash

    @property
    def position(self) -> Position:
        return self._session.position

    @property
    def cumulative_fees(self) -> Decimal:
        return self._cumulative_fees

    @property
    def clock(self) -> MarketClock:
        return self._session.clock

    @property
    def history_count(self) -> int:
        return self._session.history_count

    @property
    def audits(self) -> tuple[PaperStepAudit, ...]:
        return tuple(self._audits)

    def current_equity(self, mark_price: Decimal) -> Decimal:
        return self._session.cash + (self._session.position.quantity * mark_price)

    def step_bar(
        self,
        bar: Candle,
        *,
        target_weight: Decimal,
        strategy_id: str = "paper_wait",
        reason: str = "Paper cycle decision",
        observed_at: datetime | None = None,
        decision_at: datetime | None = None,
        risk_managed: bool = False,
        risk_status: str = "unmanaged_manual_simulation",
    ) -> PaperStepAudit:
        """Advance P4 virtual execution core by one closed bar with validated weight."""
        if not isinstance(target_weight, Decimal) or not target_weight.is_finite():
            raise ValidationError("target_weight must be a finite Decimal")
        if target_weight < _ZERO or target_weight > _ONE:
            raise ValidationError("target_weight must be within [0, 1]")
        clean_strat = _non_empty(strategy_id, "strategy_id")
        clean_reason = _non_empty(reason, "reason")

        self._slot.strategy_id = clean_strat
        self._slot.target_weight = target_weight
        self._slot.reason = clean_reason

        outcome: BarStepOutcome = self._session.advance_one_bar(
            bar, observed_at=observed_at, decision_at=decision_at
        )
        if outcome.fill is not None:
            self._cumulative_fees += outcome.fill.fee

        audit = PaperStepAudit(
            step_index=len(self._audits),
            account_id=self._config.account_id,
            bar=outcome.bar,
            as_of=outcome.equity_point.timestamp,
            requested_strategy_id=clean_strat,
            requested_weight=target_weight,
            reason=clean_reason,
            fill=outcome.fill,
            rejected_order=outcome.rejected_order,
            queued_order=outcome.queued_order,
            equity_point=outcome.equity_point,
            cash_after=self._session.cash,
            position_qty_after=self._session.position.quantity,
            cumulative_fees=self._cumulative_fees,
            risk_managed=risk_managed,
            risk_status=risk_status,
        )
        self._audits.append(audit)
        return audit

    def run_sequence(
        self,
        candles: Sequence[Candle],
        *,
        weights_by_open_time: dict[datetime, Decimal],
        strategy_id: str = "manual_sequence",
        reason: str = "Sequence target",
    ) -> BacktestResult:
        """Execute a deterministic sequence through P4 core cleanly."""
        for c in sorted(candles, key=lambda x: x.open_time):
            w = weights_by_open_time.get(c.open_time, _ZERO)
            self.step_bar(c, target_weight=w, strategy_id=strategy_id, reason=reason)
        return self.build_result()

    def build_result(self) -> BacktestResult:
        """Return immutable Phase 4 BacktestResult directly consumable by Phase 5 analytics."""
        return self._session.build_result()

    def build_performance_report(
        self, *, annual_risk_free_rate: Decimal = _ZERO
    ) -> PerformanceReport:
        return build_performance_report(
            self.build_result(), annual_risk_free_rate=annual_risk_free_rate
        )

    @property
    def orders(self) -> tuple[OrderIntent, ...]:
        return tuple(a.queued_order for a in self._audits if a.queued_order is not None)

    @property
    def fills(self) -> tuple[Fill, ...]:
        return tuple(a.fill for a in self._audits if a.fill is not None)

    @property
    def completed_trades(self) -> tuple[CompletedTrade, ...]:
        return self.build_result().completed_trades

    @property
    def timeline_events(self) -> tuple[TimelineEvent, ...]:
        return self.build_result().events
