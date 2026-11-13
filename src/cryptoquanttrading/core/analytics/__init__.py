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
from cryptoquanttrading.core.analytics.trades import (
    CostAttribution,
    TradeStatistics,
    analyze_trades,
)

__all__ = [
    "AnnualizationSpec",
    "CostAttribution",
    "DrawdownEpisode",
    "DrawdownPoint",
    "DrawdownSummary",
    "MetricStatus",
    "MetricValue",
    "ReturnMetrics",
    "RiskAdjustedRatios",
    "TradeStatistics",
    "analyze_drawdowns",
    "analyze_returns",
    "analyze_risk_adjusted_ratios",
    "analyze_trades",
    "compute_drawdown_summary",
    "compute_return_metrics",
    "compute_risk_adjusted_ratios",
    "decimal_pow",
    "decimal_sqrt",
]
