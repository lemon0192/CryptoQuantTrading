"""Tests for P3-E Forecast, Scenario, Evidence, Decision, and ActionPlan schemas."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.forecasts import (
    ActionPlan,
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_AS_OF = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def _valid_forecast(*, decision_kind: DecisionKind = DecisionKind.WAIT) -> Forecast:
    ev_market = Evidence(
        evidence_id="price_snapshot_01",
        kind=EvidenceKind.VERIFIED_MARKET_DATA,
        source="snapshots/snap_abc.parquet",
        summary="Verified 1h BTCUSDT close sequence prior to as_of",
        available_at=_AS_OF,
        observed_at=_AS_OF,
        snapshot_id="snap_abc",
    )
    ev_rumor = Evidence(
        evidence_id="rumor_02",
        kind=EvidenceKind.UNVERIFIED_PUBLIC_RUMOR,
        source="public-post://unverified-item",
        summary="Unconfirmed market chatter preserved for audit only",
        available_at=None,
    )
    decision = Decision(
        decision_id="DEC-1",
        forecast_id="EXP-1001-F1",
        as_of=_AS_OF,
        kind=decision_kind,
        selected_strategy_id="sma_cross" if decision_kind is DecisionKind.SELECT_STRATEGY else None,
        target_weight=Decimal("0.5") if decision_kind is DecisionKind.SELECT_STRATEGY else Decimal("0"),
        rationale="Mixed signals; preserve disciplined position posture",
        risk_policy_version="risk-v1",
    )
    plan = ActionPlan(
        plan_id="PLAN-1",
        forecast_id="EXP-1001-F1",
        decision=decision,
        market=_BTC,
        timeframe=_TF,
        entry_trigger="Wait for confirmed daily breakout or follow SMA cross",
        invalidation_condition="Invalidated if support breaks with rising volume",
        max_target_weight=Decimal("0.5") if decision_kind is DecisionKind.SELECT_STRATEGY else Decimal("0"),
        recommended_strategy_id=decision.selected_strategy_id,
    )
    return Forecast(
        forecast_id="EXP-1001-F1",
        as_of=_AS_OF,
        market=_BTC,
        horizon=timedelta(hours=24),
        target="return_class",
        thresholds={"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")},
        probabilities={
            "down": Decimal("0.40"),
            "flat": Decimal("0.35"),
            "up": Decimal("0.25"),
        },
        evidence_refs=(ev_market, ev_rumor),
        scenarios=(
            Scenario(
                name="down",
                trigger_condition="Support loss below key range",
                invalidation="Swift reclaim above range mid",
                implied_bias="bearish",
            ),
            Scenario(
                name="up",
                trigger_condition="Breakout holding above resistance",
                invalidation="Failed breakout back inside range",
                implied_bias="bullish",
            ),
        ),
        invalidation="Support recovery and easing sell pressure",
        decision=decision,
        model_version="baseline-v1",
        prompt_version=None,
        risk_policy_version="risk-v1",
        action_plan=plan,
    )


def test_forecast_valid_envelope_immutability_and_strict_replay_filtering() -> None:
    forecast = _valid_forecast(decision_kind=DecisionKind.WAIT)
    assert forecast.expires_at == _AS_OF + timedelta(hours=24)
    assert forecast.has_unverified_evidence is True

    strict = forecast.strict_replay_evidence(mode=AvailabilityMode.STRICT_OBSERVED)
    assert [ev.evidence_id for ev in strict] == ["price_snapshot_01"]

    serialized = forecast.as_dict()
    assert serialized["forecast_id"] == "EXP-1001-F1"
    assert serialized["model_version"] == "baseline-v1"
    assert serialized["action_plan"]["simulation_only"] is True
    assert serialized["decision"]["kind"] == "WAIT"

    with pytest.raises(FrozenInstanceError):
        forecast.model_version = "mutated"  # type: ignore[misc]
    with pytest.raises(TypeError):
        forecast.probabilities["up"] = Decimal("0.9")  # type: ignore[index]


def test_forecast_validates_probability_simplex_horizon_and_thresholds() -> None:
    base = _valid_forecast()
    with pytest.raises(ValidationError, match="sum to 1"):
        Forecast(
            forecast_id="EXP-1002-F1",
            as_of=base.as_of,
            market=_BTC,
            horizon=base.horizon,
            target=base.target,
            thresholds=base.thresholds,
            probabilities={"down": Decimal("0.50"), "up": Decimal("0.30")},
            evidence_refs=base.evidence_refs,
            scenarios=base.scenarios,
            invalidation=base.invalidation,
            decision=Decision("D2", "EXP-1002-F1", _AS_OF, DecisionKind.WAIT, "r", "risk-v1"),
            model_version="baseline-v1",
            risk_policy_version="risk-v1",
        )

    with pytest.raises(ValidationError, match="down_below"):
        Forecast(
            forecast_id="EXP-1002-F1",
            as_of=base.as_of,
            market=_BTC,
            horizon=base.horizon,
            target=base.target,
            thresholds={"down_below": Decimal("0.02"), "up_above": Decimal("0.01")},
            probabilities=base.probabilities,
            evidence_refs=base.evidence_refs,
            scenarios=base.scenarios,
            invalidation=base.invalidation,
            decision=Decision("D2", "EXP-1002-F1", _AS_OF, DecisionKind.WAIT, "r", "risk-v1"),
            model_version="baseline-v1",
            risk_policy_version="risk-v1",
        )

    with pytest.raises(ValidationError, match="positive timedelta"):
        Forecast(
            forecast_id="EXP-1002-F1",
            as_of=base.as_of,
            market=_BTC,
            horizon=timedelta(0),
            target=base.target,
            thresholds=base.thresholds,
            probabilities=base.probabilities,
            evidence_refs=base.evidence_refs,
            scenarios=base.scenarios,
            invalidation=base.invalidation,
            decision=Decision("D2", "EXP-1002-F1", _AS_OF, DecisionKind.WAIT, "r", "risk-v1"),
            model_version="baseline-v1",
            risk_policy_version="risk-v1",
        )


def test_forecast_rejects_future_evidence_invalid_wait_and_live_execution_plan() -> None:
    base = _valid_forecast()
    future_ev = Evidence(
        evidence_id="future_leak",
        kind=EvidenceKind.VERIFIED_PUBLIC_FACT,
        source="https://example.invalid/news",
        summary="Published after as_of",
        available_at=_AS_OF + timedelta(minutes=1),
    )
    with pytest.raises(ValidationError, match="future available_at"):
        Forecast(
            forecast_id="EXP-1003-F1",
            as_of=_AS_OF,
            market=_BTC,
            horizon=timedelta(hours=24),
            target="return_class",
            thresholds=base.thresholds,
            probabilities=base.probabilities,
            evidence_refs=(future_ev,),
            scenarios=base.scenarios,
            invalidation="invalidation",
            decision=Decision("D3", "EXP-1003-F1", _AS_OF, DecisionKind.WAIT, "r", "risk-v1"),
            model_version="baseline-v1",
            risk_policy_version="risk-v1",
        )

    with pytest.raises(ValidationError, match="zero target_weight"):
        Decision("D4", "EXP-1", _AS_OF, DecisionKind.WAIT, "bad", "risk-v1", target_weight=Decimal("0.2"))

    with pytest.raises(ValidationError, match="cannot select a trading strategy"):
        Decision(
            "D5",
            "EXP-1",
            _AS_OF,
            DecisionKind.NO_TRADE,
            "bad",
            "risk-v1",
            selected_strategy_id="sma_cross",
        )

    valid_sel = Decision(
        "D6",
        "EXP-1",
        _AS_OF,
        DecisionKind.SELECT_STRATEGY,
        "aligned",
        "risk-v1",
        selected_strategy_id="sma_cross",
        target_weight=Decimal("0.4"),
    )
    with pytest.raises(ValidationError, match="simulation_only"):
        ActionPlan(
            plan_id="P6",
            forecast_id="EXP-1",
            decision=valid_sel,
            market=_BTC,
            timeframe=_TF,
            entry_trigger="trigger",
            invalidation_condition="inv",
            max_target_weight=Decimal("0.4"),
            recommended_strategy_id="sma_cross",
            simulation_only=False,
        )
