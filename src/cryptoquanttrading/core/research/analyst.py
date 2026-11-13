"""Pure AI contextual analyst port, quantitative guardrails, and safe abstention (P6-G)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from cryptoquanttrading.core.forecasts import (
    ActionPlan,
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.core.research.evidence import (
    EvidenceLedger,
    EvidenceRecord,
    ExcludedEvidenceRecord,
    LedgerClaimCategory,
)
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.core.research.scenarios import ScenarioPlanner, ScenarioTriad
from cryptoquanttrading.core.strategies import default_strategy_registry
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Market,
    Timeframe,
    _utc_aware,
)
from cryptoquanttrading.errors import (
    DataSourceError,
    SimulationError,
    StrategyError,
    ValidationError,
)

_ZERO = Decimal("0")
_ONE = Decimal("1")


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value.strip()


def _parse_decimal(value: object, name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValidationError(f"{name} cannot be boolean")
    try:
        if isinstance(value, Decimal):
            d = value
        elif isinstance(value, (int, str)):
            d = Decimal(str(value).strip())
        elif isinstance(value, float):
            d = Decimal(str(value))
        else:
            raise ValidationError(f"{name} must be numeric")
    except InvalidOperation as exc:
        raise ValidationError(f"{name} is not a valid Decimal: {value!r}") from exc
    if not d.is_finite():
        raise ValidationError(f"{name} must be finite")
    return d


def _normalize_canonical_mapping(
    raw: Mapping[str, object],
    *,
    name: str,
    convert_floats: bool = False,
) -> MappingProxyType[str, object]:
    if not isinstance(raw, Mapping):
        raise ValidationError(f"{name} must be a mapping")
    out: dict[str, object] = {}
    for k, v in sorted(raw.items()):
        key = _non_empty(k, f"{name} key")
        if isinstance(v, float) and convert_floats:
            val: object = _parse_decimal(v, f"{name}[{key}]")
        else:
            val = v
        out[key] = val
    canonical_sha256(out)
    return MappingProxyType(out)


class AnalystOutcomeStatus(StrEnum):
    """Audit classification for AI contextual thesis evaluation."""

    ACCEPTED = "accepted"
    ABSTAINED_NO_EVIDENCE = "abstained_no_evidence"
    ABSTAINED_ON_TIMEOUT = "abstained_on_timeout"
    ABSTAINED_ON_SCHEMA_ERROR = "abstained_on_schema_error"
    ABSTAINED_ON_EVIDENCE_ERROR = "abstained_on_evidence_error"
    ABSTAINED_ON_QUANT_CONFLICT = "abstained_on_quant_conflict"
    ABSTAINED_ON_POLICY_ERROR = "abstained_on_policy_error"
    ABSTAINED_ON_ADAPTER_ERROR = "abstained_on_adapter_error"


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    """Point-in-time request gating what evidence and strategies an analyst may reference."""

    forecast_id: str
    as_of: datetime
    market: Market
    timeframe: Timeframe
    horizon: timedelta
    thresholds: Mapping[str, Decimal]
    quantitative_snapshot: Mapping[str, object]
    evidence_ledger: EvidenceLedger
    allowed_strategy_ids: tuple[str, ...] | None = None
    max_target_weight: Decimal = _ONE
    risk_policy_version: str = "policy-v1"
    availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED
    timeout_seconds: Decimal = Decimal("5")
    quant_tolerance: Decimal = Decimal("0.0001")

    def __post_init__(self) -> None:
        _non_empty(self.forecast_id, "forecast_id")
        _utc_aware(self.as_of, "as_of")
        if not isinstance(self.market, Market):
            raise ValidationError("market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("timeframe must be a Timeframe")
        if not isinstance(self.horizon, timedelta) or self.horizon <= timedelta(0):
            raise ValidationError("horizon must be a positive timedelta")
        if not isinstance(self.evidence_ledger, EvidenceLedger):
            raise ValidationError("evidence_ledger must be an EvidenceLedger")
        if not isinstance(self.availability_mode, AvailabilityMode):
            raise ValidationError("availability_mode must be an AvailabilityMode")
        _non_empty(self.risk_policy_version, "risk_policy_version")

        clean_thresholds = {
            _non_empty(k, "threshold key"): _parse_decimal(v, f"thresholds[{k}]")
            for k, v in sorted(self.thresholds.items())
        }
        object.__setattr__(self, "thresholds", MappingProxyType(clean_thresholds))
        object.__setattr__(
            self,
            "quantitative_snapshot",
            _normalize_canonical_mapping(
                self.quantitative_snapshot, name="quantitative_snapshot"
            ),
        )

        registry = default_strategy_registry()
        if self.allowed_strategy_ids is None:
            ids = tuple(desc.strategy_id for desc in registry.list_descriptors())
        else:
            ids = tuple(_non_empty(s, "allowed_strategy_id") for s in self.allowed_strategy_ids)
            if not ids:
                raise ValidationError("allowed_strategy_ids cannot be empty when specified")
            for sid in ids:
                registry.get(sid)
        object.__setattr__(self, "allowed_strategy_ids", ids)

        cap = _parse_decimal(self.max_target_weight, "max_target_weight")
        if cap < _ZERO or cap > _ONE:
            raise ValidationError("max_target_weight must be within [0, 1]")
        object.__setattr__(self, "max_target_weight", cap)

        timeout = _parse_decimal(self.timeout_seconds, "timeout_seconds")
        if timeout <= _ZERO:
            raise ValidationError("timeout_seconds must be positive")
        object.__setattr__(self, "timeout_seconds", timeout)

        tol = _parse_decimal(self.quant_tolerance, "quant_tolerance")
        if tol < _ZERO:
            raise ValidationError("quant_tolerance cannot be negative")
        object.__setattr__(self, "quant_tolerance", tol)


@dataclass(frozen=True, slots=True)
class FilteredAnalysisContext:
    """Sanitized analyst input strictly scrubbed of unverified rumors and future leaks."""

    forecast_id: str
    as_of: datetime
    market: Market
    timeframe: Timeframe
    horizon: timedelta
    thresholds: Mapping[str, Decimal]
    quantitative_snapshot: Mapping[str, object]
    admissible_evidence: tuple[EvidenceRecord, ...]
    allowed_strategy_ids: tuple[str, ...]
    max_target_weight: Decimal
    risk_policy_version: str
    timeout_seconds: Decimal

    def as_prompt_payload(self) -> dict[str, object]:
        """Serialize strictly filtered context to deterministic JSON-safe dictionary."""
        return {
            "forecast_id": self.forecast_id,
            "as_of": self.as_of.isoformat(),
            "market": {
                "exchange": self.market.exchange.value,
                "kind": self.market.kind.value,
                "symbol": self.market.symbol,
            },
            "timeframe": self.timeframe.value,
            "horizon_seconds": int(self.horizon.total_seconds()),
            "thresholds": {k: str(v) for k, v in self.thresholds.items()},
            "quantitative_snapshot": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.quantitative_snapshot.items()
            },
            "admissible_evidence": [rec.as_dict() for rec in self.admissible_evidence],
            "allowed_strategy_ids": list(self.allowed_strategy_ids),
            "max_target_weight": str(self.max_target_weight),
            "risk_policy_version": self.risk_policy_version,
        }


@dataclass(frozen=True, slots=True)
class ContextualThesisResponse:
    """Validated structured thesis output returned by an AI or rule-based context analyst."""

    summary: str
    probabilities: Mapping[str, Decimal]
    triad: ScenarioTriad
    cited_evidence_ids: tuple[str, ...]
    invalidation: str
    decision_kind: DecisionKind
    selected_strategy_id: str | None = None
    target_weight: Decimal = _ZERO
    entry_trigger: str = "Await explicit scenario trigger confirmation"
    rationale: str = ""
    model_version: str = "rule-based-v1"
    prompt_version: str = "context-v1"
    claimed_metrics: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        _non_empty(self.summary, "summary")
        _non_empty(self.invalidation, "invalidation")
        _non_empty(self.entry_trigger, "entry_trigger")
        _non_empty(self.model_version, "model_version")
        _non_empty(self.prompt_version, "prompt_version")
        if not isinstance(self.triad, ScenarioTriad):
            raise ValidationError("triad must be a ScenarioTriad")
        if not isinstance(self.decision_kind, DecisionKind):
            raise ValidationError("decision_kind must be a DecisionKind")
        cited = tuple(_non_empty(eid, "cited_evidence_id") for eid in self.cited_evidence_ids)
        if not cited:
            raise ValidationError("cited_evidence_ids must include at least one evidence_id")
        object.__setattr__(self, "cited_evidence_ids", cited)

        clean_probs = {
            _non_empty(k, "probability key"): _parse_decimal(v, f"probabilities[{k}]")
            for k, v in sorted(self.probabilities.items())
        }
        object.__setattr__(self, "probabilities", MappingProxyType(clean_probs))

        weight = _parse_decimal(self.target_weight, "target_weight")
        object.__setattr__(self, "target_weight", weight)

        rationale_txt = self.rationale.strip() if isinstance(self.rationale, str) else ""
        object.__setattr__(self, "rationale", rationale_txt or self.summary)

        object.__setattr__(
            self,
            "claimed_metrics",
            _normalize_canonical_mapping(
                self.claimed_metrics, name="claimed_metrics", convert_floats=True
            ),
        )


def _strip_markdown_fences(raw_text: str) -> str:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 2 and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


def _parse_scenario(obj: object, expected_name: str) -> Scenario:
    if isinstance(obj, Scenario):
        return obj
    if not isinstance(obj, Mapping):
        raise ValidationError(f"scenarios.{expected_name} must be an object")
    name = str(obj.get("name", expected_name))
    return Scenario(
        name=name,
        trigger_condition=_non_empty(
            obj.get("trigger_condition"), f"scenarios.{expected_name}.trigger_condition"
        ),
        invalidation=_non_empty(
            obj.get("invalidation"), f"scenarios.{expected_name}.invalidation"
        ),
        implied_bias=str(obj.get("implied_bias", expected_name)),
    )


def parse_thesis_payload(
    raw: str | Mapping[str, object] | ContextualThesisResponse,
) -> ContextualThesisResponse:
    """Strictly parse and validate raw JSON string or mapping into ContextualThesisResponse."""
    if isinstance(raw, ContextualThesisResponse):
        return raw
    if isinstance(raw, str):
        cleaned = _strip_markdown_fences(raw)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"invalid JSON thesis payload: {exc}") from exc
    elif isinstance(raw, Mapping):
        data = dict(raw)
    else:
        raise ValidationError("analyst response must be JSON string, mapping, or thesis object")

    if not isinstance(data, Mapping):
        raise ValidationError("thesis JSON root must be an object")

    raw_probs = data.get("probabilities")
    if not isinstance(raw_probs, Mapping) or len(raw_probs) < 2:
        raise ValidationError("probabilities must be an object with at least 2 outcomes")
    probabilities = {
        str(k): _parse_decimal(v, f"probabilities.{k}") for k, v in raw_probs.items()
    }

    raw_scenarios = data.get("scenarios")
    if not isinstance(raw_scenarios, Mapping):
        raise ValidationError("scenarios must be an object with bull, bear, and sideways")
    triad = ScenarioTriad(
        bull=_parse_scenario(raw_scenarios.get("bull"), "bull"),
        bear=_parse_scenario(raw_scenarios.get("bear"), "bear"),
        sideways=_parse_scenario(raw_scenarios.get("sideways"), "sideways"),
    )

    raw_cited = data.get("cited_evidence_ids")
    if not isinstance(raw_cited, Sequence) or isinstance(raw_cited, (str, bytes)):
        raise ValidationError("cited_evidence_ids must be an array of strings")
    cited_ids = tuple(_non_empty(eid, "cited_evidence_id") for eid in raw_cited)

    raw_decision = _non_empty(data.get("decision_kind"), "decision_kind").upper()
    try:
        decision_kind = DecisionKind(raw_decision)
    except ValueError as exc:
        raise ValidationError(f"unsupported decision_kind: {raw_decision}") from exc

    sel = data.get("selected_strategy_id")
    selected_strategy_id = str(sel).strip() if sel is not None and str(sel).strip() else None

    claimed_raw = data.get("claimed_metrics", {})
    if not isinstance(claimed_raw, Mapping):
        raise ValidationError("claimed_metrics must be an object")

    return ContextualThesisResponse(
        summary=_non_empty(data.get("summary"), "summary"),
        probabilities=probabilities,
        triad=triad,
        cited_evidence_ids=cited_ids,
        invalidation=_non_empty(data.get("invalidation"), "invalidation"),
        decision_kind=decision_kind,
        selected_strategy_id=selected_strategy_id,
        target_weight=_parse_decimal(data.get("target_weight", "0"), "target_weight"),
        entry_trigger=str(
            data.get("entry_trigger") or "Await explicit scenario trigger confirmation"
        ),
        rationale=str(data.get("rationale") or data.get("summary") or ""),
        model_version=str(data.get("model_version") or "local-llm"),
        prompt_version=str(data.get("prompt_version") or "context-v1"),
        claimed_metrics=claimed_raw,
    )


@runtime_checkable
class AIContextAnalyst(Protocol):
    """Boundary port implemented by deterministic rule-based or optional LLM adapters."""

    def synthesize(
        self, context: FilteredAnalysisContext
    ) -> str | Mapping[str, object] | ContextualThesisResponse:
        """Synthesize contextual thesis strictly from filtered admissible evidence."""


@dataclass(frozen=True, slots=True)
class AnalystOutcome:
    """Auditable decision wrapper pairing accepted or fallback WAIT Forecast with gate diagnostics."""

    status: AnalystOutcomeStatus
    forecast: Forecast
    admissible_evidence_ids: tuple[str, ...]
    excluded_evidence: tuple[ExcludedEvidenceRecord, ...]
    warnings: tuple[str, ...] = ()
    rejection_reason: str | None = None
    raw_response_digest: str | None = None

    @property
    def abstained(self) -> bool:
        return self.status is not AnalystOutcomeStatus.ACCEPTED

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "abstained": self.abstained,
            "rejection_reason": self.rejection_reason,
            "raw_response_digest": self.raw_response_digest,
            "admissible_evidence_ids": list(self.admissible_evidence_ids),
            "excluded_evidence": [ex.as_dict() for ex in self.excluded_evidence],
            "warnings": list(self.warnings),
            "forecast": self.forecast.as_dict(),
        }


class RuleBasedContextAnalyst:
    """Offline deterministic context analyst requiring zero external LLM infrastructure."""

    def __init__(self, *, model_version: str = "rule-based-context-v1") -> None:
        self._model_version = _non_empty(model_version, "model_version")

    def synthesize(self, context: FilteredAnalysisContext) -> ContextualThesisResponse:
        if not context.admissible_evidence:
            raise ValidationError("no admissible evidence available for contextual thesis")

        snap = context.quantitative_snapshot
        trend_raw = snap.get("trend_score", _ZERO)
        trend_score = (
            _parse_decimal(trend_raw, "trend_score")
            if isinstance(trend_raw, (Decimal, int, str))
            else _ZERO
        )
        allow_risk_on = snap.get("allow_risk_on", True) is not False
        drawdown_halted = snap.get("drawdown_halted", False) is True
        trend_direction = str(snap.get("trend_direction", "")).lower()

        if trend_direction == "bullish" and trend_score <= _ZERO:
            trend_score = Decimal("0.20")
        elif trend_direction == "bearish" and trend_score >= _ZERO:
            trend_score = Decimal("-0.20")

        counter_count = sum(
            1
            for rec in context.admissible_evidence
            if rec.category is LedgerClaimCategory.COUNTER_EVIDENCE
        )

        # Deterministic simplex allocation summing exactly to 1.00
        if trend_score > Decimal("0.10"):
            p_up, p_down, p_side = Decimal("0.55"), Decimal("0.20"), Decimal("0.25")
        elif trend_score < Decimal("-0.10"):
            p_up, p_down, p_side = Decimal("0.20"), Decimal("0.55"), Decimal("0.25")
        else:
            p_up, p_down, p_side = Decimal("0.30"), Decimal("0.30"), Decimal("0.40")

        if (
            not allow_risk_on
            or drawdown_halted
            or counter_count >= len(context.admissible_evidence)
            or p_up < Decimal("0.45")
        ):
            decision_kind = DecisionKind.WAIT
            strategy_id = None
            target_weight = _ZERO
            summary = "Quantitative risk constraints or mixed regime favor waiting for clarity."
        else:
            decision_kind = DecisionKind.SELECT_STRATEGY
            strategy_id = (
                "sma_cross"
                if "sma_cross" in context.allowed_strategy_ids
                else context.allowed_strategy_ids[0]
            )
            target_weight = min(Decimal("0.35"), context.max_target_weight)
            summary = "Admissible factual context aligns with constructive trend continuation."

        triad = ScenarioTriad(
            bull=Scenario(
                name="bull",
                trigger_condition="Close holds above quantitative breakout threshold with volume",
                invalidation="Close falls back below short moving support",
                implied_bias="bullish",
            ),
            bear=Scenario(
                name="bear",
                trigger_condition="Support breaks accompanied by risk-off counter-evidence",
                invalidation="Reclaims upper range boundary",
                implied_bias="bearish",
            ),
            sideways=Scenario(
                name="sideways",
                trigger_condition="Price oscillates within range without directional follow-through",
                invalidation="Sustained breakout outside range thresholds",
                implied_bias="neutral",
            ),
        )

        claimed = {
            k: v
            for k, v in snap.items()
            if isinstance(v, (Decimal, int, str, bool))
        }
        cited = tuple(rec.evidence_id for rec in context.admissible_evidence)
        return ContextualThesisResponse(
            summary=summary,
            probabilities={"up": p_up, "down": p_down, "sideways": p_side},
            triad=triad,
            cited_evidence_ids=cited,
            invalidation="Quantitative drawdown breach or verified counter-evidence shift",
            decision_kind=decision_kind,
            selected_strategy_id=strategy_id,
            target_weight=target_weight,
            entry_trigger="Confirm hourly close above threshold trigger",
            rationale=summary,
            model_version=self._model_version,
            prompt_version="deterministic-rule-v1",
            claimed_metrics=claimed,
        )


class MockContextAnalyst:
    """Test double returning deterministic canned responses or raising controlled faults."""

    def __init__(
        self,
        responder: Callable[[FilteredAnalysisContext], str | Mapping[str, object] | ContextualThesisResponse]
        | str
        | Mapping[str, object]
        | ContextualThesisResponse,
    ) -> None:
        self._responder = responder

    def synthesize(
        self, context: FilteredAnalysisContext
    ) -> str | Mapping[str, object] | ContextualThesisResponse:
        if callable(self._responder):
            return self._responder(context)
        return self._responder


def _build_abstained_forecast(
    *,
    request: AnalysisRequest,
    admissible_records: tuple[EvidenceRecord, ...],
    reason: str,
    model_version: str = "safety-gate-v1",
    prompt_version: str = "abstention-fallback-v1",
) -> Forecast:
    triad = ScenarioTriad(
        bull=Scenario(
            name="bull",
            trigger_condition="Deferred pending clean evidence and valid thesis resolution",
            invalidation="Quantitative regime invalidation or timeout continues",
            implied_bias="neutral",
        ),
        bear=Scenario(
            name="bear",
            trigger_condition="Downside breakdown confirmed while operating in safe WAIT mode",
            invalidation="Stabilization with verified factual evidence",
            implied_bias="bearish",
        ),
        sideways=Scenario(
            name="sideways",
            trigger_condition="Default uncertainty regime while abstaining from risk allocation",
            invalidation="Clear validated thesis passes quantitative and policy gates",
            implied_bias="neutral",
        ),
    )

    if admissible_records:
        ev_refs = tuple(rec.to_forecast_evidence() for rec in admissible_records)
    else:
        snap_digest = canonical_sha256(dict(request.quantitative_snapshot))[:16]
        ev_refs = (
            Evidence(
                evidence_id=f"quant-snapshot-{request.forecast_id}",
                kind=EvidenceKind.VERIFIED_MARKET_DATA,
                source="deterministic_quantitative_snapshot",
                summary="Fallback point-in-time quantitative snapshot anchor during abstention",
                available_at=request.as_of,
                observed_at=request.as_of,
                snapshot_id=f"quant-{snap_digest}",
            ),
        )

    decision = Decision(
        decision_id=f"dec-{request.forecast_id}-wait",
        forecast_id=request.forecast_id,
        as_of=request.as_of,
        kind=DecisionKind.WAIT,
        selected_strategy_id=None,
        target_weight=_ZERO,
        rationale=f"Safe abstention: {reason}",
        risk_policy_version=request.risk_policy_version,
    )
    action_plan = ActionPlan(
        plan_id=f"plan-{request.forecast_id}-wait",
        forecast_id=request.forecast_id,
        decision=decision,
        market=request.market,
        timeframe=request.timeframe,
        entry_trigger="Abstained - no position entry permitted",
        invalidation_condition="Re-evaluate at next cycle with valid admissible thesis",
        max_target_weight=_ZERO,
        recommended_strategy_id=None,
        simulation_only=True,
    )
    return Forecast(
        forecast_id=request.forecast_id,
        as_of=request.as_of,
        market=request.market,
        horizon=request.horizon,
        target="return_class",
        thresholds=request.thresholds,
        probabilities={
            "up": Decimal("0.33"),
            "down": Decimal("0.33"),
            "sideways": Decimal("0.34"),
        },
        evidence_refs=ev_refs,
        scenarios=triad.as_scenarios(),
        invalidation="Safe WAIT fallback active until deterministic & AI validation succeed",
        decision=decision,
        model_version=model_version,
        risk_policy_version=request.risk_policy_version,
        prompt_version=prompt_version,
        revision=1,
        action_plan=action_plan,
    )


def _try_numeric_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (Decimal, int)):
        d = Decimal(str(value))
        return d if d.is_finite() else None
    if isinstance(value, str) and value.strip():
        try:
            d = Decimal(value.strip())
        except InvalidOperation:
            return None
        return d if d.is_finite() else None
    return None


def _compare_metric_conflict(
    key: str,
    claimed_val: object,
    reference_val: object,
    *,
    tolerance: Decimal,
    source_label: str,
) -> str | None:
    d_ref = _try_numeric_decimal(reference_val)
    d_claim = _try_numeric_decimal(claimed_val)
    if d_ref is not None or d_claim is not None:
        if d_ref is not None and d_claim is not None:
            if abs(d_claim - d_ref) > tolerance:
                return (
                    f"claimed metric '{key}'={d_claim} contradicts {source_label} "
                    f"value {d_ref} (tolerance={tolerance})"
                )
            return None
        return f"claimed metric '{key}' type contradicts {source_label}"
    if claimed_val != reference_val:
        return f"claimed metric '{key}'={claimed_val!r} contradicts {source_label} {reference_val!r}"
    return None


def _detect_quantitative_conflicts(
    response: ContextualThesisResponse,
    request: AnalysisRequest,
    cited_records: tuple[EvidenceRecord, ...],
) -> str | None:
    snap = request.quantitative_snapshot
    for key, claimed_val in response.claimed_metrics.items():
        if key in snap:
            conflict = _compare_metric_conflict(
                key,
                claimed_val,
                snap[key],
                tolerance=request.quant_tolerance,
                source_label="quantitative_snapshot",
            )
            if conflict is not None:
                return conflict
        for rec in cited_records:
            if key in rec.quantitative_data:
                conflict = _compare_metric_conflict(
                    key,
                    claimed_val,
                    rec.quantitative_data[key],
                    tolerance=request.quant_tolerance,
                    source_label=f"evidence '{rec.evidence_id}'",
                )
                if conflict is not None:
                    return conflict

    if response.decision_kind is DecisionKind.SELECT_STRATEGY:
        if snap.get("allow_risk_on") is False:
            return "SELECT_STRATEGY contradicts quantitative_snapshot.allow_risk_on=False"
        if snap.get("drawdown_halted") is True:
            return "SELECT_STRATEGY contradicts quantitative_snapshot.drawdown_halted=True"
        trend_dir = str(snap.get("trend_direction", "")).lower()
        p_up = response.probabilities.get("up", _ZERO)
        p_down = response.probabilities.get("down", _ZERO)
        if trend_dir == "bearish" and p_up > p_down:
            return "bullish SELECT_STRATEGY thesis contradicts bearish quantitative_snapshot"
    return None


def evaluate_context_safely(
    request: AnalysisRequest,
    analyst: AIContextAnalyst,
    *,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> AnalystOutcome:
    """Filter inputs, invoke analyst under timeout/schema/evidence/quant gates, or abstain safely."""
    admissible = request.evidence_ledger.admissible_for(
        request.as_of, mode=request.availability_mode
    )
    excluded = request.evidence_ledger.excluded_for(
        request.as_of, mode=request.availability_mode
    )
    admissible_ids = tuple(rec.evidence_id for rec in admissible)
    warnings: list[str] = []
    if excluded:
        warnings.append(
            f"excluded {len(excluded)} inadmissible/rumor/future evidence item(s) before synthesis"
        )
    if any(rec.category is LedgerClaimCategory.COUNTER_EVIDENCE for rec in admissible):
        warnings.append("counter-evidence present in admissible context")

    if not admissible:
        reason = "zero strictly admissible evidence items available at evaluation timestamp"
        return AnalystOutcome(
            status=AnalystOutcomeStatus.ABSTAINED_NO_EVIDENCE,
            forecast=_build_abstained_forecast(
                request=request,
                admissible_records=(),
                reason=reason,
            ),
            admissible_evidence_ids=(),
            excluded_evidence=excluded,
            warnings=tuple(warnings),
            rejection_reason=reason,
        )

    filtered_context = FilteredAnalysisContext(
        forecast_id=request.forecast_id,
        as_of=request.as_of,
        market=request.market,
        timeframe=request.timeframe,
        horizon=request.horizon,
        thresholds=request.thresholds,
        quantitative_snapshot=request.quantitative_snapshot,
        admissible_evidence=admissible,
        allowed_strategy_ids=request.allowed_strategy_ids or (),
        max_target_weight=request.max_target_weight,
        risk_policy_version=request.risk_policy_version,
        timeout_seconds=request.timeout_seconds,
    )

    def _abstain(
        status: AnalystOutcomeStatus,
        reason: str,
        *,
        raw_digest: str | None = None,
    ) -> AnalystOutcome:
        return AnalystOutcome(
            status=status,
            forecast=_build_abstained_forecast(
                request=request,
                admissible_records=admissible,
                reason=reason,
            ),
            admissible_evidence_ids=admissible_ids,
            excluded_evidence=excluded,
            warnings=tuple(warnings),
            rejection_reason=reason,
            raw_response_digest=raw_digest,
        )

    started = monotonic_fn()
    try:
        raw_result = analyst.synthesize(filtered_context)
    except TimeoutError as exc:
        return _abstain(AnalystOutcomeStatus.ABSTAINED_ON_TIMEOUT, f"analyst timeout: {exc}")
    except DataSourceError as exc:
        return _abstain(AnalystOutcomeStatus.ABSTAINED_ON_ADAPTER_ERROR, f"adapter error: {exc}")
    except ValidationError as exc:
        return _abstain(AnalystOutcomeStatus.ABSTAINED_ON_SCHEMA_ERROR, f"schema error: {exc}")
    except Exception as exc:
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_ADAPTER_ERROR,
            f"unexpected analyst failure ({type(exc).__name__}): {exc}",
        )

    elapsed = monotonic_fn() - started
    if elapsed > float(request.timeout_seconds):
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_TIMEOUT,
            f"analyst exceeded timeout budget ({elapsed:.3f}s > {request.timeout_seconds}s)",
        )

    raw_digest: str | None = None
    if isinstance(raw_result, str):
        raw_digest = canonical_sha256({"raw": raw_result})
    elif isinstance(raw_result, Mapping):
        try:
            raw_digest = canonical_sha256(dict(raw_result))
        except ValidationError:
            raw_digest = canonical_sha256({"raw_repr": repr(dict(raw_result))})

    try:
        response = parse_thesis_payload(raw_result)
    except ValidationError as exc:
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_SCHEMA_ERROR,
            f"invalid thesis response: {exc}",
            raw_digest=raw_digest,
        )

    try:
        cited_records = request.evidence_ledger.require_strict_admissible(
            response.cited_evidence_ids,
            request.as_of,
            mode=request.availability_mode,
        )
    except (ValidationError, SimulationError) as exc:
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_EVIDENCE_ERROR,
            f"cited evidence gate rejected output: {exc}",
            raw_digest=raw_digest,
        )

    if response.selected_strategy_id is not None:
        if response.selected_strategy_id not in (request.allowed_strategy_ids or ()):
            return _abstain(
                AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR,
                f"selected strategy '{response.selected_strategy_id}' is outside allowed set",
                raw_digest=raw_digest,
            )
    if response.target_weight > request.max_target_weight:
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR,
            f"target_weight {response.target_weight} exceeds max_target_weight {request.max_target_weight}",
            raw_digest=raw_digest,
        )

    quant_conflict = _detect_quantitative_conflicts(response, request, cited_records)
    if quant_conflict is not None:
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_QUANT_CONFLICT,
            quant_conflict,
            raw_digest=raw_digest,
        )

    try:
        forecast = ScenarioPlanner.build_forecast(
            forecast_id=request.forecast_id,
            as_of=request.as_of,
            market=request.market,
            timeframe=request.timeframe,
            horizon=request.horizon,
            triad=response.triad,
            probabilities=response.probabilities,
            thresholds=request.thresholds,
            evidence_ledger=request.evidence_ledger,
            cited_evidence_ids=response.cited_evidence_ids,
            invalidation=response.invalidation,
            decision_kind=response.decision_kind,
            rationale=response.rationale,
            model_version=response.model_version,
            risk_policy_version=request.risk_policy_version,
            prompt_version=response.prompt_version,
            selected_strategy_id=response.selected_strategy_id,
            target_weight=response.target_weight,
            entry_trigger=response.entry_trigger,
            availability_mode=request.availability_mode,
        )
    except (ValidationError, SimulationError, StrategyError) as exc:
        return _abstain(
            AnalystOutcomeStatus.ABSTAINED_ON_SCHEMA_ERROR,
            f"forecast contract validation failed: {exc}",
            raw_digest=raw_digest,
        )

    return AnalystOutcome(
        status=AnalystOutcomeStatus.ACCEPTED,
        forecast=forecast,
        admissible_evidence_ids=admissible_ids,
        excluded_evidence=excluded,
        warnings=tuple(warnings),
        rejection_reason=None,
        raw_response_digest=raw_digest or canonical_sha256(forecast.as_dict()),
    )
