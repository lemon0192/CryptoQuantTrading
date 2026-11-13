"""Pure research lab, fair comparison, bounded grid search, validation, and AI context ports (Phase 6)."""

from __future__ import annotations

from cryptoquanttrading.core.research.analyst import (
    AIContextAnalyst,
    AnalysisRequest,
    AnalystOutcome,
    AnalystOutcomeStatus,
    ContextualThesisResponse,
    FilteredAnalysisContext,
    MockContextAnalyst,
    RuleBasedContextAnalyst,
    evaluate_context_safely,
    parse_thesis_payload,
)
from cryptoquanttrading.core.research.candidates import (
    CandidateLifecycleEntry,
    HypothesisRegistry,
    HypothesisStatus,
    StrategyCandidateProposal,
)
from cryptoquanttrading.core.research.comparison import (
    ComparisonMismatchWarning,
    StrategyComparisonReport,
    StrategyComparisonRow,
    compare_experiment_records,
    run_fair_strategy_comparison,
)
from cryptoquanttrading.core.research.evidence import (
    EvidenceLedger,
    EvidenceRecord,
    ExcludedEvidenceRecord,
    LedgerClaimCategory,
)
from cryptoquanttrading.core.research.experiments import (
    ExperimentRecord,
    ExperimentSpec,
    InMemoryExperimentLedger,
    build_registered_strategy,
    canonical_sha256,
    compute_candles_digest,
    compute_result_digest,
    run_reproducible_experiment,
)
from cryptoquanttrading.core.research.grid_search import (
    CandidateStatus,
    GridCandidateRecord,
    GridSearchBudget,
    GridSearchReport,
    run_bounded_grid_search,
)
from cryptoquanttrading.core.research.scenarios import (
    ForecastRevisionLog,
    RevisionEntry,
    ScenarioPlanner,
    ScenarioTriad,
)
from cryptoquanttrading.core.research.validation import (
    SensitivityCell,
    SensitivityReport,
    WalkForwardFoldResult,
    WalkForwardReport,
    run_sensitivity_analysis,
    run_walk_forward_validation,
)

__all__ = [
    "AIContextAnalyst",
    "AnalysisRequest",
    "AnalystOutcome",
    "AnalystOutcomeStatus",
    "CandidateLifecycleEntry",
    "CandidateStatus",
    "ComparisonMismatchWarning",
    "ContextualThesisResponse",
    "EvidenceLedger",
    "EvidenceRecord",
    "ExcludedEvidenceRecord",
    "ExperimentRecord",
    "ExperimentSpec",
    "FilteredAnalysisContext",
    "ForecastRevisionLog",
    "GridCandidateRecord",
    "GridSearchBudget",
    "GridSearchReport",
    "HypothesisRegistry",
    "HypothesisStatus",
    "InMemoryExperimentLedger",
    "LedgerClaimCategory",
    "MockContextAnalyst",
    "RevisionEntry",
    "RuleBasedContextAnalyst",
    "ScenarioPlanner",
    "ScenarioTriad",
    "SensitivityCell",
    "SensitivityReport",
    "StrategyCandidateProposal",
    "StrategyComparisonReport",
    "StrategyComparisonRow",
    "WalkForwardFoldResult",
    "WalkForwardReport",
    "build_registered_strategy",
    "canonical_sha256",
    "compare_experiment_records",
    "compute_candles_digest",
    "compute_result_digest",
    "evaluate_context_safely",
    "parse_thesis_payload",
    "run_bounded_grid_search",
    "run_fair_strategy_comparison",
    "run_reproducible_experiment",
    "run_sensitivity_analysis",
    "run_walk_forward_validation",
]
