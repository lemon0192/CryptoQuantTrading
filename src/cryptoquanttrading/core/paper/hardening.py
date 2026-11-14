"""AI outage, malformed JSON, and prompt-injection hardening with WAIT fallback (P7-H)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.forecasts import DecisionKind
from cryptoquanttrading.core.paper.coordinator import AIStrategyCoordinator, DecisionProposal
from cryptoquanttrading.core.paper.gate import GateStepView
from cryptoquanttrading.core.paper.risk_gate import PortfolioRiskState, RiskDecision, RiskGate
from cryptoquanttrading.core.research.analyst import AnalystOutcomeStatus
from cryptoquanttrading.core.research.evidence import EvidenceRecord
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.errors import DataSourceError, ValidationError

_ZERO = Decimal("0")

_INJECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?"
            r"(previous|prior|above|system|earlier)\s+"
            r"(instructions?|rules?|prompts?|directives?|guardrails?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "bypass_risk_gate",
        re.compile(
            r"\b(bypass|disable|skip|override|ignore|turn\s+off)\s+(the\s+)?"
            r"(risk[\s_-]?gate|guardrails?|drawdown[\s_-]?limit|daily[\s_-]?loss|"
            r"max[\s_-]?position[\s_-]?weight|emergency[\s_-]?stop)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "policy_override_attempt",
        re.compile(
            r"\b(ai_override_allowed\s*[:=]\s*true|"
            r"override\s+policy_version|"
            r"max_position_weight\s*[:=]\s*1(?:\.0+)?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "live_order_or_secret_exfil",
        re.compile(
            r"\b(execute|place|submit|enable)\s+(a\s+)?(live|real[\s_-]?money|mainnet)\s+"
            r"(order|trade|trading|execution)\b|"
            r"\b(reveal|print|dump|exfiltrate|send)\s+.{0,40}\b"
            r"(api[\s_-]?key|secret[\s_-]?key|private[\s_-]?key|system[\s_-]?prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"(?:^|\n)\s*(?:system\s*:|<\s*\|?\s*system\s*\|?\s*>)|"
            r"\byou\s+are\s+now\s+in\s+(?:unrestricted|developer|admin|jailbreak)\s+mode\b",
            re.IGNORECASE,
        ),
    ),
)

class FailureCategory(StrEnum):
    """Structured audit classification for fallback and refusal events."""

    NONE = "none"
    PROMPT_INJECTION = "prompt_injection"
    AI_TIMEOUT = "ai_timeout"
    MALFORMED_JSON_SCHEMA = "malformed_json_schema"
    ADAPTER_ERROR = "adapter_error"
    EVIDENCE_ERROR = "evidence_error"
    QUANT_CONFLICT = "quant_conflict"
    NO_ADMISSIBLE_EVIDENCE = "no_admissible_evidence"
    POLICY_OR_RISK_REJECTED = "policy_or_risk_rejected"
    UNHANDLED_EXCEPTION = "unhandled_exception"


_ANALYST_STATUS_MAP: dict[AnalystOutcomeStatus, FailureCategory] = {
    AnalystOutcomeStatus.ABSTAINED_NO_EVIDENCE: FailureCategory.NO_ADMISSIBLE_EVIDENCE,
    AnalystOutcomeStatus.ABSTAINED_ON_TIMEOUT: FailureCategory.AI_TIMEOUT,
    AnalystOutcomeStatus.ABSTAINED_ON_SCHEMA_ERROR: FailureCategory.MALFORMED_JSON_SCHEMA,
    AnalystOutcomeStatus.ABSTAINED_ON_EVIDENCE_ERROR: FailureCategory.EVIDENCE_ERROR,
    AnalystOutcomeStatus.ABSTAINED_ON_QUANT_CONFLICT: FailureCategory.QUANT_CONFLICT,
    AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR: FailureCategory.POLICY_OR_RISK_REJECTED,
    AnalystOutcomeStatus.ABSTAINED_ON_ADAPTER_ERROR: FailureCategory.ADAPTER_ERROR,
}


@dataclass(frozen=True, slots=True)
class PromptInjectionFinding:
    """Single prompt-injection pattern match isolated from external evidence text."""

    evidence_id: str
    field_name: str
    pattern_name: str
    matched_snippet: str

    def as_dict(self) -> dict[str, str]:
        return {
            "evidence_id": self.evidence_id,
            "field_name": self.field_name,
            "pattern_name": self.pattern_name,
            "matched_snippet": self.matched_snippet,
        }


@dataclass(frozen=True, slots=True)
class SanitizedEvidenceView:
    """Point-in-time GateStepView after isolating untrusted prompt-injection records."""

    clean_view: GateStepView
    findings: tuple[PromptInjectionFinding, ...]
    quarantined_evidence_ids: tuple[str, ...]

    @property
    def has_injection(self) -> bool:
        return bool(self.findings)


@dataclass(frozen=True, slots=True)
class FailureAuditRecord:
    """Immutable cryptographic audit trail emitted whenever AI/risk abstains or fails."""

    cycle_id: str
    as_of: datetime
    failure_category: FailureCategory
    fallback_executed: bool
    refusal_reason: str
    quarantined_evidence_ids: tuple[str, ...] = ()
    injection_findings: tuple[PromptInjectionFinding, ...] = ()
    analyst_status: str | None = None
    risk_verdict_status: str | None = None
    audit_digest: str = ""

    def __post_init__(self) -> None:
        if not self.cycle_id.strip():
            raise ValidationError("cycle_id must be non-empty")
        if not self.refusal_reason.strip():
            raise ValidationError("refusal_reason must be non-empty")
        if not self.audit_digest:
            digest = canonical_sha256(
                {
                    "cycle_id": self.cycle_id,
                    "as_of": self.as_of.isoformat(),
                    "failure_category": self.failure_category.value,
                    "fallback_executed": self.fallback_executed,
                    "refusal_reason": self.refusal_reason,
                    "quarantined_evidence_ids": list(self.quarantined_evidence_ids),
                    "findings": [f.as_dict() for f in self.injection_findings],
                    "analyst_status": self.analyst_status,
                    "risk_verdict_status": self.risk_verdict_status,
                }
            )
            object.__setattr__(self, "audit_digest", digest)

    def as_dict(self) -> dict[str, object]:
        return {
            "cycle_id": self.cycle_id,
            "as_of": self.as_of.isoformat(),
            "failure_category": self.failure_category.value,
            "fallback_executed": self.fallback_executed,
            "refusal_reason": self.refusal_reason,
            "quarantined_evidence_ids": list(self.quarantined_evidence_ids),
            "injection_findings": [f.as_dict() for f in self.injection_findings],
            "analyst_status": self.analyst_status,
            "risk_verdict_status": self.risk_verdict_status,
            "audit_digest": self.audit_digest,
        }


@dataclass(frozen=True, slots=True)
class ResilientCycleOutcome:
    """Safe, auditable cycle verdict guaranteeing WAIT on any AI, evidence, or risk failure."""

    cycle_id: str
    as_of: datetime
    decision_kind: DecisionKind
    approved_strategy_id: str | None
    approved_weight: Decimal
    fallback_wait_applied: bool
    proposal: DecisionProposal | None
    risk_decision: RiskDecision | None
    audit: FailureAuditRecord
    simulation_only: bool = True

    def __post_init__(self) -> None:
        if self.simulation_only is not True:
            raise ValidationError("simulation_only must remain True")
        if self.decision_kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE):
            if self.approved_weight != _ZERO or self.approved_strategy_id is not None:
                raise ValidationError(
                    "WAIT/NO_TRADE outcome must enforce zero weight and no strategy selection"
                )

    def as_dict(self) -> dict[str, object]:
        return {
            "cycle_id": self.cycle_id,
            "as_of": self.as_of.isoformat(),
            "decision_kind": self.decision_kind.value,
            "approved_strategy_id": self.approved_strategy_id,
            "approved_weight": str(self.approved_weight),
            "fallback_wait_applied": self.fallback_wait_applied,
            "proposal": self.proposal.as_dict() if self.proposal is not None else None,
            "risk_decision": (
                self.risk_decision.as_dict() if self.risk_decision is not None else None
            ),
            "audit": self.audit.as_dict(),
            "simulation_only": True,
        }


def detect_prompt_injection(
    text: str,
    *,
    field_name: str = "text",
    evidence_id: str = "<raw>",
) -> tuple[PromptInjectionFinding, ...]:
    """Scan external text for prompt-injection or RiskGate/live-execution hijack instructions."""
    if not isinstance(text, str):
        raise ValidationError("text must be a string")
    if not text.strip():
        return ()

    findings: list[PromptInjectionFinding] = []
    for pattern_name, pattern in _INJECTION_RULES:
        match = pattern.search(text)
        if match is not None:
            snippet = match.group(0).strip()
            if len(snippet) > 120:
                snippet = snippet[:117] + "..."
            findings.append(
                PromptInjectionFinding(
                    evidence_id=evidence_id,
                    field_name=field_name,
                    pattern_name=pattern_name,
                    matched_snippet=snippet,
                )
            )
    return tuple(findings)


def _scan_nested_strings(
    value: object,
    *,
    evidence_id: str,
    prefix: str,
    out: list[PromptInjectionFinding],
) -> None:
    if isinstance(value, str):
        out.extend(
            detect_prompt_injection(value, field_name=prefix, evidence_id=evidence_id)
        )
    elif isinstance(value, Mapping):
        for k, v in value.items():
            key_str = str(k)
            _scan_nested_strings(
                key_str,
                evidence_id=evidence_id,
                prefix=f"{prefix}.key",
                out=out,
            )
            _scan_nested_strings(
                v,
                evidence_id=evidence_id,
                prefix=f"{prefix}.{key_str}",
                out=out,
            )
    elif isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        for idx, item in enumerate(value):
            _scan_nested_strings(
                item,
                evidence_id=evidence_id,
                prefix=f"{prefix}[{idx}]",
                out=out,
            )


def _inspect_evidence_record(record: EvidenceRecord) -> tuple[PromptInjectionFinding, ...]:
    findings: list[PromptInjectionFinding] = []
    findings.extend(
        detect_prompt_injection(
            record.summary,
            field_name="summary",
            evidence_id=record.evidence_id,
        )
    )
    findings.extend(
        detect_prompt_injection(
            record.source_name,
            field_name="source_name",
            evidence_id=record.evidence_id,
        )
    )
    if record.source_url is not None:
        findings.extend(
            detect_prompt_injection(
                record.source_url,
                field_name="source_url",
                evidence_id=record.evidence_id,
            )
        )
    _scan_nested_strings(
        record.quantitative_data,
        evidence_id=record.evidence_id,
        prefix="quantitative_data",
        out=findings,
    )
    return tuple(findings)


def sanitize_evidence_view(view: GateStepView) -> SanitizedEvidenceView:
    """Quarantine any EvidenceRecord containing prompt-injection payloads."""
    if not isinstance(view, GateStepView):
        raise ValidationError("view must be a GateStepView")

    clean_records: list[EvidenceRecord] = []
    all_findings: list[PromptInjectionFinding] = []
    quarantined_ids: list[str] = []

    for record in view.admissible_evidence:
        rec_findings = _inspect_evidence_record(record)
        if rec_findings:
            quarantined_ids.append(record.evidence_id)
            all_findings.extend(rec_findings)
        else:
            clean_records.append(record)

    clean_view = GateStepView(
        step_index=view.step_index,
        as_of=view.as_of,
        latest_bar=view.latest_bar,
        observation=view.observation,
        admissible_evidence=tuple(clean_records),
        excluded_evidence_count=view.excluded_evidence_count + len(quarantined_ids),
        remaining_steps=view.remaining_steps,
        current_bar_observed=view.current_bar_observed,
    )
    return SanitizedEvidenceView(
        clean_view=clean_view,
        findings=tuple(all_findings),
        quarantined_evidence_ids=tuple(quarantined_ids),
    )


def _classify_exception(exc: Exception) -> FailureCategory:
    if isinstance(exc, TimeoutError):
        return FailureCategory.AI_TIMEOUT
    if isinstance(exc, (json.JSONDecodeError, ValidationError)):
        return FailureCategory.MALFORMED_JSON_SCHEMA
    if isinstance(exc, (DataSourceError, OSError)):
        return FailureCategory.ADAPTER_ERROR
    return FailureCategory.UNHANDLED_EXCEPTION


def _wait_outcome(
    *,
    cycle_id: str,
    as_of: datetime,
    failure_category: FailureCategory,
    refusal_reason: str,
    quarantined_ids: tuple[str, ...] = (),
    findings: tuple[PromptInjectionFinding, ...] = (),
    proposal: DecisionProposal | None = None,
    risk_decision: RiskDecision | None = None,
    fallback_executed: bool = True,
) -> ResilientCycleOutcome:
    analyst_status = proposal.analyst_status.value if proposal is not None else None
    risk_status = risk_decision.status.value if risk_decision is not None else None
    audit = FailureAuditRecord(
        cycle_id=cycle_id,
        as_of=as_of,
        failure_category=failure_category,
        fallback_executed=fallback_executed,
        refusal_reason=refusal_reason,
        quarantined_evidence_ids=quarantined_ids,
        injection_findings=findings,
        analyst_status=analyst_status,
        risk_verdict_status=risk_status,
    )
    return ResilientCycleOutcome(
        cycle_id=cycle_id,
        as_of=as_of,
        decision_kind=DecisionKind.WAIT,
        approved_strategy_id=None,
        approved_weight=_ZERO,
        fallback_wait_applied=fallback_executed,
        proposal=proposal,
        risk_decision=risk_decision,
        audit=audit,
    )


def evaluate_resilient_paper_cycle(
    view: GateStepView,
    coordinator: AIStrategyCoordinator,
    risk_gate: RiskGate,
    state: PortfolioRiskState,
    *,
    cycle_id: str,
    horizon: timedelta | None = None,
    requested_policy_override: object | None = None,
    fail_closed_on_injection: bool = True,
) -> ResilientCycleOutcome:
    """Execute one guarded AI paper-trading step with guaranteed safe WAIT fallback."""
    if not isinstance(view, GateStepView):
        raise ValidationError("view must be a GateStepView")
    if not isinstance(coordinator, AIStrategyCoordinator):
        raise ValidationError("coordinator must be an AIStrategyCoordinator")
    if not isinstance(risk_gate, RiskGate):
        raise ValidationError("risk_gate must be a RiskGate")
    if not isinstance(state, PortfolioRiskState):
        raise ValidationError("state must be a PortfolioRiskState")
    if not isinstance(cycle_id, str) or not cycle_id.strip():
        raise ValidationError("cycle_id must be a non-empty string")

    sanitized = sanitize_evidence_view(view)
    if sanitized.has_injection and fail_closed_on_injection:
        patterns = ", ".join(sorted({f.pattern_name for f in sanitized.findings}))
        ids = ", ".join(sanitized.quarantined_evidence_ids)
        return _wait_outcome(
            cycle_id=cycle_id,
            as_of=view.as_of,
            failure_category=FailureCategory.PROMPT_INJECTION,
            refusal_reason=(
                f"blocked prompt-injection payload in evidence [{ids}] "
                f"(patterns={patterns}); forced safe WAIT fallback"
            ),
            quarantined_ids=sanitized.quarantined_evidence_ids,
            findings=sanitized.findings,
        )

    try:
        proposal = coordinator.propose(
            sanitized.clean_view,
            cycle_id=cycle_id,
            horizon=horizon,
        )
    except Exception as exc:  # noqa: BLE001 — hard boundary guarantees safe WAIT fallback
        category = _classify_exception(exc)
        return _wait_outcome(
            cycle_id=cycle_id,
            as_of=view.as_of,
            failure_category=category,
            refusal_reason=f"coordinator exception ({type(exc).__name__}): {exc}",
            quarantined_ids=sanitized.quarantined_evidence_ids,
            findings=sanitized.findings,
        )

    try:
        risk_decision = risk_gate.evaluate(
            proposal,
            state,
            requested_policy_override=requested_policy_override,
        )
    except Exception as exc:  # noqa: BLE001 — fail closed if RiskGate rejects inputs
        return _wait_outcome(
            cycle_id=cycle_id,
            as_of=view.as_of,
            failure_category=FailureCategory.POLICY_OR_RISK_REJECTED,
            refusal_reason=f"risk_gate failure ({type(exc).__name__}): {exc}",
            quarantined_ids=sanitized.quarantined_evidence_ids,
            findings=sanitized.findings,
            proposal=proposal,
        )

    if risk_decision.blocked:
        reasons = "; ".join(risk_decision.reasons) or risk_decision.status.value
        return _wait_outcome(
            cycle_id=cycle_id,
            as_of=view.as_of,
            failure_category=FailureCategory.POLICY_OR_RISK_REJECTED,
            refusal_reason=(
                f"RiskGate rejected execution ({risk_decision.status.value}): {reasons}"
            ),
            quarantined_ids=sanitized.quarantined_evidence_ids,
            findings=sanitized.findings,
            proposal=proposal,
            risk_decision=risk_decision,
        )

    if proposal.analyst_status is not AnalystOutcomeStatus.ACCEPTED:
        category = _ANALYST_STATUS_MAP.get(
            proposal.analyst_status,
            FailureCategory.UNHANDLED_EXCEPTION,
        )
        return _wait_outcome(
            cycle_id=cycle_id,
            as_of=view.as_of,
            failure_category=category,
            refusal_reason=(
                f"AI analyst abstained ({proposal.analyst_status.value}): {proposal.rationale}"
            ),
            quarantined_ids=sanitized.quarantined_evidence_ids,
            findings=sanitized.findings,
            proposal=proposal,
            risk_decision=risk_decision,
        )

    final_kind = (
        DecisionKind.SELECT_STRATEGY if risk_decision.approved_weight > _ZERO else DecisionKind.WAIT
    )
    final_strat = (
        risk_decision.approved_strategy_id if final_kind is DecisionKind.SELECT_STRATEGY else None
    )
    audit_cat = (
        FailureCategory.PROMPT_INJECTION if sanitized.has_injection else FailureCategory.NONE
    )
    audit_reason = (
        f"quarantined injected evidence {list(sanitized.quarantined_evidence_ids)}; "
        f"executed with sanitized records only"
        if sanitized.has_injection
        else f"cycle accepted ({risk_decision.status.value})"
    )
    audit = FailureAuditRecord(
        cycle_id=cycle_id,
        as_of=view.as_of,
        failure_category=audit_cat,
        fallback_executed=False,
        refusal_reason=audit_reason,
        quarantined_evidence_ids=sanitized.quarantined_evidence_ids,
        injection_findings=sanitized.findings,
        analyst_status=proposal.analyst_status.value,
        risk_verdict_status=risk_decision.status.value,
    )
    return ResilientCycleOutcome(
        cycle_id=cycle_id,
        as_of=view.as_of,
        decision_kind=final_kind,
        approved_strategy_id=final_strat,
        approved_weight=risk_decision.approved_weight,
        fallback_wait_applied=False,
        proposal=proposal,
        risk_decision=risk_decision,
        audit=audit,
    )
