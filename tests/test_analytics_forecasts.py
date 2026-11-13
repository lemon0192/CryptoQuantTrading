"""Tests for P5-E forecast accuracy, Brier score, calibration, abstention, and temporal isolation."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.analytics import (
    ForecastOutcome,
    MetricStatus,
    evaluate_forecasts,
    resolve_forecast_outcome,
)
from cryptoquanttrading.core.backtest import LiveMarketClock
from cryptoquanttrading.core.forecasts import (
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _forecast(
    fid: str,
    as_of: datetime,
    probs: dict[str, str],
    decision_kind: DecisionKind = DecisionKind.SELECT_STRATEGY,
    *,
    evidence_kind: EvidenceKind = EvidenceKind.VERIFIED_MARKET_DATA,
    available_at: datetime | None = ...,
    revision: int = 1,
) -> Forecast:
    avail = as_of if available_at is ... else available_at
    decision = Decision(
        decision_id=f"dec-{fid}-{revision}",
        forecast_id=fid,
        as_of=as_of,
        kind=decision_kind,
        selected_strategy_id="sma_cross" if decision_kind is DecisionKind.SELECT_STRATEGY else None,
        target_weight=Decimal("0.5") if decision_kind is DecisionKind.SELECT_STRATEGY else Decimal("0"),
        rationale="deterministic test forecast",
        risk_policy_version="risk-v1",
    )
    return Forecast(
        forecast_id=fid,
        as_of=as_of,
        market=_BTC,
        horizon=timedelta(hours=24),
        target="return_class",
        thresholds={"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")},
        probabilities={k: Decimal(v) for k, v in probs.items()},
        evidence_refs=(
            Evidence(
                evidence_id=f"ev-{fid}",
                kind=evidence_kind,
                source="bybit_snapshot",
                summary="verified historical close",
                available_at=avail,
                observed_at=avail,
            ),
        ),
        scenarios=(Scenario("base", "breakout above high", "close back inside range"),),
        invalidation="price drops below stop level",
        decision=decision,
        model_version="baseline-v1",
        risk_policy_version="risk-v1",
        revision=revision,
    )


def _outcome(fc: Forecast, label: str, *, evaluated_at: datetime | None = None) -> ForecastOutcome:
    return ForecastOutcome(
        forecast_id=fc.forecast_id,
        revision=fc.revision,
        market=fc.market,
        forecast_as_of=fc.as_of,
        expires_at=fc.expires_at,
        evaluated_at=evaluated_at or fc.expires_at,
        realized_outcome=label,
    )


def test_brier_accuracy_calibration_abstention_and_baselines_match_hand_calc() -> None:
    t0 = _BASE
    t1 = _BASE + timedelta(days=2)
    t2 = _BASE + timedelta(days=4)

    f1 = _forecast("F1", t0, {"down": "0.1", "flat": "0.2", "up": "0.7"}, DecisionKind.SELECT_STRATEGY)
    f2 = _forecast("F2", t1, {"down": "0.8", "flat": "0.1", "up": "0.1"}, DecisionKind.SELECT_STRATEGY)
    f3 = _forecast("F3", t2, {"down": "0.3", "flat": "0.4", "up": "0.3"}, DecisionKind.WAIT)

    o1 = _outcome(f1, "up")
    o2 = _outcome(f2, "flat")

    # Evaluate at t2 (F3 expires at t2 + 24h > t2, so F3 stays pending!)
    report = evaluate_forecasts([f1, f2, f3], [o1, o2], evaluation_as_of=t2)

    # Distinct scorecard identity (never confused with portfolio returns)
    assert report.scorecard_type == "forecast_accuracy_and_calibration"
    assert report.distinct_horizon_boundary_enforced is True
    assert report.total_forecasts == 3
    assert report.eligible_forecasts == 3
    assert report.evaluated_count == 2
    assert report.pending_count == 1
    assert report.abstention_count == 1
    assert report.active_decision_count == 2
    assert report.abstention_rate.value == Decimal("1") / Decimal("3")
    assert report.directional_accuracy.value == Decimal("0.5")
    assert report.active_directional_accuracy.value == Decimal("0.5")

    # Hand calc Brier: ((0.01 + 0.04 + 0.09) + (0.64 + 0.81 + 0.01)) / 2 = 0.80
    assert report.brier_score.value == Decimal("0.8")
    # Hand calc ECE (5 bins): 0.5*|1 - 0.7| + 0.5*|0 - 0.8| = 0.55
    assert report.expected_calibration_error.value == Decimal("0.55")
    assert len(report.calibration_bins) == 2

    # Uniform baseline over 3 classes has Brier = 2/3; model (0.80) loses -> negative BSS
    uni = next(b for b in report.baselines if b.baseline_id == "uniform_random")
    assert abs((uni.brier_score.value or Decimal("0")) - (Decimal("2") / Decimal("3"))) < Decimal("1e-18")
    assert uni.beats_baseline_on_brier is False
    assert (uni.model_brier_skill_score.value or Decimal("0")) < Decimal("0")

    prior = next(b for b in report.baselines if b.baseline_id == "causal_expanding_prior")
    assert prior.evaluated_count == 2
    assert any("Low evaluated forecast sample" in w for w in report.warnings)

    # Verify JSON and calibration CSV export
    parsed = json.loads(report.to_json())
    assert parsed["scorecard_type"] == "forecast_accuracy_and_calibration"
    cal_rows = list(csv.DictReader(io.StringIO(report.to_calibration_csv())))
    assert len(cal_rows) == 2


def test_blocks_future_outcome_labels_and_premature_resolution() -> None:
    t0 = _BASE
    fc = _forecast("F_TIME", t0, {"down": "0.2", "flat": "0.3", "up": "0.5"})

    # 1. Cannot construct ForecastOutcome evaluated before forecast.expires_at
    with pytest.raises(SimulationError, match="anti-lookahead violation"):
        ForecastOutcome(
            forecast_id=fc.forecast_id,
            revision=fc.revision,
            market=_BTC,
            forecast_as_of=t0,
            expires_at=fc.expires_at,
            evaluated_at=fc.expires_at - timedelta(seconds=1),
            realized_outcome="up",
        )

    # 2. Future label injected before evaluation_as_of is rejected!
    future_oc = _outcome(fc, "up")
    with pytest.raises(SimulationError, match="future evaluation label blocked"):
        evaluate_forecasts([fc], [future_oc], evaluation_as_of=t0 + timedelta(hours=12))

    # 3. LiveMarketClock blocks evaluating against future cutoff
    live_clock = LiveMarketClock(clock_fn=lambda: t0 + timedelta(hours=12))
    with pytest.raises(SimulationError, match="ahead of live market clock"):
        evaluate_forecasts([fc], [], evaluation_as_of=fc.expires_at, market_clock=live_clock)

    # 4. Candle resolution rejects bars closing before expires_at
    premature_bar = Candle(
        market=_BTC,
        timeframe=Timeframe.HOUR_1,
        open_time=t0 + timedelta(hours=22),
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("99"),
        close=Decimal("103"),
        volume=Decimal("10"),
    )
    with pytest.raises(SimulationError, match="anti-lookahead violation"):
        resolve_forecast_outcome(fc, entry_price=Decimal("100"), resolution_bar=premature_bar)

    # 5. Valid expired candle resolves deterministically (+3% > +1% threshold -> "up")
    valid_bar = Candle(
        market=_BTC,
        timeframe=Timeframe.DAY_1,
        open_time=t0,
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("99"),
        close=Decimal("103"),
        volume=Decimal("10"),
    )
    resolved = resolve_forecast_outcome(
        fc,
        entry_price=Decimal("100"),
        resolution_bar=valid_bar,
        observed_at=valid_bar.close_time,
        mode=AvailabilityMode.STRICT_OBSERVED,
    )
    assert resolved.realized_outcome == "up"
    assert resolved.realized_return == Decimal("0.03")


def test_strict_replay_excludes_unverified_rumor_forecasts_and_empty_reports_na() -> None:
    t0 = _BASE
    rumor_fc = _forecast(
        "F_RUMOR",
        t0,
        {"down": "0.1", "flat": "0.1", "up": "0.8"},
        evidence_kind=EvidenceKind.UNVERIFIED_PUBLIC_RUMOR,
        available_at=None,
    )
    verified_fc = _forecast("F_VERIFIED", t0, {"down": "0.1", "flat": "0.1", "up": "0.8"})
    oc_verified = _outcome(verified_fc, "up")

    # Under strict_replay_only, rumor forecast is excluded from metrics cleanly.
    strict_rep = evaluate_forecasts(
        [rumor_fc, verified_fc],
        [oc_verified],
        evaluation_as_of=verified_fc.expires_at,
        strict_replay_only=True,
    )
    assert strict_rep.unverified_excluded_count == 1
    assert strict_rep.eligible_forecasts == 1
    assert strict_rep.evaluated_count == 1
    assert strict_rep.directional_accuracy.value == Decimal("1")

    # Only rumor forecast under strict replay -> 0 evaluated -> honest N/A
    empty_rep = evaluate_forecasts(
        [rumor_fc],
        [],
        evaluation_as_of=rumor_fc.expires_at,
        strict_replay_only=True,
    )
    assert empty_rep.evaluated_count == 0
    assert empty_rep.directional_accuracy.status is MetricStatus.NA
    assert empty_rep.brier_score.status is MetricStatus.NA
    assert empty_rep.expected_calibration_error.status is MetricStatus.NA
