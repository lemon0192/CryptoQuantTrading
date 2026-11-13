"""Isolated AI hypothesis & strategy candidate sandbox registry with manual approval gates (P6-H)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research.experiments import (
    ExperimentRecord,
    InMemoryExperimentLedger,
    build_registered_strategy,
    canonical_sha256,
    run_reproducible_experiment,
)
from cryptoquanttrading.core.strategies import PureStrategy
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
)
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_CODE_MARKERS = ("eval(", "exec(", "__import__", "import ", "def ", "class ", "lambda ")
_NON_HUMAN_PREFIXES = ("ai", "llm", "bot", "auto", "agent")


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value.strip()


class HypothesisStatus(StrEnum):
    """Strict promotion lifecycle preventing unreviewed AI proposals from leaving sandbox."""

    CANDIDATE = "candidate"
    SANDBOX_EVALUATED = "sandbox_evaluated"
    MANUALLY_APPROVED_FOR_RESEARCH = "manually_approved_for_research"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class StrategyCandidateProposal:
    """AI or researcher hypothesis parameterized exclusively from registered strategy templates."""

    proposal_id: str
    hypothesis_title: str
    rationale: str
    proposed_by: str
    proposed_at: datetime
    base_strategy_id: str
    parameters: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))
    max_weight: Decimal = Decimal("0.5")
    model_version: str = "ai-hypothesis-v1"
    prompt_version: str = "proposal-v1"
    auto_live_execution_allowed: bool = False
    auto_code_mutation_allowed: bool = False
    code_payload: str | None = None
    spec_hash: str = field(init=False)

    def __post_init__(self) -> None:
        _non_empty(self.proposal_id, "proposal_id")
        _non_empty(self.hypothesis_title, "hypothesis_title")
        _non_empty(self.rationale, "rationale")
        _non_empty(self.proposed_by, "proposed_by")
        _utc_aware(self.proposed_at, "proposed_at")
        _non_empty(self.base_strategy_id, "base_strategy_id")
        _non_empty(self.model_version, "model_version")
        _non_empty(self.prompt_version, "prompt_version")

        if self.auto_live_execution_allowed is not False:
            raise SimulationError(
                "auto_live_execution_allowed must remain False; live trading is prohibited"
            )
        if self.auto_code_mutation_allowed is not False:
            raise SimulationError(
                "auto_code_mutation_allowed must remain False; automatic code mutation is prohibited"
            )
        if self.code_payload is not None:
            raise SimulationError(
                "arbitrary code_payload injection is prohibited; propose registered parameters only"
            )

        if not isinstance(self.max_weight, Decimal) or not self.max_weight.is_finite():
            raise ValidationError("max_weight must be a finite Decimal")
        if self.max_weight <= _ZERO or self.max_weight > _ONE:
            raise ValidationError("max_weight must be within (0, 1]")

        if not isinstance(self.parameters, Mapping):
            raise ValidationError("parameters must be a mapping")
        clean_params: dict[str, object] = {}
        for k, v in sorted(self.parameters.items()):
            key = _non_empty(k, "parameter key")
            if isinstance(v, str) and any(marker in v for marker in _CODE_MARKERS):
                raise ValidationError(
                    f"parameter '{key}' contains forbidden executable code syntax"
                )
            clean_params[key] = v

        # Validate template and parameter schema deterministically without mutating registry
        build_registered_strategy(
            self.base_strategy_id,
            parameters=clean_params,
            max_weight=self.max_weight,
            availability_mode=AvailabilityMode.STRICT_OBSERVED,
        )
        object.__setattr__(self, "parameters", MappingProxyType(clean_params))
        digest = canonical_sha256(
            {
                "proposal_id": self.proposal_id,
                "hypothesis_title": self.hypothesis_title,
                "proposed_by": self.proposed_by,
                "proposed_at": self.proposed_at,
                "base_strategy_id": self.base_strategy_id,
                "parameters": clean_params,
                "max_weight": self.max_weight,
                "model_version": self.model_version,
                "prompt_version": self.prompt_version,
            }
        )
        object.__setattr__(self, "spec_hash", digest)

    def as_dict(self) -> dict[str, object]:
        return {
            "proposal_id": self.proposal_id,
            "spec_hash": self.spec_hash,
            "hypothesis_title": self.hypothesis_title,
            "rationale": self.rationale,
            "proposed_by": self.proposed_by,
            "proposed_at": self.proposed_at.isoformat(),
            "base_strategy_id": self.base_strategy_id,
            "parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.parameters.items()
            },
            "max_weight": str(self.max_weight),
            "model_version": self.model_version,
            "prompt_version": self.prompt_version,
            "auto_live_execution_allowed": self.auto_live_execution_allowed,
            "auto_code_mutation_allowed": self.auto_code_mutation_allowed,
        }


@dataclass(frozen=True, slots=True)
class CandidateLifecycleEntry:
    """Immutable snapshot of a candidate strategy hypothesis and its audit gates."""

    proposal: StrategyCandidateProposal
    status: HypothesisStatus
    live_trading_allowed: bool
    created_at: datetime
    updated_at: datetime
    sandbox_experiment: ExperimentRecord | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None

    def __post_init__(self) -> None:
        if self.live_trading_allowed is not False:
            raise SimulationError("live_trading_allowed must always remain False")
        _utc_aware(self.created_at, "created_at")
        _utc_aware(self.updated_at, "updated_at")
        if self.reviewed_at is not None:
            _utc_aware(self.reviewed_at, "reviewed_at")

    def as_dict(self) -> dict[str, object]:
        return {
            "proposal": self.proposal.as_dict(),
            "status": self.status.value,
            "live_trading_allowed": self.live_trading_allowed,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "sandbox_experiment_id": (
                self.sandbox_experiment.experiment_id
                if self.sandbox_experiment is not None
                else None
            ),
            "reviewed_by": self.reviewed_by,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "review_note": self.review_note,
        }


class HypothesisRegistry:
    """Isolated sandbox manager requiring explicit evaluation and human sign-off."""

    def __init__(self) -> None:
        self._entries: dict[str, CandidateLifecycleEntry] = {}

    def submit_candidate(
        self, proposal: StrategyCandidateProposal
    ) -> CandidateLifecycleEntry:
        """Register AI-generated hypothesis strictly as isolated CANDIDATE (never live)."""
        if not isinstance(proposal, StrategyCandidateProposal):
            raise ValidationError("proposal must be a StrategyCandidateProposal")
        if proposal.proposal_id in self._entries:
            raise ValidationError(f"proposal '{proposal.proposal_id}' already submitted")
        entry = CandidateLifecycleEntry(
            proposal=proposal,
            status=HypothesisStatus.CANDIDATE,
            live_trading_allowed=False,
            created_at=proposal.proposed_at,
            updated_at=proposal.proposed_at,
        )
        self._entries[proposal.proposal_id] = entry
        return entry

    def get(self, proposal_id: str) -> CandidateLifecycleEntry:
        entry = self._entries.get(proposal_id)
        if entry is None:
            raise ValidationError(f"unknown proposal_id: {proposal_id}")
        return entry

    def entries(self) -> tuple[CandidateLifecycleEntry, ...]:
        return tuple(self._entries[k] for k in sorted(self._entries))

    def by_status(self, status: HypothesisStatus) -> tuple[CandidateLifecycleEntry, ...]:
        return tuple(e for e in self.entries() if e.status is status)

    def evaluate_in_sandbox(
        self,
        proposal_id: str,
        candles: Sequence[Candle],
        market: Market,
        timeframe: Timeframe,
        *,
        evaluated_at: datetime,
        initial_cash: Decimal = Decimal("10000"),
        execution_rule: ExecutionRule | None = None,
        availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
        snapshot_id: str | None = None,
        snapshot_sha256: str | None = None,
        ledger: InMemoryExperimentLedger | None = None,
    ) -> CandidateLifecycleEntry:
        """Backtest candidate strictly inside an isolated sandbox without elevating approval."""
        _utc_aware(evaluated_at, "evaluated_at")
        entry = self.get(proposal_id)
        if entry.status is HypothesisStatus.REJECTED:
            raise SimulationError(
                f"rejected proposal '{proposal_id}' cannot run sandbox evaluation"
            )
        if entry.status is HypothesisStatus.MANUALLY_APPROVED_FOR_RESEARCH:
            raise SimulationError(
                f"manually approved proposal '{proposal_id}' is immutable after review"
            )

        strategy = build_registered_strategy(
            entry.proposal.base_strategy_id,
            parameters=entry.proposal.parameters,
            max_weight=entry.proposal.max_weight,
            availability_mode=availability_mode,
        )
        record = run_reproducible_experiment(
            candles,
            strategy,
            market,
            timeframe,
            experiment_name=f"sandbox:{proposal_id}",
            initial_cash=initial_cash,
            execution_rule=execution_rule,
            availability_mode=availability_mode,
            observed_at_by_open_time=observed_at_by_open_time,
            snapshot_id=snapshot_id,
            snapshot_sha256=snapshot_sha256,
            model_version=entry.proposal.model_version,
            prompt_version=entry.proposal.prompt_version,
            tags=("candidate_sandbox", proposal_id),
            notes=entry.proposal.rationale,
            recorded_at=evaluated_at,
            ledger=ledger,
        )
        updated = CandidateLifecycleEntry(
            proposal=entry.proposal,
            status=HypothesisStatus.SANDBOX_EVALUATED,
            live_trading_allowed=False,
            created_at=entry.created_at,
            updated_at=evaluated_at,
            sandbox_experiment=record,
        )
        self._entries[proposal_id] = updated
        return updated

    def approve_for_research(
        self,
        proposal_id: str,
        *,
        reviewer_id: str,
        reviewed_at: datetime,
        note: str = "Approved after inspecting sandbox validation report",
        reviewer_is_human: bool = True,
    ) -> CandidateLifecycleEntry:
        """Promote sandbox-evaluated candidate for paper research ONLY after human sign-off."""
        reviewer = _non_empty(reviewer_id, "reviewer_id")
        _utc_aware(reviewed_at, "reviewed_at")
        review_note = _non_empty(note, "note")
        if reviewer_is_human is not True or reviewer.lower().startswith(_NON_HUMAN_PREFIXES):
            raise SimulationError(
                "AI or automated self-approval is prohibited; manual human reviewer required"
            )

        entry = self.get(proposal_id)
        if entry.status is not HypothesisStatus.SANDBOX_EVALUATED or entry.sandbox_experiment is None:
            raise SimulationError(
                f"proposal '{proposal_id}' must complete sandbox evaluation before manual approval "
                f"(status={entry.status.value})"
            )
        if reviewed_at < entry.updated_at:
            raise SimulationError("reviewed_at cannot precede sandbox evaluation timestamp")

        approved = CandidateLifecycleEntry(
            proposal=entry.proposal,
            status=HypothesisStatus.MANUALLY_APPROVED_FOR_RESEARCH,
            live_trading_allowed=False,
            created_at=entry.created_at,
            updated_at=reviewed_at,
            sandbox_experiment=entry.sandbox_experiment,
            reviewed_by=reviewer,
            reviewed_at=reviewed_at,
            review_note=review_note,
        )
        self._entries[proposal_id] = approved
        return approved

    def reject(
        self,
        proposal_id: str,
        *,
        reviewer_id: str,
        reviewed_at: datetime,
        reason: str,
    ) -> CandidateLifecycleEntry:
        """Explicitly reject candidate hypothesis with audit attribution."""
        reviewer = _non_empty(reviewer_id, "reviewer_id")
        _utc_aware(reviewed_at, "reviewed_at")
        rejection = _non_empty(reason, "reason")
        entry = self.get(proposal_id)
        if entry.status is HypothesisStatus.REJECTED:
            raise SimulationError(f"proposal '{proposal_id}' is already rejected")

        rejected = CandidateLifecycleEntry(
            proposal=entry.proposal,
            status=HypothesisStatus.REJECTED,
            live_trading_allowed=False,
            created_at=entry.created_at,
            updated_at=reviewed_at,
            sandbox_experiment=entry.sandbox_experiment,
            reviewed_by=reviewer,
            reviewed_at=reviewed_at,
            review_note=rejection,
        )
        self._entries[proposal_id] = rejected
        return rejected

    def build_strategy_for_research(
        self,
        proposal_id: str,
        *,
        availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> PureStrategy:
        """Instantiate approved candidate for research/paper only; blocks unapproved hypotheses."""
        entry = self.get(proposal_id)
        if entry.status is not HypothesisStatus.MANUALLY_APPROVED_FOR_RESEARCH:
            raise SimulationError(
                f"proposal '{proposal_id}' requires manual human approval before leaving sandbox "
                f"(status={entry.status.value})"
            )
        return build_registered_strategy(
            entry.proposal.base_strategy_id,
            parameters=entry.proposal.parameters,
            max_weight=entry.proposal.max_weight,
            availability_mode=availability_mode,
        )

    def authorize_live_execution(self, proposal_id: str) -> None:
        """Hard barrier blocking any AI hypothesis from live real-money execution."""
        _ = self.get(proposal_id)
        raise SimulationError(
            "live real-money execution of AI hypotheses is disabled (Autonomy Level 1 / simulation-only)"
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "total": len(self._entries),
            "counts_by_status": {
                st.value: len(self.by_status(st)) for st in HypothesisStatus
            },
            "entries": [entry.as_dict() for entry in self.entries()],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)
