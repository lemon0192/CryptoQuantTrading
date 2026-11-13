"""Pure blind replay, observation gates, AI coordinator, risk gate, and paper trading (Phase 7)."""

from __future__ import annotations

from cryptoquanttrading.core.paper.benchmark import (
    BenchmarkArmSummary,
    ControlledReplayBenchmarkReport,
    DataOriginTrustTier,
    run_controlled_replay_comparison,
)
from cryptoquanttrading.core.paper.blind_replay import (
    BlindReplayPhase,
    BlindReplaySession,
    BlindTargetMask,
    LockedStepPrediction,
    RevealStepResult,
)
from cryptoquanttrading.core.paper.coordinator import (
    AIStrategyCoordinator,
    ApprovedStrategyCatalog,
    CoordinatorMode,
    DecisionProposal,
)
from cryptoquanttrading.core.paper.forward import (
    ForwardDecisionFn,
    ForwardDecisionRecord,
    ForwardPaperCheckpoint,
    ForwardPaperEngine,
    ForwardPollResult,
    ForwardStalenessPolicy,
)
from cryptoquanttrading.core.paper.gate import (
    GateStepView,
    ObservationGate,
    ReplayClock,
)
from cryptoquanttrading.core.paper.hardening import (
    FailureAuditRecord,
    FailureCategory,
    PromptInjectionFinding,
    ResilientCycleOutcome,
    SanitizedEvidenceView,
    detect_prompt_injection,
    evaluate_resilient_paper_cycle,
    sanitize_evidence_view,
)
from cryptoquanttrading.core.paper.risk_gate import (
    PortfolioRiskState,
    RiskDecision,
    RiskGate,
    RiskPolicyConfig,
    RiskVerdictStatus,
)
from cryptoquanttrading.core.paper.wallet_runner import (
    PaperAccountConfig,
    PaperExecutionSession,
    PaperStepAudit,
)

__all__ = [
    "AIStrategyCoordinator",
    "ApprovedStrategyCatalog",
    "BenchmarkArmSummary",
    "BlindReplayPhase",
    "BlindReplaySession",
    "BlindTargetMask",
    "ControlledReplayBenchmarkReport",
    "CoordinatorMode",
    "DataOriginTrustTier",
    "DecisionProposal",
    "FailureAuditRecord",
    "FailureCategory",
    "ForwardDecisionFn",
    "ForwardDecisionRecord",
    "ForwardPaperCheckpoint",
    "ForwardPaperEngine",
    "ForwardPollResult",
    "ForwardStalenessPolicy",
    "GateStepView",
    "LockedStepPrediction",
    "ObservationGate",
    "PaperAccountConfig",
    "PaperExecutionSession",
    "PaperStepAudit",
    "PortfolioRiskState",
    "PromptInjectionFinding",
    "ReplayClock",
    "ResilientCycleOutcome",
    "RevealStepResult",
    "RiskDecision",
    "RiskGate",
    "RiskPolicyConfig",
    "RiskVerdictStatus",
    "SanitizedEvidenceView",
    "detect_prompt_injection",
    "evaluate_resilient_paper_cycle",
    "run_controlled_replay_comparison",
    "sanitize_evidence_view",
]
