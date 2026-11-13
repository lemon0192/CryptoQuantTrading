"""Sharpe, Sortino, and Calmar risk-adjusted ratios with explicit annualization & N/A semantics (P5-B)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from cryptoquanttrading.core.analytics.common import (
    MetricValue,
    decimal_pow,
    decimal_sqrt,
    validate_finite_decimal,
)
from cryptoquanttrading.core.analytics.returns import (
    DrawdownSummary,
    EquityObservation,
    ReturnMetrics,
    _validate_equity_series,
    analyze_drawdowns,
    analyze_returns,
    compute_drawdown_summary,
    compute_return_metrics,
)
from cryptoquanttrading.core.backtest.engine import BacktestResult
from cryptoquanttrading.domain.models import Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_DEFAULT_ANNUAL_DAYS = Decimal("365")
_SECONDS_PER_DAY = Decimal("86400")
_DEFAULT_LOW_SAMPLE_RETURNS = 30


@dataclass(frozen=True, slots=True)
class AnnualizationSpec:
    """Explicit annualization frequency and risk-free rate specification."""

    timeframe: Timeframe
    annual_risk_free_rate: Decimal = _ZERO
    annual_days: Decimal = _DEFAULT_ANNUAL_DAYS
    calendar_basis: str = "crypto_24x7_365d"
    min_return_observations: int = 2
    low_sample_warning_threshold: int = _DEFAULT_LOW_SAMPLE_RETURNS

    def __post_init__(self) -> None:
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("timeframe must be a Timeframe")
        rf = validate_finite_decimal(self.annual_risk_free_rate, "annual_risk_free_rate")
        if rf <= -_ONE:
            raise ValidationError("annual_risk_free_rate must be greater than -1")
        ann_days = validate_finite_decimal(self.annual_days, "annual_days")
        if ann_days <= _ZERO:
            raise ValidationError("annual_days must be positive")
        if not isinstance(self.calendar_basis, str) or not self.calendar_basis.strip():
            raise ValidationError("calendar_basis must be a non-empty string")
        if isinstance(self.min_return_observations, bool) or self.min_return_observations < 2:
            raise ValidationError("min_return_observations must be an integer >= 2")
        if (
            isinstance(self.low_sample_warning_threshold, bool)
            or self.low_sample_warning_threshold < self.min_return_observations
        ):
            raise ValidationError(
                "low_sample_warning_threshold must be >= min_return_observations"
            )

    @property
    def periods_per_year(self) -> Decimal:
        ann_seconds = self.annual_days * _SECONDS_PER_DAY
        bar_seconds = Decimal(int(self.timeframe.duration.total_seconds()))
        return ann_seconds / bar_seconds

    @property
    def per_period_risk_free_rate(self) -> Decimal:
        if self.annual_risk_free_rate == _ZERO:
            return _ZERO
        return decimal_pow(_ONE + self.annual_risk_free_rate, _ONE / self.periods_per_year) - _ONE

    def as_dict(self) -> dict[str, object]:
        return {
            "timeframe": self.timeframe.value,
            "calendar_basis": self.calendar_basis,
            "annual_days": str(self.annual_days),
            "periods_per_year": str(self.periods_per_year),
            "annual_risk_free_rate": str(self.annual_risk_free_rate),
            "per_period_risk_free_rate": str(self.per_period_risk_free_rate),
            "risk_free_conversion": "geometric_per_period",
            "volatility_ddof": 1,
            "downside_deviation_basis": "target_mar_all_periods_ddof_0",
            "min_return_observations": self.min_return_observations,
            "low_sample_warning_threshold": self.low_sample_warning_threshold,
        }


@dataclass(frozen=True, slots=True)
class RiskAdjustedRatios:
    """Sharpe, Sortino, and Calmar metrics paired with explicit assumptions and warnings."""

    assumption_spec: AnnualizationSpec
    period_return_count: int
    mean_period_return: MetricValue
    mean_excess_return: MetricValue
    period_volatility: MetricValue
    annualized_volatility: MetricValue
    downside_deviation: MetricValue
    annualized_downside_deviation: MetricValue
    sharpe_ratio: MetricValue
    sortino_ratio: MetricValue
    calmar_ratio: MetricValue
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "assumption_spec": self.assumption_spec.as_dict(),
            "period_return_count": self.period_return_count,
            "mean_period_return": self.mean_period_return.as_dict(),
            "mean_excess_return": self.mean_excess_return.as_dict(),
            "period_volatility": self.period_volatility.as_dict(),
            "annualized_volatility": self.annualized_volatility.as_dict(),
            "downside_deviation": self.downside_deviation.as_dict(),
            "annualized_downside_deviation": self.annualized_downside_deviation.as_dict(),
            "sharpe_ratio": self.sharpe_ratio.as_dict(),
            "sortino_ratio": self.sortino_ratio.as_dict(),
            "calmar_ratio": self.calmar_ratio.as_dict(),
            "warnings": list(self.warnings),
        }


def compute_risk_adjusted_ratios(
    equity_curve: Sequence[EquityObservation],
    *,
    spec: AnnualizationSpec,
    return_metrics: ReturnMetrics | None = None,
    drawdown_summary: DrawdownSummary | None = None,
) -> RiskAdjustedRatios:
    """Compute Sharpe, Sortino, and Calmar ratios with honest N/A reasons when undefined."""
    if not isinstance(spec, AnnualizationSpec):
        raise ValidationError("spec must be an AnnualizationSpec")
    pts = _validate_equity_series(equity_curve)
    ret_summary = (
        return_metrics
        if return_metrics is not None
        else compute_return_metrics(pts, annual_days=spec.annual_days, annualization_basis=spec.calendar_basis)
    )
    dd_summary = (
        drawdown_summary if drawdown_summary is not None else compute_drawdown_summary(pts)
    )

    warnings: list[str] = []
    returns: list[Decimal] = []
    zero_equity_reason: str | None = None
    for idx in range(1, len(pts)):
        prev_eq = pts[idx - 1].equity
        if prev_eq <= _ZERO:
            zero_equity_reason = "encountered non-positive prior equity while computing period returns"
            break
        returns.append((pts[idx].equity / prev_eq) - _ONE)

    n = len(returns)
    if zero_equity_reason is not None:
        na_zero = MetricValue.na(zero_equity_reason)
        calmar = _compute_calmar(ret_summary, dd_summary)
        warnings.append("Period return ratios unavailable due to zero prior equity point.")
        return RiskAdjustedRatios(
            assumption_spec=spec,
            period_return_count=n,
            mean_period_return=na_zero,
            mean_excess_return=na_zero,
            period_volatility=na_zero,
            annualized_volatility=na_zero,
            downside_deviation=na_zero,
            annualized_downside_deviation=na_zero,
            sharpe_ratio=na_zero,
            sortino_ratio=na_zero,
            calmar_ratio=calmar,
            warnings=tuple(warnings),
        )

    if n < spec.low_sample_warning_threshold:
        warnings.append(
            f"Low statistical sample size: only {n} period return(s) observed "
            f"(recommended >= {spec.low_sample_warning_threshold})."
        )

    if n < spec.min_return_observations:
        reason = (
            f"insufficient period return observations (need >= {spec.min_return_observations}, got {n})"
        )
        mean_ret = MetricValue.of(returns[0]) if n == 1 else MetricValue.na(reason)
        rf_per_bar = spec.per_period_risk_free_rate
        mean_exc = MetricValue.of(returns[0] - rf_per_bar) if n == 1 else MetricValue.na(reason)
        na_val = MetricValue.na(reason)
        return RiskAdjustedRatios(
            assumption_spec=spec,
            period_return_count=n,
            mean_period_return=mean_ret,
            mean_excess_return=mean_exc,
            period_volatility=na_val,
            annualized_volatility=na_val,
            downside_deviation=na_val,
            annualized_downside_deviation=na_val,
            sharpe_ratio=na_val,
            sortino_ratio=na_val,
            calmar_ratio=_compute_calmar(ret_summary, dd_summary),
            warnings=tuple(warnings),
        )

    n_dec = Decimal(n)
    rf_per_bar = spec.per_period_risk_free_rate
    mean_ret_val = sum(returns, start=_ZERO) / n_dec
    excess = [r - rf_per_bar for r in returns]
    mean_exc_val = sum(excess, start=_ZERO) / n_dec

    sq_dev_sum = sum(((x - mean_exc_val) ** 2 for x in excess), start=_ZERO)
    sample_var = sq_dev_sum / Decimal(n - 1)
    std_val = decimal_sqrt(sample_var)
    ann_factor = decimal_sqrt(spec.periods_per_year)
    ann_vol_val = std_val * ann_factor

    downside_sq_sum = sum((min(_ZERO, x) ** 2 for x in excess), start=_ZERO)
    downside_var = downside_sq_sum / n_dec
    downside_val = decimal_sqrt(downside_var)
    ann_downside_val = downside_val * ann_factor

    if std_val == _ZERO:
        sharpe = MetricValue.na("sample excess return volatility is zero; Sharpe ratio is undefined")
    else:
        sharpe = MetricValue.of(ann_factor * mean_exc_val / std_val)

    if downside_val == _ZERO:
        sortino = MetricValue.na(
            "downside deviation below risk-free rate is zero; Sortino ratio is undefined"
        )
    else:
        sortino = MetricValue.of(ann_factor * mean_exc_val / downside_val)

    return RiskAdjustedRatios(
        assumption_spec=spec,
        period_return_count=n,
        mean_period_return=MetricValue.of(mean_ret_val),
        mean_excess_return=MetricValue.of(mean_exc_val),
        period_volatility=MetricValue.of(std_val),
        annualized_volatility=MetricValue.of(ann_vol_val),
        downside_deviation=MetricValue.of(downside_val),
        annualized_downside_deviation=MetricValue.of(ann_downside_val),
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        calmar_ratio=_compute_calmar(ret_summary, dd_summary),
        warnings=tuple(warnings),
    )


def _compute_calmar(return_metrics: ReturnMetrics, drawdown_summary: DrawdownSummary) -> MetricValue:
    if not return_metrics.annualized_return.is_available:
        return MetricValue.na(
            f"Calmar unavailable: {return_metrics.annualized_return.reason}"
        )
    assert return_metrics.annualized_return.value is not None
    if drawdown_summary.max_drawdown <= _ZERO:
        return MetricValue.na("max drawdown is zero; Calmar ratio is undefined")
    return MetricValue.of(return_metrics.annualized_return.value / drawdown_summary.max_drawdown)


def analyze_risk_adjusted_ratios(
    result: BacktestResult,
    *,
    annual_risk_free_rate: Decimal = _ZERO,
    annual_days: Decimal = _DEFAULT_ANNUAL_DAYS,
    calendar_basis: str = "crypto_24x7_365d",
) -> RiskAdjustedRatios:
    """Compute Sharpe, Sortino, and Calmar directly from a Phase 4 `BacktestResult`."""
    spec = AnnualizationSpec(
        timeframe=result.timeframe,
        annual_risk_free_rate=annual_risk_free_rate,
        annual_days=annual_days,
        calendar_basis=calendar_basis,
    )
    ret_metrics = analyze_returns(result, annual_days=annual_days)
    dd_summary = analyze_drawdowns(result)
    return compute_risk_adjusted_ratios(
        result.equity_curve,
        spec=spec,
        return_metrics=ret_metrics,
        drawdown_summary=dd_summary,
    )
