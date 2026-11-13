"""Independent RiskGate enforcing position caps, drawdown/daily loss, freshness & emergency stop (P7-F)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.forecasts import DecisionKind
from cryptoquanttrading.core.paper.coordinator import DecisionProposal
from cryptoquanttrading.domain.models import _utc_aware
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_NON_HUMAN_PREFIXES = ("ai", "llm", "bot", "auto", "agent")


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value.strip()


def _dec_range(
    value: object,
    name: str,
    *,
    low: Decimal,
    high: Decimal,
    inclusive_low: bool = True,
) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"{name} must be a finite Decimal")
    if inclusive_low:
        if value < low or value > high:
            raise ValidationError(f"{name} must be within [{low}, {high}]")
    else:
        if value <= low or value > high:
            raise ValidationError(f"{name} must be within ({low}, {high}]")
    return value


@dataclass(frozen=True, slots=True)
class RiskPolicyConfig:
    """Immutable independent risk rules isolated from AI prompts and model proposals."""

    policy_version: str = "policy-v1"
    configured_by: str = "human_risk_owner"
    max_position_weight: Decimal = Decimal("0.50")
    max_daily_loss_pct: Decimal = Decimal("0.05")
    max_drawdown_pct: Decimal = Decimal("0.15")
    max_data_staleness: timedelta = timedelta(hours=2)
    max_unverified_rumor_weight: Decimal = _ZERO
    min_cash_reserve_pct: Decimal = _ZERO
    emergency_stop: bool = False
    ai_override_allowed: bool = False

    def __post_init__(self) -> None:
        _non_empty(self.policy_version, "policy_version")
        owner = _non_empty(self.configured_by, "configured_by")
        if owner.lower().startswith(_NON_HUMAN_PREFIXES):
            raise SimulationError(
                "AI or automated agents cannot configure or overwrite RiskPolicyConfig"
            )
        if self.ai_override_allowed is not False:
            raise SimulationError("ai_override_allowed must remain False")

        _dec_range(self.max_position_weight, "max_position_weight", low=_ZERO, high=_ONE)
        _dec_range(
            self.max_daily_loss_pct,
            "max_daily_loss_pct",
            low=_ZERO,
            high=_ONE,
            inclusive_low=False,
        )
        _dec_range(
            self.max_drawdown_pct,
            "max_drawdown_pct",
            low=_ZERO,
            high=_ONE,
            inclusive_low=False,
        )
        _dec_range(
            self.max_unverified_rumor_weight,
            "max_unverified_rumor_weight",
            low=_ZERO,
            high=_ONE,
        )
        cash_res = _dec_range(
            self.min_cash_reserve_pct,
            "min_cash_reserve_pct",
            low=_ZERO,
            high=_ONE,
        )
        if cash_res == _ONE and self.max_position_weight > _ZERO:
            raise ValidationError("min_cash_reserve_pct == 1 leaves zero investable capacity")
        if (
            not isinstance(self.max_data_staleness, timedelta)
            or self.max_data_staleness <= timedelta(0)
        ):
            raise ValidationError("max_data_staleness must be a positive timedelta")


@dataclass(frozen=True, slots=True)
class PortfolioRiskState:
    """Point-in-time wallet & data freshness inputs inspected by RiskGate."""

    as_of: datetime
    equity: Decimal
    peak_equity: Decimal
    daily_start_equity: Decimal
    cash: Decimal
    current_position_weight: Decimal = _ZERO
    latest_data_at: datetime | None = None

    def __post_init__(self) -> None:
        _utc_aware(self.as_of, "as_of")
        if self.latest_data_at is not None:
            _utc_aware(self.latest_data_at, "latest_data_at")
        for attr in (
            "equity",
            "peak_equity",
            "daily_start_equity",
            "cash",
            "current_position_weight",
        ):
            val = getattr(self, attr)
            if isinstance(val, bool) or not isinstance(val, Decimal) or not val.is_finite():
                raise ValidationError(f"{attr} must be a finite Decimal")

    @property
    def drawdown_pct(self) -> Decimal:
        if self.peak_equity <= _ZERO or self.equity >= self.peak_equity:
            return _ZERO
        return (self.peak_equity - self.equity) / self.peak_equity

    @property
    def daily_loss_pct(self) -> Decimal:
        if self.daily_start_equity <= _ZERO or self.equity >= self.daily_start_equity:
            return _ZERO
        return (self.daily_start_equity - self.equity) / self.daily_start_equity


class RiskVerdictStatus(StrEnum):
    APPROVED = "approved"
    CAPPED = "capped"
    PASS_WAIT = "pass_wait"
    REJECTED_EMERGENCY_STOP = "rejected_emergency_stop"
    REJECTED_DRAWDOWN = "rejected_drawdown"
    REJECTED_DAILY_LOSS = "rejected_daily_loss"
    REJECTED_STALE_DATA = "rejected_stale_data"
    REJECTED_RUMOR_WEIGHT = "rejected_rumor_weight"
    REJECTED_POLICY_BYPASS = "rejected_policy_bypass"


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """Auditable RiskGate verdict holding final permitted weight <= proposed weight."""

    status: RiskVerdictStatus
    approved_weight: Decimal
    original_proposed_weight: Decimal
    approved_strategy_id: str | None
    reasons: tuple[str, ...]
    policy_version: str
    trigger_emergency_stop: bool = False

    @property
    def blocked(self) -> bool:
        return self.status not in {
            RiskVerdictStatus.APPROVED,
            RiskVerdictStatus.CAPPED,
            RiskVerdictStatus.PASS_WAIT,
        }

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "blocked": self.blocked,
            "approved_weight": str(self.approved_weight),
            "original_proposed_weight": str(self.original_proposed_weight),
            "approved_strategy_id": self.approved_strategy_id,
            "reasons": list(self.reasons),
            "policy_version": self.policy_version,
            "trigger_emergency_stop": self.trigger_emergency_stop,
        }


class RiskGate:
    """Independent deterministic circuit breaker isolating execution from AI prompts."""

    def __init__(self, policy: RiskPolicyConfig | None = None) -> None:
        self._policy = policy if policy is not None else RiskPolicyConfig()
        if not isinstance(self._policy, RiskPolicyConfig):
            raise ValidationError("policy must be a RiskPolicyConfig")
        self._emergency_stop = self._policy.emergency_stop
        self._stop_reason: str | None = (
            "policy emergency_stop configured" if self._policy.emergency_stop else None
        )

    @property
    def policy(self) -> RiskPolicyConfig:
        return self._policy

    @property
    def is_emergency_stop_active(self) -> bool:
        return self._emergency_stop or self._policy.emergency_stop

    def trigger_emergency_stop(self, *, reason: str) -> None:
        self._emergency_stop = True
        self._stop_reason = _non_empty(reason, "reason")

    def clear_emergency_stop(
        self, *, operator_id: str, is_human: bool = True
    ) -> None:
        clean_op = _non_empty(operator_id, "operator_id")
        if is_human is not True or clean_op.lower().startswith(_NON_HUMAN_PREFIXES):
            raise SimulationError("AI cannot clear RiskGate emergency stop")
        if self._policy.emergency_stop:
            raise SimulationError("cannot clear static policy.emergency_stop at runtime")
        self._emergency_stop = False
        self._stop_reason = None

    def evaluate(
        self,
        proposal: DecisionProposal,
        state: PortfolioRiskState,
        *,
        requested_policy_override: object | None = None,
    ) -> RiskDecision:
        """Independently accept, cap, or reject `DecisionProposal` cleanly."""
        if not isinstance(proposal, DecisionProposal):
            raise ValidationError("proposal must be a DecisionProposal")
        if not isinstance(state, PortfolioRiskState):
            raise ValidationError("state must be a PortfolioRiskState")

        def _reject(
            status: RiskVerdictStatus,
            reason: str,
            *,
            halt: bool = False,
        ) -> RiskDecision:
            return RiskDecision(
                status=status,
                approved_weight=_ZERO,
                original_proposed_weight=proposal.proposed_weight,
                approved_strategy_id=None,
                reasons=(reason,),
                policy_version=self._policy.policy_version,
                trigger_emergency_stop=halt,
            )

        if requested_policy_override is not None:
            return _reject(
                RiskVerdictStatus.REJECTED_POLICY_BYPASS,
                "blocked attempt by proposal/caller to override RiskGate policy",
            )
        if proposal.policy_version != self._policy.policy_version:
            return _reject(
                RiskVerdictStatus.REJECTED_POLICY_BYPASS,
                f"proposal policy_version '{proposal.policy_version}' != RiskGate '{self._policy.policy_version}'",
            )
        if self.is_emergency_stop_active:
            return _reject(
                RiskVerdictStatus.REJECTED_EMERGENCY_STOP,
                self._stop_reason or "emergency stop active",
                halt=True,
            )

        if (
            proposal.rumor_weight_used > self._policy.max_unverified_rumor_weight
            or (
                self._policy.max_unverified_rumor_weight == _ZERO
                and proposal.forecast.has_unverified_evidence
            )
        ):
            return _reject(
                RiskVerdictStatus.REJECTED_RUMOR_WEIGHT,
                "blocked exposure relying on unverified rumor/evidence weight beyond policy limit",
            )

        latest = state.latest_data_at if state.latest_data_at is not None else proposal.latest_data_at
        if latest > state.as_of:
            return _reject(
                RiskVerdictStatus.REJECTED_STALE_DATA,
                "invalid future data timestamp ahead of portfolio evaluation time",
            )
        age = state.as_of - latest
        if age > self._policy.max_data_staleness:
            return _reject(
                RiskVerdictStatus.REJECTED_STALE_DATA,
                f"stale market data age ({int(age.total_seconds())}s > "
                f"{int(self._policy.max_data_staleness.total_seconds())}s)",
            )

        if state.drawdown_pct >= self._policy.max_drawdown_pct:
            return _reject(
                RiskVerdictStatus.REJECTED_DRAWDOWN,
                f"portfolio drawdown {state.drawdown_pct:.4f} >= limit {self._policy.max_drawdown_pct}",
                halt=True,
            )
        if state.daily_loss_pct >= self._policy.max_daily_loss_pct:
            return _reject(
                RiskVerdictStatus.REJECTED_DAILY_LOSS,
                f"daily loss {state.daily_loss_pct:.4f} >= limit {self._policy.max_daily_loss_pct}",
            )

        if proposal.decision_kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE) or (
            proposal.proposed_weight == _ZERO
        ):
            return RiskDecision(
                status=RiskVerdictStatus.PASS_WAIT,
                approved_weight=_ZERO,
                original_proposed_weight=proposal.proposed_weight,
                approved_strategy_id=None,
                reasons=("WAIT/zero-weight proposal cleared at 0 weight",),
                policy_version=self._policy.policy_version,
            )

        investable_cap = min(
            self._policy.max_position_weight,
            _ONE - self._policy.min_cash_reserve_pct,
        )
        if investable_cap <= _ZERO:
            return RiskDecision(
                status=RiskVerdictStatus.CAPPED,
                approved_weight=_ZERO,
                original_proposed_weight=proposal.proposed_weight,
                approved_strategy_id=None,
                reasons=("policy cap allows zero exposure",),
                policy_version=self._policy.policy_version,
            )

        if proposal.proposed_weight > investable_cap:
            return RiskDecision(
                status=RiskVerdictStatus.CAPPED,
                approved_weight=investable_cap,
                original_proposed_weight=proposal.proposed_weight,
                approved_strategy_id=proposal.selected_strategy_id,
                reasons=(
                    f"capped proposed weight {proposal.proposed_weight} -> {investable_cap} "
                    f"under policy {self._policy.policy_version}",
                ),
                policy_version=self._policy.policy_version,
            )

        return RiskDecision(
            status=RiskVerdictStatus.APPROVED,
            approved_weight=proposal.proposed_weight,
            original_proposed_weight=proposal.proposed_weight,
            approved_strategy_id=proposal.selected_strategy_id,
            reasons=("proposal within all independent RiskGate limits",),
            policy_version=self._policy.policy_version,
        )
