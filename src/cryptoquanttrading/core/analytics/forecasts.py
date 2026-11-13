"""Forecast directional accuracy, Brier score, calibration, abstention, and baseline scoring (P5-E)."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType

from cryptoquanttrading.core.analytics.common import MetricValue, validate_finite_decimal
from cryptoquanttrading.core.backtest.clock import MarketClock
from cryptoquanttrading.core.forecasts.schemas import DecisionKind, Forecast
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    _utc_aware,
    effective_available_at,
)
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_DEFAULT_MIN_FORECASTS_WARNING = 20

FORECAST_METRIC_DEFINITIONS: Mapping[str, str] = MappingProxyType({
    "directional_accuracy": (
        "fraction of evaluated forecasts where argmax(probabilities) matches realized_outcome "
        "(lexicographical tie-break; distinct from trading P&L)"
    ),
    "active_directional_accuracy": (
        "directional accuracy restricted to evaluated forecasts with active decisions "
        "(excluding WAIT and NO_TRADE)"
    ),
    "abstention_rate": "fraction of forecasts with DecisionKind in {WAIT, NO_TRADE}",
    "brier_score": (
        "multiclass Brier score: mean over N evaluated forecasts of "
        "sum_k (p_{i,k} - y_{i,k})^2; 0 is best, 2 is worst"
    ),
    "expected_calibration_error": (
        "sum_b (n_b / N) * |empirical_accuracy_b - mean_confidence_b| across confidence bins"
    ),
    "brier_skill_score": "1 - (model_brier_score / baseline_brier_score); > 0 outperforms baseline",
    "temporal_boundary": (
        "each Forecast has forecast.as_of < forecast.expires_at <= outcome.evaluated_at; "
        "labels beyond evaluation_as_of are strictly blocked"
    ),
})


@dataclass(frozen=True, slots=True)
class ForecastOutcome:
    """Realized post-horizon ground-truth label separated strictly from Forecast creation."""

    forecast_id: str
    revision: int
    market: Market
    forecast_as_of: datetime
    expires_at: datetime
    evaluated_at: datetime
    realized_outcome: str
    realized_return: Decimal | None = None
    source: str = "verified_market_data"

    def __post_init__(self) -> None:
        if not isinstance(self.forecast_id, str) or not self.forecast_id.strip():
            raise ValidationError("forecast_id must be a non-empty string")
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < 1:
            raise ValidationError("revision must be an integer >= 1")
        if not isinstance(self.market, Market):
            raise ValidationError("outcome.market must be a Market")
        _utc_aware(self.forecast_as_of, "forecast_as_of")
        _utc_aware(self.expires_at, "expires_at")
        _utc_aware(self.evaluated_at, "evaluated_at")
        if self.expires_at <= self.forecast_as_of:
            raise SimulationError("outcome.expires_at must be strictly after forecast_as_of")
        if self.evaluated_at < self.expires_at:
            raise SimulationError(
                "anti-lookahead violation: forecast outcome cannot be evaluated before expires_at"
            )
        if not isinstance(self.realized_outcome, str) or not self.realized_outcome.strip():
            raise ValidationError("realized_outcome must be a non-empty string")
        if self.realized_return is not None:
            validate_finite_decimal(self.realized_return, "realized_return")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValidationError("outcome.source must be a non-empty string")

    def as_dict(self) -> dict[str, object]:
        return {
            "forecast_id": self.forecast_id,
            "revision": self.revision,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "forecast_as_of": self.forecast_as_of.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "evaluated_at": self.evaluated_at.isoformat(),
            "realized_outcome": self.realized_outcome,
            "realized_return": (
                str(self.realized_return) if self.realized_return is not None else None
            ),
            "source": self.source,
        }


def resolve_forecast_outcome(
    forecast: Forecast,
    *,
    entry_price: Decimal,
    resolution_bar: Candle,
    observed_at: datetime | None = None,
    mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
) -> ForecastOutcome:
    """Resolve realized outcome for `forecast` strictly from an expired, available candle."""
    if not isinstance(forecast, Forecast):
        raise ValidationError("forecast must be a Forecast")
    if not isinstance(resolution_bar, Candle):
        raise ValidationError("resolution_bar must be a Candle")
    if resolution_bar.market != forecast.market:
        raise ValidationError("resolution_bar.market mismatches forecast.market")
    entry = validate_finite_decimal(entry_price, "entry_price")
    if entry <= _ZERO:
        raise ValidationError("entry_price must be positive")

    avail = effective_available_at(resolution_bar, mode=mode, observed_at=observed_at)
    if avail is None:
        raise SimulationError(
            "resolution_bar has no verifiable availability timestamp under current AvailabilityMode"
        )
    if resolution_bar.close_time < forecast.expires_at or avail < forecast.expires_at:
        raise SimulationError(
            "anti-lookahead violation: resolution_bar cannot resolve forecast before expires_at"
        )

    ret = (resolution_bar.close / entry) - _ONE
    probs = forecast.probabilities
    thresholds = forecast.thresholds
    if "down_below" in thresholds and "up_above" in thresholds and {"down", "up"}.issubset(probs):
        if ret < thresholds["down_below"]:
            label = "down"
        elif ret > thresholds["up_above"]:
            label = "up"
        elif "flat" in probs:
            label = "flat"
        else:
            label = "up" if ret > _ZERO else "down"
    elif {"down", "up"}.issubset(probs):
        label = "up" if ret > _ZERO else ("flat" if ret == _ZERO and "flat" in probs else "down")
    else:
        raise ValidationError(
            "cannot resolve return outcome without matching thresholds/outcomes in forecast"
        )

    if label not in probs:
        raise ValidationError(f"resolved outcome '{label}' is not in forecast.probabilities")

    return ForecastOutcome(
        forecast_id=forecast.forecast_id,
        revision=forecast.revision,
        market=forecast.market,
        forecast_as_of=forecast.as_of,
        expires_at=forecast.expires_at,
        evaluated_at=max(resolution_bar.close_time, avail),
        realized_outcome=label,
        realized_return=ret,
        source=f"candle:{resolution_bar.timeframe.value}",
    )


@dataclass(frozen=True, slots=True)
class CalibrationBin:
    """Confidence reliability bucket comparing predicted confidence vs empirical hit rate."""

    bin_index: int
    lower_bound: Decimal
    upper_bound: Decimal
    count: int
    mean_predicted_probability: Decimal
    empirical_accuracy: Decimal
    calibration_gap: Decimal

    def as_dict(self) -> dict[str, object]:
        return {
            "bin_index": self.bin_index,
            "lower_bound": str(self.lower_bound),
            "upper_bound": str(self.upper_bound),
            "count": self.count,
            "mean_predicted_probability": str(self.mean_predicted_probability),
            "empirical_accuracy": str(self.empirical_accuracy),
            "calibration_gap": str(self.calibration_gap),
        }


@dataclass(frozen=True, slots=True)
class BaselineComparison:
    """Comparison against a strictly causal probabilistic / directional reference baseline."""

    baseline_id: str
    description: str
    evaluated_count: int
    directional_accuracy: MetricValue
    brier_score: MetricValue
    model_brier_skill_score: MetricValue
    beats_baseline_on_brier: bool | None

    def as_dict(self) -> dict[str, object]:
        return {
            "baseline_id": self.baseline_id,
            "description": self.description,
            "evaluated_count": self.evaluated_count,
            "directional_accuracy": self.directional_accuracy.as_dict(),
            "brier_score": self.brier_score.as_dict(),
            "model_brier_skill_score": self.model_brier_skill_score.as_dict(),
            "beats_baseline_on_brier": self.beats_baseline_on_brier,
        }


@dataclass(frozen=True, slots=True)
class ForecastEvaluationReport:
    """Separated forecast accuracy, probability calibration, abstention, and baseline scorecard."""

    scorecard_type: str
    evaluation_as_of: datetime | None
    total_forecasts: int
    eligible_forecasts: int
    evaluated_count: int
    pending_count: int
    unverified_excluded_count: int
    abstention_count: int
    active_decision_count: int
    evaluated_active_count: int
    abstention_rate: MetricValue
    directional_accuracy: MetricValue
    active_directional_accuracy: MetricValue
    brier_score: MetricValue
    expected_calibration_error: MetricValue
    calibration_bins: tuple[CalibrationBin, ...]
    baselines: tuple[BaselineComparison, ...]
    distinct_horizon_boundary_enforced: bool
    metric_definitions: Mapping[str, str]
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "scorecard_type": self.scorecard_type,
            "evaluation_as_of": (
                self.evaluation_as_of.isoformat() if self.evaluation_as_of is not None else None
            ),
            "total_forecasts": self.total_forecasts,
            "eligible_forecasts": self.eligible_forecasts,
            "evaluated_count": self.evaluated_count,
            "pending_count": self.pending_count,
            "unverified_excluded_count": self.unverified_excluded_count,
            "abstention_count": self.abstention_count,
            "active_decision_count": self.active_decision_count,
            "evaluated_active_count": self.evaluated_active_count,
            "abstention_rate": self.abstention_rate.as_dict(),
            "directional_accuracy": self.directional_accuracy.as_dict(),
            "active_directional_accuracy": self.active_directional_accuracy.as_dict(),
            "brier_score": self.brier_score.as_dict(),
            "expected_calibration_error": self.expected_calibration_error.as_dict(),
            "calibration_bins": [b.as_dict() for b in self.calibration_bins],
            "baselines": [b.as_dict() for b in self.baselines],
            "distinct_horizon_boundary_enforced": self.distinct_horizon_boundary_enforced,
            "metric_definitions": dict(self.metric_definitions),
            "warnings": list(self.warnings),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)

    def to_calibration_csv(self) -> str:
        buf = io.StringIO()
        fieldnames = [
            "bin_index",
            "lower_bound",
            "upper_bound",
            "count",
            "mean_predicted_probability",
            "empirical_accuracy",
            "calibration_gap",
            "scorecard_type",
            "overall_brier_score",
            "expected_calibration_error",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for b in self.calibration_bins:
            row = b.as_dict()
            row["scorecard_type"] = self.scorecard_type
            row["overall_brier_score"] = self.brier_score.display
            row["expected_calibration_error"] = self.expected_calibration_error.display
            writer.writerow(row)
        return buf.getvalue()


def _argmax_label(probabilities: Mapping[str, Decimal]) -> tuple[str, Decimal]:
    # Sort by outcome name first so ties break deterministically by label order.
    best_label = ""
    best_prob = Decimal("-1")
    for label in sorted(probabilities):
        prob = probabilities[label]
        if prob > best_prob:
            best_prob = prob
            best_label = label
    return best_label, best_prob


def _multiclass_brier(probabilities: Mapping[str, Decimal], realized_outcome: str) -> Decimal:
    return sum(
        (
            (prob - (_ONE if label == realized_outcome else _ZERO)) ** 2
            for label, prob in probabilities.items()
        ),
        start=_ZERO,
    )


def evaluate_forecasts(
    forecasts: Sequence[Forecast],
    outcomes: Sequence[ForecastOutcome],
    *,
    evaluation_as_of: datetime | None = None,
    market_clock: MarketClock | None = None,
    strict_replay_only: bool = False,
    num_calibration_bins: int = 5,
    min_forecasts_warning: int = _DEFAULT_MIN_FORECASTS_WARNING,
) -> ForecastEvaluationReport:
    """Evaluate forecast accuracy, calibration, abstention, and causal baselines without future leakage."""
    if isinstance(num_calibration_bins, bool) or num_calibration_bins < 2:
        raise ValidationError("num_calibration_bins must be an integer >= 2")
    if isinstance(min_forecasts_warning, bool) or min_forecasts_warning < 1:
        raise ValidationError("min_forecasts_warning must be an integer >= 1")
    if market_clock is not None and not isinstance(market_clock, MarketClock):
        raise ValidationError("market_clock must implement MarketClock")

    cutoff: datetime | None = None
    if evaluation_as_of is not None:
        _utc_aware(evaluation_as_of, "evaluation_as_of")
        cutoff = evaluation_as_of
        if market_clock is not None:
            market_clock.ensure_reachable(cutoff)
    elif market_clock is not None:
        cutoff = market_clock.now

    seen_forecasts: dict[tuple[str, int], Forecast] = {}
    for fc in forecasts:
        if not isinstance(fc, Forecast):
            raise ValidationError("forecasts must contain Forecast instances")
        key = (fc.forecast_id, fc.revision)
        if key in seen_forecasts:
            raise ValidationError(f"duplicate forecast entry: {key}")
        if cutoff is not None and fc.as_of > cutoff:
            raise SimulationError(
                f"anti-lookahead violation: forecast '{fc.forecast_id}' as_of {fc.as_of.isoformat()} "
                f"exceeds evaluation_as_of {cutoff.isoformat()}"
            )
        seen_forecasts[key] = fc

    seen_outcomes: dict[tuple[str, int], ForecastOutcome] = {}
    for oc in outcomes:
        if not isinstance(oc, ForecastOutcome):
            raise ValidationError("outcomes must contain ForecastOutcome instances")
        key = (oc.forecast_id, oc.revision)
        if key in seen_outcomes:
            raise ValidationError(f"duplicate outcome entry: {key}")
        if cutoff is not None and oc.evaluated_at > cutoff:
            raise SimulationError(
                f"future evaluation label blocked: outcome '{oc.forecast_id}' rev {oc.revision} "
                f"evaluated_at {oc.evaluated_at.isoformat()} exceeds evaluation_as_of {cutoff.isoformat()}"
            )
        seen_outcomes[key] = oc

    warnings: list[str] = []
    unverified_excluded = 0
    eligible_forecasts: list[Forecast] = []
    for fc in sorted(seen_forecasts.values(), key=lambda f: (f.as_of, f.forecast_id, f.revision)):
        if strict_replay_only and fc.has_unverified_evidence:
            unverified_excluded += 1
            continue
        eligible_forecasts.append(fc)

    if unverified_excluded > 0:
        warnings.append(
            f"Excluded {unverified_excluded} forecast(s) containing unverified evidence under strict replay."
        )

    abstention_count = sum(
        1 for fc in eligible_forecasts if fc.decision.kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE)
    )
    active_decision_count = len(eligible_forecasts) - abstention_count

    if eligible_forecasts:
        abstention_rate = MetricValue.of(
            Decimal(abstention_count) / Decimal(len(eligible_forecasts))
        )
    else:
        abstention_rate = MetricValue.na("no eligible forecasts available")

    evaluated_pairs: list[tuple[Forecast, ForecastOutcome]] = []
    pending_count = 0

    for fc in eligible_forecasts:
        key = (fc.forecast_id, fc.revision)
        oc = seen_outcomes.get(key)
        if oc is not None:
            if oc.market != fc.market:
                raise ValidationError(f"outcome market mismatches forecast '{fc.forecast_id}'")
            if oc.forecast_as_of != fc.as_of or oc.expires_at != fc.expires_at:
                raise SimulationError(
                    f"temporal metadata mismatch between forecast '{fc.forecast_id}' and outcome"
                )
            if oc.realized_outcome not in fc.probabilities:
                raise ValidationError(
                    f"outcome '{oc.realized_outcome}' not defined in forecast '{fc.forecast_id}' probabilities"
                )
            if cutoff is not None and fc.expires_at > cutoff:
                raise SimulationError(
                    f"future evaluation label blocked: forecast '{fc.forecast_id}' has not expired by {cutoff.isoformat()}"
                )
            evaluated_pairs.append((fc, oc))
        elif cutoff is not None and fc.expires_at > cutoff:
            pending_count += 1
        elif cutoff is None:
            pending_count += 1
        else:
            pending_count += 1

    if len(evaluated_pairs) < min_forecasts_warning:
        warnings.append(
            f"Low evaluated forecast sample ({len(evaluated_pairs)} < {min_forecasts_warning}); "
            "accuracy and Brier calibration carry high statistical uncertainty."
        )

    n_eval = len(evaluated_pairs)
    if n_eval == 0:
        na_none = MetricValue.na("no resolved forecast outcomes available for evaluation")
        return ForecastEvaluationReport(
            scorecard_type="forecast_accuracy_and_calibration",
            evaluation_as_of=cutoff,
            total_forecasts=len(seen_forecasts),
            eligible_forecasts=len(eligible_forecasts),
            evaluated_count=0,
            pending_count=pending_count,
            unverified_excluded_count=unverified_excluded,
            abstention_count=abstention_count,
            active_decision_count=active_decision_count,
            evaluated_active_count=0,
            abstention_rate=abstention_rate,
            directional_accuracy=na_none,
            active_directional_accuracy=MetricValue.na("no evaluated active forecasts"),
            brier_score=na_none,
            expected_calibration_error=na_none,
            calibration_bins=(),
            baselines=(),
            distinct_horizon_boundary_enforced=True,
            metric_definitions=FORECAST_METRIC_DEFINITIONS,
            warnings=tuple(warnings),
        )

    n_eval_dec = Decimal(n_eval)
    correct_total = 0
    active_total = 0
    active_correct = 0
    brier_sum = _ZERO
    conf_acc_pairs: list[tuple[Decimal, Decimal]] = []

    uniform_correct = 0
    uniform_brier_sum = _ZERO

    # Strictly causal expanding-prior baseline: only uses outcomes evaluated <= current fc.as_of.
    causal_prior_counts: dict[str, int] = {}
    pending_history: list[ForecastOutcome] = []
    prior_correct = 0
    prior_brier_sum = _ZERO

    for fc, oc in evaluated_pairs:
        # Advance causal history strictly up to `fc.as_of`.
        still_pending: list[ForecastOutcome] = []
        for past_oc in pending_history:
            if past_oc.evaluated_at <= fc.as_of:
                causal_prior_counts[past_oc.realized_outcome] = (
                    causal_prior_counts.get(past_oc.realized_outcome, 0) + 1
                )
            else:
                still_pending.append(past_oc)
        pending_history = still_pending

        pred_label, pred_prob = _argmax_label(fc.probabilities)
        is_hit = pred_label == oc.realized_outcome
        if is_hit:
            correct_total += 1
        if fc.decision.kind not in (DecisionKind.WAIT, DecisionKind.NO_TRADE):
            active_total += 1
            if is_hit:
                active_correct += 1
        brier_sum += _multiclass_brier(fc.probabilities, oc.realized_outcome)
        conf_acc_pairs.append((pred_prob, _ONE if is_hit else _ZERO))

        classes = sorted(fc.probabilities)
        k_count = Decimal(len(classes))
        uni_probs = {cls: _ONE / k_count for cls in classes}
        uni_pred, _ = _argmax_label(uni_probs)
        if uni_pred == oc.realized_outcome:
            uniform_correct += 1
        uniform_brier_sum += _multiclass_brier(uni_probs, oc.realized_outcome)

        prior_total = sum(causal_prior_counts.get(cls, 0) for cls in classes)
        if prior_total == 0:
            prior_probs = uni_probs
        else:
            prior_total_dec = Decimal(prior_total)
            prior_probs = {
                cls: Decimal(causal_prior_counts.get(cls, 0)) / prior_total_dec
                for cls in classes
            }
        prior_pred, _ = _argmax_label(prior_probs)
        if prior_pred == oc.realized_outcome:
            prior_correct += 1
        prior_brier_sum += _multiclass_brier(prior_probs, oc.realized_outcome)

        pending_history.append(oc)

    dir_acc = MetricValue.of(Decimal(correct_total) / n_eval_dec)
    active_dir_acc = (
        MetricValue.of(Decimal(active_correct) / Decimal(active_total))
        if active_total > 0
        else MetricValue.na("no active non-abstaining forecasts were evaluated")
    )
    model_brier_val = brier_sum / n_eval_dec
    model_brier = MetricValue.of(model_brier_val)

    # Compute equal-width calibration bins over [0, 1] for predicted top-class confidence.
    bin_width = _ONE / Decimal(num_calibration_bins)
    bucket_entries: dict[int, list[tuple[Decimal, Decimal]]] = {}
    for conf, hit in conf_acc_pairs:
        idx = int((conf / bin_width).to_integral_value(rounding="ROUND_FLOOR"))
        if idx >= num_calibration_bins:
            idx = num_calibration_bins - 1
        if idx < 0:
            idx = 0
        bucket_entries.setdefault(idx, []).append((conf, hit))

    cal_bins: list[CalibrationBin] = []
    ece_sum = _ZERO
    for b_idx in range(num_calibration_bins):
        items = bucket_entries.get(b_idx)
        if not items:
            continue
        cnt = len(items)
        cnt_dec = Decimal(cnt)
        mean_conf = sum((c for c, _ in items), start=_ZERO) / cnt_dec
        emp_acc = sum((h for _, h in items), start=_ZERO) / cnt_dec
        gap = mean_conf - emp_acc
        cal_bins.append(
            CalibrationBin(
                bin_index=b_idx,
                lower_bound=Decimal(b_idx) * bin_width,
                upper_bound=(
                    _ONE if b_idx == num_calibration_bins - 1 else Decimal(b_idx + 1) * bin_width
                ),
                count=cnt,
                mean_predicted_probability=mean_conf,
                empirical_accuracy=emp_acc,
                calibration_gap=gap,
            )
        )
        ece_sum += (cnt_dec / n_eval_dec) * abs(emp_acc - mean_conf)

    ece = MetricValue.of(ece_sum)

    baselines = (
        _make_baseline(
            baseline_id="uniform_random",
            description="Equal probability across all outcome classes (1 / |classes|)",
            evaluated_count=n_eval,
            correct_count=uniform_correct,
            brier_sum=uniform_brier_sum,
            model_brier=model_brier_val,
        ),
        _make_baseline(
            baseline_id="causal_expanding_prior",
            description="Point-in-time empirical outcome frequencies observed strictly at or before forecast.as_of",
            evaluated_count=n_eval,
            correct_count=prior_correct,
            brier_sum=prior_brier_sum,
            model_brier=model_brier_val,
        ),
    )

    return ForecastEvaluationReport(
        scorecard_type="forecast_accuracy_and_calibration",
        evaluation_as_of=cutoff,
        total_forecasts=len(seen_forecasts),
        eligible_forecasts=len(eligible_forecasts),
        evaluated_count=n_eval,
        pending_count=pending_count,
        unverified_excluded_count=unverified_excluded,
        abstention_count=abstention_count,
        active_decision_count=active_decision_count,
        evaluated_active_count=active_total,
        abstention_rate=abstention_rate,
        directional_accuracy=dir_acc,
        active_directional_accuracy=active_dir_acc,
        brier_score=model_brier,
        expected_calibration_error=ece,
        calibration_bins=tuple(cal_bins),
        baselines=baselines,
        distinct_horizon_boundary_enforced=True,
        metric_definitions=FORECAST_METRIC_DEFINITIONS,
        warnings=tuple(warnings),
    )


def _make_baseline(
    *,
    baseline_id: str,
    description: str,
    evaluated_count: int,
    correct_count: int,
    brier_sum: Decimal,
    model_brier: Decimal,
) -> BaselineComparison:
    n_dec = Decimal(evaluated_count)
    base_brier = brier_sum / n_dec
    if base_brier == _ZERO:
        bss = MetricValue.na("baseline Brier score is zero; Brier skill score is undefined")
        beats = None
    else:
        bss = MetricValue.of(_ONE - (model_brier / base_brier))
        beats = model_brier < base_brier
    return BaselineComparison(
        baseline_id=baseline_id,
        description=description,
        evaluated_count=evaluated_count,
        directional_accuracy=MetricValue.of(Decimal(correct_count) / n_dec),
        brier_score=MetricValue.of(base_brier),
        model_brier_skill_score=bss,
        beats_baseline_on_brier=beats,
    )
