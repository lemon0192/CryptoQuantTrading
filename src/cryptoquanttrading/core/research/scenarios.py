"""ScenarioPlanner and immutable pre-outcome ForecastRevisionLog (P6-F)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.forecasts import (
    ActionPlan,
    Decision,
    DecisionKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.core.research.evidence import EvidenceLedger
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.domain.models import AvailabilityMode, Market, Timeframe, _utc_aware
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class ScenarioTriad:
    """Explicit bull, bear, and sideways conditional market paths with triggers & invalidations."""

    bull: Scenario
    bear: Scenario
    sideways: Scenario

    def __post_init__(self) -> None:
        for attr, expected_name in (("bull", "bull"), ("bear", "bear"), ("sideways", "sideways")):
            sc = getattr(self, attr)
            if not isinstance(sc, Scenario):
                raise ValidationError(f"scenario triad '{attr}' must be a Scenario")
            if sc.name.strip().lower() != expected_name:
                raise ValidationError(
                    f"ScenarioTriad.{attr}.name must be '{expected_name}' (got '{sc.name}')"
                )

    def as_scenarios(self) -> tuple[Scenario, ...]:
        return (self.bull, self.bear, self.sideways)


@dataclass(frozen=True, slots=True)
class RevisionEntry:
    """Immutable audit link for an initial pre-outcome lock or subsequent forecast revision."""

    forecast: Forecast
    content_digest: str
    locked_at: datetime
    revision_reason: str
    previous_digest: str | None = None
    revised_after_expiry: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "forecast_id": self.forecast.forecast_id,
            "revision": self.forecast.revision,
            "as_of": self.forecast.as_of.isoformat(),
            "expires_at": self.forecast.expires_at.isoformat(),
            "locked_at": self.locked_at.isoformat(),
            "content_digest": self.content_digest,
            "previous_digest": self.previous_digest,
            "revision_reason": self.revision_reason,
            "revised_after_expiry": self.revised_after_expiry,
            "decision": self.forecast.decision.kind.value,
            "probabilities": {k: str(v) for k, v in self.forecast.probabilities.items()},
        }


class ForecastRevisionLog:
    """Append-only revision log enforcing pre-expiry initial locks and post-hoc new revisions."""

    def __init__(self) -> None:
        self._history: dict[str, list[RevisionEntry]] = {}

    def lock_initial(
        self,
        forecast: Forecast,
        *,
        locked_at: datetime | None = None,
        reason: str = "initial pre-outcome thesis lock",
    ) -> RevisionEntry:
        if not isinstance(forecast, Forecast):
            raise ValidationError("forecast must be a Forecast")
        if forecast.revision != 1:
            raise ValidationError("initial lock requires forecast.revision == 1")
        if forecast.forecast_id in self._history:
            raise SimulationError(
                f"forecast '{forecast.forecast_id}' revision 1 is already locked; "
                "use append_revision to record a new revision without overwriting"
            )
        lock_ts = locked_at if locked_at is not None else forecast.as_of
        _utc_aware(lock_ts, "locked_at")
        if lock_ts >= forecast.expires_at:
            raise SimulationError(
                f"cannot lock initial forecast '{forecast.forecast_id}' at/after expiry "
                f"({lock_ts.isoformat()} >= {forecast.expires_at.isoformat()})"
            )
        if lock_ts < forecast.as_of:
            raise SimulationError("locked_at cannot precede forecast.as_of")
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError("reason must be a non-empty string")

        digest = canonical_sha256(forecast.as_dict())
        entry = RevisionEntry(
            forecast=forecast,
            content_digest=digest,
            locked_at=lock_ts,
            revision_reason=reason,
            previous_digest=None,
            revised_after_expiry=False,
        )
        self._history[forecast.forecast_id] = [entry]
        return entry

    def append_revision(
        self,
        new_forecast: Forecast,
        *,
        revised_at: datetime,
        reason: str,
    ) -> RevisionEntry:
        if not isinstance(new_forecast, Forecast):
            raise ValidationError("new_forecast must be a Forecast")
        _utc_aware(revised_at, "revised_at")
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError("revision reason must be a non-empty string")

        chain = self._history.get(new_forecast.forecast_id)
        if not chain:
            raise SimulationError(
                f"cannot revise unknown forecast '{new_forecast.forecast_id}'; lock revision 1 first"
            )
        prev = chain[-1]
        expected_rev = prev.forecast.revision + 1
        if new_forecast.revision != expected_rev:
            raise SimulationError(
                f"revision must increment sequentially: expected {expected_rev}, got {new_forecast.revision}"
            )
        if revised_at < prev.locked_at:
            raise SimulationError("revised_at cannot move backward before previous lock time")

        initial_expiry = chain[0].forecast.expires_at
        digest = canonical_sha256(new_forecast.as_dict())
        entry = RevisionEntry(
            forecast=new_forecast,
            content_digest=digest,
            locked_at=revised_at,
            revision_reason=reason,
            previous_digest=prev.content_digest,
            revised_after_expiry=revised_at >= initial_expiry,
        )
        chain.append(entry)
        return entry

    def revisions(self, forecast_id: str) -> tuple[RevisionEntry, ...]:
        chain = self._history.get(forecast_id)
        if not chain:
            raise ValidationError(f"forecast '{forecast_id}' not found in revision log")
        return tuple(chain)

    def initial_revision(self, forecast_id: str) -> RevisionEntry:
        """Return immutable pre-outcome revision 1 benchmark."""
        return self.revisions(forecast_id)[0]

    def latest_revision(self, forecast_id: str) -> RevisionEntry:
        return self.revisions(forecast_id)[-1]

    def as_dict(self) -> dict[str, object]:
        return {
            fid: [entry.as_dict() for entry in chain]
            for fid, chain in sorted(self._history.items())
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)


class ScenarioPlanner:
    """Constructs tri-regime conditional Forecasts (bull/bear/sideways) and manages revisions."""

    @staticmethod
    def build_forecast(
        *,
        forecast_id: str,
        as_of: datetime,
        market: Market,
        timeframe: Timeframe,
        horizon: timedelta,
        triad: ScenarioTriad,
        probabilities: Mapping[str, Decimal],
        thresholds: Mapping[str, Decimal],
        evidence_ledger: EvidenceLedger,
        cited_evidence_ids: Sequence[str],
        invalidation: str,
        decision_kind: DecisionKind,
        rationale: str,
        model_version: str,
        risk_policy_version: str,
        prompt_version: str | None = None,
        selected_strategy_id: str | None = None,
        target_weight: Decimal = _ZERO,
        entry_trigger: str = "Await explicit scenario trigger confirmation",
        availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
        revision: int = 1,
        revision_log: ForecastRevisionLog | None = None,
    ) -> Forecast:
        if not isinstance(triad, ScenarioTriad):
            raise ValidationError("triad must be a ScenarioTriad (bull, bear, sideways)")
        if not isinstance(evidence_ledger, EvidenceLedger):
            raise ValidationError("evidence_ledger must be an EvidenceLedger")
        if not cited_evidence_ids:
            raise ValidationError("cited_evidence_ids must include at least one admissible evidence ID")

        admissible = evidence_ledger.require_strict_admissible(
            cited_evidence_ids, as_of, mode=availability_mode
        )
        ev_refs = tuple(rec.to_forecast_evidence() for rec in admissible)

        decision = Decision(
            decision_id=f"dec-{forecast_id}-r{revision}",
            forecast_id=forecast_id,
            as_of=as_of,
            kind=decision_kind,
            selected_strategy_id=selected_strategy_id,
            target_weight=target_weight,
            rationale=rationale,
            risk_policy_version=risk_policy_version,
        )
        action_plan = ActionPlan(
            plan_id=f"plan-{forecast_id}-r{revision}",
            forecast_id=forecast_id,
            decision=decision,
            market=market,
            timeframe=timeframe,
            entry_trigger=entry_trigger,
            invalidation_condition=invalidation,
            max_target_weight=target_weight,
            recommended_strategy_id=selected_strategy_id,
            simulation_only=True,
        )
        forecast = Forecast(
            forecast_id=forecast_id,
            as_of=as_of,
            market=market,
            horizon=horizon,
            target="return_class",
            thresholds=thresholds,
            probabilities=probabilities,
            evidence_refs=ev_refs,
            scenarios=triad.as_scenarios(),
            invalidation=invalidation,
            decision=decision,
            model_version=model_version,
            risk_policy_version=risk_policy_version,
            prompt_version=prompt_version,
            revision=revision,
            action_plan=action_plan,
        )
        if revision_log is not None and revision == 1:
            revision_log.lock_initial(forecast, locked_at=as_of)
        return forecast

    @staticmethod
    def create_revision(
        previous: Forecast,
        *,
        revised_at: datetime,
        reason: str,
        probabilities: Mapping[str, Decimal] | None = None,
        triad: ScenarioTriad | None = None,
        decision_kind: DecisionKind | None = None,
        selected_strategy_id: str | None = None,
        target_weight: Decimal | None = None,
        invalidation: str | None = None,
        rationale: str | None = None,
        revision_log: ForecastRevisionLog | None = None,
    ) -> Forecast:
        """Create immutable next-revision Forecast without mutating prior predictions."""
        _utc_aware(revised_at, "revised_at")
        if revised_at < previous.as_of:
            raise SimulationError("revised_at cannot precede previous.as_of")
        next_rev = previous.revision + 1
        d_kind = decision_kind if decision_kind is not None else previous.decision.kind
        strat_id = (
            selected_strategy_id
            if decision_kind is not None or selected_strategy_id is not None
            else previous.decision.selected_strategy_id
        )
        weight = target_weight if target_weight is not None else previous.decision.target_weight
        if d_kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE):
            strat_id = None
            weight = _ZERO

        new_decision = Decision(
            decision_id=f"dec-{previous.forecast_id}-r{next_rev}",
            forecast_id=previous.forecast_id,
            as_of=previous.as_of,
            kind=d_kind,
            selected_strategy_id=strat_id,
            target_weight=weight,
            rationale=rationale or f"{previous.decision.rationale} [rev {next_rev}: {reason}]",
            risk_policy_version=previous.risk_policy_version,
        )
        prev_plan = previous.action_plan
        new_invalidation = invalidation or previous.invalidation
        new_plan = (
            ActionPlan(
                plan_id=f"plan-{previous.forecast_id}-r{next_rev}",
                forecast_id=previous.forecast_id,
                decision=new_decision,
                market=previous.market,
                timeframe=prev_plan.timeframe,
                entry_trigger=prev_plan.entry_trigger,
                invalidation_condition=new_invalidation,
                max_target_weight=weight,
                recommended_strategy_id=strat_id,
                simulation_only=True,
            )
            if prev_plan is not None
            else None
        )
        scenarios = triad.as_scenarios() if triad is not None else previous.scenarios
        revised = Forecast(
            forecast_id=previous.forecast_id,
            as_of=previous.as_of,
            market=previous.market,
            horizon=previous.horizon,
            target=previous.target,
            thresholds=previous.thresholds,
            probabilities=probabilities if probabilities is not None else previous.probabilities,
            evidence_refs=previous.evidence_refs,
            scenarios=scenarios,
            invalidation=new_invalidation,
            decision=new_decision,
            model_version=previous.model_version,
            risk_policy_version=previous.risk_policy_version,
            prompt_version=previous.prompt_version,
            revision=next_rev,
            action_plan=new_plan,
        )
        if revision_log is not None:
            revision_log.append_revision(revised, revised_at=revised_at, reason=reason)
        return revised
