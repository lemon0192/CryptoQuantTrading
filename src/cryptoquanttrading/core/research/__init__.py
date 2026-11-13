"""Pure research lab, fair comparison, bounded grid search, validation, and AI context ports (Phase 6)."""

from __future__ import annotations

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
    "ExperimentRecord",
    "ExperimentSpec",
    "InMemoryExperimentLedger",
    "build_registered_strategy",
    "canonical_sha256",
    "compute_candles_digest",
    "compute_result_digest",
    "run_reproducible_experiment",
]
