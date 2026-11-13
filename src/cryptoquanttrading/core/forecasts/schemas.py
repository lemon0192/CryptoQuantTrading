"""Immutable Forecast, Scenario, Evidence, Decision, and ActionPlan schemas (P3-E).

Forecast records are strictly separate from order execution (`simulation_only=True`)
and enforce point-in-time evidence boundaries, probability simplex sums,
invalidation criteria, wait/abstain discipline, and model/policy provenance.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Market,
    Timeframe,
    _utc_aware,
)
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_PROB_SUM_TOLERANCE = Decimal("0.000001")


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value


def _finite_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"{name} must be a finite Decimal")
    return value


class EvidenceKind(StrEnum):
    VERIFIED_MARKET_DATA = "verified_market_data"
    VERIFIED_PUBLIC_FACT = "verified_public_fact"
    UNVERIFIED_PUBLIC_RUMOR = "unverified_public_rumor"
    MODEL_INTERPRETATION = "model_interpretation"


class DecisionKind(StrEnum):
    WAIT = "WAIT"
    NO_TRADE = "NO_TRADE"
    SELECT_STRATEGY = "SELECT_STRATEGY"
    REDUCE_RISK = "REDUCE_RISK"


@dataclass(frozen=True, slots=True)
class Evidence:
    """Attribution and temporal provenance record supporting or refuting a forecast."""

    evidence_id: str
    kind: EvidenceKind
    source: str
    summary: str
    available_at: datetime | None = None
    observed_at: datetime | None = None
    snapshot_id: str | None = None

    def __post_init__(self) -> None:
        _non_empty(self.evidence_id, "evidence_id")
        if not isinstance(self.kind, EvidenceKind):
            raise ValidationError("kind must be an EvidenceKind")
        _non_empty(self.source, "source")
        _non_empty(self.summary, "summary")
        if self.available_at is not None:
            _utc_aware(self.available_at, "available_at")
        if self.observed_at is not None:
            _utc_aware(self.observed_at, "observed_at")
            if self.available_at is not None and self.observed_at < self.available_at:
                raise ValidationError("evidence.observed_at cannot precede available_at")
        if self.snapshot_id is not None:
            _non_empty(self.snapshot_id, "snapshot_id")

    def is_replay_eligible(
        self,
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> bool:
        """Exclude unverified rumors or unproven/unknown-time items under strict replay."""
        _utc_aware(as_of, "as_of")
        if not isinstance(mode, AvailabilityMode):
            raise ValidationError("mode must be an AvailabilityMode")
        if self.kind is EvidenceKind.UNVERIFIED_PUBLIC_RUMOR:
            return False
        if self.available_at is None or self.available_at > as_of:
            return False
        if mode is AvailabilityMode.STRICT_OBSERVED:
            return self.observed_at is not None and self.observed_at <= as_of
        return True

    def as_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "kind": self.kind.value,
            "source": self.source,
            "summary": self.summary,
            "available_at": self.available_at.isoformat() if self.available_at else None,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "snapshot_id": self.snapshot_id,
        }


@dataclass(frozen=True, slots=True)
class Scenario:
    """Conditional future path with explicit trigger and invalidation conditions."""

    name: str
    trigger_condition: str
    invalidation: str
    implied_bias: str = "neutral"

    def __post_init__(self) -> None:
        _non_empty(self.name, "scenario.name")
        _non_empty(self.trigger_condition, "scenario.trigger_condition")
        _non_empty(self.invalidation, "scenario.invalidation")
        _non_empty(self.implied_bias, "scenario.implied_bias")

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "trigger_condition": self.trigger_condition,
            "invalidation": self.invalidation,
            "implied_bias": self.implied_bias,
        }


@dataclass(frozen=True, slots=True)
class Decision:
    """Auditable research/simulation stance separate from any exchange execution."""

    decision_id: str
    forecast_id: str
    as_of: datetime
    kind: DecisionKind
    rationale: str
    risk_policy_version: str
    selected_strategy_id: str | None = None
    target_weight: Decimal = _ZERO

    def __post_init__(self) -> None:
        _non_empty(self.decision_id, "decision_id")
        _non_empty(self.forecast_id, "forecast_id")
        _utc_aware(self.as_of, "as_of")
        if not isinstance(self.kind, DecisionKind):
            raise ValidationError("decision.kind must be a DecisionKind")
        _non_empty(self.rationale, "decision.rationale")
        _non_empty(self.risk_policy_version, "decision.risk_policy_version")
        weight = _finite_decimal(self.target_weight, "decision.target_weight")
        if weight < _ZERO or weight > _ONE:
            raise ValidationError("decision.target_weight must be within [0, 1]")

        if self.kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE):
            if self.selected_strategy_id is not None:
                raise ValidationError(
                    f"{self.kind.value} decision cannot select a trading strategy"
                )
            if weight != _ZERO:
                raise ValidationError(f"{self.kind.value} decision must have zero target_weight")
        elif self.kind is DecisionKind.SELECT_STRATEGY:
            _non_empty(self.selected_strategy_id, "decision.selected_strategy_id")
            if weight == _ZERO:
                raise ValidationError("SELECT_STRATEGY decision requires target_weight > 0")
        elif self.kind is DecisionKind.REDUCE_RISK and self.selected_strategy_id is not None:
            _non_empty(self.selected_strategy_id, "decision.selected_strategy_id")

    def as_dict(self) -> dict[str, object]:
        return {
            "decision_id": self.decision_id,
            "forecast_id": self.forecast_id,
            "as_of": self.as_of.isoformat(),
            "kind": self.kind.value,
            "selected_strategy_id": self.selected_strategy_id,
            "target_weight": str(self.target_weight),
            "rationale": self.rationale,
            "risk_policy_version": self.risk_policy_version,
        }


@dataclass(frozen=True, slots=True)
class ActionPlan:
    """Simulation-only conditional plan linked to a Decision; never authorizes live orders."""

    plan_id: str
    forecast_id: str
    decision: Decision
    market: Market
    timeframe: Timeframe
    entry_trigger: str
    invalidation_condition: str
    max_target_weight: Decimal = _ZERO
    recommended_strategy_id: str | None = None
    simulation_only: bool = True

    def __post_init__(self) -> None:
        _non_empty(self.plan_id, "plan_id")
        _non_empty(self.forecast_id, "forecast_id")
        if not isinstance(self.decision, Decision):
            raise ValidationError("action_plan.decision must be a Decision")
        if self.decision.forecast_id != self.forecast_id:
            raise ValidationError("action_plan.forecast_id must match decision.forecast_id")
        if not isinstance(self.market, Market):
            raise ValidationError("action_plan.market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("action_plan.timeframe must be a Timeframe")
        _non_empty(self.entry_trigger, "action_plan.entry_trigger")
        _non_empty(self.invalidation_condition, "action_plan.invalidation_condition")
        if self.simulation_only is not True:
            raise ValidationError("ActionPlan cannot disable simulation_only (live execution prohibited)")
        cap = _finite_decimal(self.max_target_weight, "action_plan.max_target_weight")
        if cap < _ZERO or cap > _ONE:
            raise ValidationError("action_plan.max_target_weight must be within [0, 1]")
        if self.recommended_strategy_id != self.decision.selected_strategy_id:
            raise ValidationError(
                "action_plan.recommended_strategy_id must match decision.selected_strategy_id"
            )
        if cap < self.decision.target_weight:
            raise ValidationError(
                "action_plan.max_target_weight cannot be below decision.target_weight"
            )
        if self.decision.kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE) and cap != _ZERO:
            raise ValidationError(
                f"{self.decision.kind.value} action plan must keep max_target_weight == 0"
            )

    def as_dict(self) -> dict[str, object]:
        return {
            "plan_id": self.plan_id,
            "forecast_id": self.forecast_id,
            "decision_id": self.decision.decision_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "recommended_strategy_id": self.recommended_strategy_id,
            "max_target_weight": str(self.max_target_weight),
            "entry_trigger": self.entry_trigger,
            "invalidation_condition": self.invalidation_condition,
            "simulation_only": self.simulation_only,
        }


@dataclass(frozen=True, slots=True)
class Forecast:
    """Immutable, auditable market forecast and decision envelope independent of execution."""

    forecast_id: str
    as_of: datetime
    market: Market
    horizon: timedelta
    target: str
    thresholds: Mapping[str, Decimal]
    probabilities: Mapping[str, Decimal]
    evidence_refs: tuple[Evidence, ...]
    scenarios: tuple[Scenario, ...]
    invalidation: str
    decision: Decision
    model_version: str
    risk_policy_version: str
    prompt_version: str | None = None
    revision: int = 1
    action_plan: ActionPlan | None = field(default=None)

    def __post_init__(self) -> None:
        _non_empty(self.forecast_id, "forecast_id")
        _utc_aware(self.as_of, "as_of")
        if not isinstance(self.market, Market):
            raise ValidationError("forecast.market must be a Market")
        if not isinstance(self.horizon, timedelta) or self.horizon <= timedelta(0):
            raise ValidationError("forecast.horizon must be a positive timedelta")
        _non_empty(self.target, "forecast.target")
        _non_empty(self.invalidation, "forecast.invalidation")
        _non_empty(self.model_version, "forecast.model_version")
        _non_empty(self.risk_policy_version, "forecast.risk_policy_version")
        if self.prompt_version is not None:
            _non_empty(self.prompt_version, "forecast.prompt_version")
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < 1:
            raise ValidationError("forecast.revision must be an integer >= 1")

        if not isinstance(self.thresholds, Mapping):
            raise ValidationError("forecast.thresholds must be a mapping")
        clean_thresholds: dict[str, Decimal] = {}
        for k, v in sorted(self.thresholds.items()):
            _non_empty(k, "threshold key")
            clean_thresholds[k] = _finite_decimal(v, f"thresholds[{k}]")
        if (
            "down_below" in clean_thresholds
            and "up_above" in clean_thresholds
            and clean_thresholds["down_below"] >= clean_thresholds["up_above"]
        ):
            raise ValidationError("thresholds['down_below'] must be below thresholds['up_above']")
        object.__setattr__(self, "thresholds", MappingProxyType(clean_thresholds))

        if not isinstance(self.probabilities, Mapping) or len(self.probabilities) < 2:
            raise ValidationError("forecast.probabilities must define at least 2 mutually exclusive outcomes")
        clean_probs: dict[str, Decimal] = {}
        prob_sum = _ZERO
        for outcome, raw_p in sorted(self.probabilities.items()):
            _non_empty(outcome, "outcome name")
            p = _finite_decimal(raw_p, f"probabilities[{outcome}]")
            if p < _ZERO or p > _ONE:
                raise ValidationError(f"probability '{outcome}' must be within [0, 1]")
            clean_probs[outcome] = p
            prob_sum += p
        if abs(prob_sum - _ONE) > _PROB_SUM_TOLERANCE:
            raise ValidationError(
                f"forecast probabilities must sum to 1 (got {prob_sum})"
            )
        object.__setattr__(self, "probabilities", MappingProxyType(clean_probs))

        ev_tuple = tuple(self.evidence_refs)
        if not ev_tuple:
            raise ValidationError("forecast.evidence_refs must contain at least one Evidence")
        for ev in ev_tuple:
            if not isinstance(ev, Evidence):
                raise ValidationError("evidence_refs must contain Evidence instances")
            if ev.available_at is not None and ev.available_at > self.as_of:
                raise ValidationError(
                    f"evidence '{ev.evidence_id}' has future available_at after forecast.as_of"
                )
            if ev.observed_at is not None and ev.observed_at > self.as_of:
                raise ValidationError(
                    f"evidence '{ev.evidence_id}' has future observed_at after forecast.as_of"
                )
        object.__setattr__(self, "evidence_refs", ev_tuple)

        sc_tuple = tuple(self.scenarios)
        if not sc_tuple:
            raise ValidationError("forecast.scenarios must contain at least one Scenario")
        for sc in sc_tuple:
            if not isinstance(sc, Scenario):
                raise ValidationError("scenarios must contain Scenario instances")
        object.__setattr__(self, "scenarios", sc_tuple)

        if not isinstance(self.decision, Decision):
            raise ValidationError("forecast.decision must be a Decision")
        if self.decision.forecast_id != self.forecast_id:
            raise ValidationError("decision.forecast_id must match forecast_id")
        if self.decision.as_of != self.as_of:
            raise ValidationError("decision.as_of must match forecast.as_of")
        if self.decision.risk_policy_version != self.risk_policy_version:
            raise ValidationError("decision.risk_policy_version must match forecast.risk_policy_version")

        if self.action_plan is not None:
            if not isinstance(self.action_plan, ActionPlan):
                raise ValidationError("action_plan must be an ActionPlan")
            if self.action_plan.forecast_id != self.forecast_id:
                raise ValidationError("action_plan.forecast_id must match forecast_id")
            if self.action_plan.decision != self.decision:
                raise ValidationError("action_plan.decision must match forecast.decision")
            if self.action_plan.market != self.market:
                raise ValidationError("action_plan.market must match forecast.market")

    @property
    def expires_at(self) -> datetime:
        """Earliest UTC timestamp when realized outcome for this horizon may be evaluated."""
        return self.as_of + self.horizon

    @property
    def has_unverified_evidence(self) -> bool:
        return any(
            ev.kind is EvidenceKind.UNVERIFIED_PUBLIC_RUMOR or ev.available_at is None
            for ev in self.evidence_refs
        )

    def strict_replay_evidence(
        self, *, mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED
    ) -> tuple[Evidence, ...]:
        """Return only evidence legally admissible under point-in-time replay."""
        return tuple(ev for ev in self.evidence_refs if ev.is_replay_eligible(self.as_of, mode=mode))

    def as_dict(self) -> dict[str, object]:
        return {
            "forecast_id": self.forecast_id,
            "revision": self.revision,
            "as_of": self.as_of.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "horizon_seconds": int(self.horizon.total_seconds()),
            "target": self.target,
            "thresholds": {k: str(v) for k, v in self.thresholds.items()},
            "probabilities": {k: str(v) for k, v in self.probabilities.items()},
            "evidence_refs": [ev.as_dict() for ev in self.evidence_refs],
            "scenarios": [sc.as_dict() for sc in self.scenarios],
            "invalidation": self.invalidation,
            "decision": self.decision.as_dict(),
            "action_plan": self.action_plan.as_dict() if self.action_plan else None,
            "model_version": self.model_version,
            "prompt_version": self.prompt_version,
            "risk_policy_version": self.risk_policy_version,
        }
