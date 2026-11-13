"""Pure analytics, risk-adjusted ratios, trade statistics, reports, and forecast scoring (Phase 5)."""

from __future__ import annotations

from cryptoquanttrading.core.analytics.common import (
    MetricStatus,
    MetricValue,
    decimal_pow,
    decimal_sqrt,
)
from cryptoquanttrading.core.analytics.ratios import (
    AnnualizationSpec,
    RiskAdjustedRatios,
    analyze_risk_adjusted_ratios,
    compute_risk_adjusted_ratios,
)
from cryptoquanttrading.core.analytics.returns import (
    DrawdownEpisode,
    DrawdownPoint,
    DrawdownSummary,
    ReturnMetrics,
    analyze_drawdowns,
    analyze_returns,
    compute_drawdown_summary,
    compute_return_metrics,
)

__all__ = [
    "AnnualizationSpec",
    "DrawdownEpisode",
    "DrawdownPoint",
    "DrawdownSummary",
    "MetricStatus",
    "MetricValue",
    "ReturnMetrics",
    "RiskAdjustedRatios",
    "analyze_drawdowns",
    "analyze_returns",
    "analyze_risk_adjusted_ratios",
    "compute_drawdown_summary",
    "compute_return_metrics",
    "compute_risk_adjusted_ratios",
    "decimal_pow",
    "decimal_sqrt",
]
