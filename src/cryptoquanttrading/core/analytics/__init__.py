"""Pure analytics, risk-adjusted ratios, trade statistics, reports, and forecast scoring (Phase 5)."""

from __future__ import annotations

from cryptoquanttrading.core.analytics.common import (
    MetricStatus,
    MetricValue,
    decimal_pow,
    decimal_sqrt,
)
from cryptoquanttrading.core.analytics.forecasts import (
    FORECAST_METRIC_DEFINITIONS,
    BaselineComparison,
    CalibrationBin,
    ForecastEvaluationReport,
    ForecastOutcome,
    evaluate_forecasts,
    resolve_forecast_outcome,
)
from cryptoquanttrading.core.analytics.ratios import (
    AnnualizationSpec,
    RiskAdjustedRatios,
    analyze_risk_adjusted_ratios,
    compute_risk_adjusted_ratios,
)
from cryptoquanttrading.core.analytics.reports import (
    METRIC_DEFINITIONS,
    CostScenarioSpec,
    CostStressScenarioResult,
    PerformanceReport,
    build_performance_report,
    default_cost_stress_scenarios,
    run_cost_stress_report,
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
    "BaselineComparison",
    "CalibrationBin",
    "CostAttribution",
    "CostScenarioSpec",
    "CostStressScenarioResult",
    "DrawdownEpisode",
    "DrawdownPoint",
    "DrawdownSummary",
    "FORECAST_METRIC_DEFINITIONS",
    "ForecastEvaluationReport",
    "ForecastOutcome",
    "METRIC_DEFINITIONS",
    "MetricStatus",
    "MetricValue",
    "PerformanceReport",
    "ReturnMetrics",
    "RiskAdjustedRatios",
    "TradeStatistics",
    "analyze_drawdowns",
    "analyze_returns",
    "analyze_risk_adjusted_ratios",
    "analyze_trades",
    "build_performance_report",
    "compute_drawdown_summary",
    "compute_return_metrics",
    "compute_risk_adjusted_ratios",
    "decimal_pow",
    "decimal_sqrt",
    "default_cost_stress_scenarios",
    "evaluate_forecasts",
    "resolve_forecast_outcome",
    "run_cost_stress_report",
]
