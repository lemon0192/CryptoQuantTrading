"""Pure research lab, fair comparison, bounded grid search, validation, and AI context ports (Phase 6)."""

from __future__ import annotations

from cryptoquanttrading.core.research.comparison import (
    ComparisonMismatchWarning,
    StrategyComparisonReport,
    StrategyComparisonRow,
    compare_experiment_records,
    run_fair_strategy_comparison,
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

__all__ = [
    "ComparisonMismatchWarning",
    "ExperimentRecord",
    "ExperimentSpec",
    "InMemoryExperimentLedger",
    "StrategyComparisonReport",
    "StrategyComparisonRow",
    "build_registered_strategy",
    "canonical_sha256",
    "compare_experiment_records",
    "compute_candles_digest",
    "compute_result_digest",
    "run_fair_strategy_comparison",
    "run_reproducible_experiment",
]
