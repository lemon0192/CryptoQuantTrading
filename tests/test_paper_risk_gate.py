"""Tests for P7-F independent RiskGate limits, freshness/rumor blocks, and anti-bypass."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.forecasts import DecisionKind
from cryptoquanttrading.core.paper import (
    AIStrategyCoordinator,
    ApprovedStrategyCatalog,
    CoordinatorMode,
    DecisionProposal,
    ObservationGate,
    PortfolioRiskState,
    RiskGate,
    RiskPolicyConfig,
    RiskVerdictStatus,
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
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 9, 1, 0, tzinfo=UTC)


def _sample_proposal(weight: str = "0.75") -> DecisionProposal:
    c = Candle(
        market=_BTC,
        timeframe=_TF,
        open_time=_T0,
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("98"),
        close=Decimal("103"),
        volume=Decimal("15"),
        available_at=_T0 + timedelta(hours=1),
    )
    gate = ObservationGate(
        [c],
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    cat = ApprovedStrategyCatalog.from_registered_ids(
        ("buy_and_hold",),
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        max_weight=Decimal(weight),
    )
    coord = AIStrategyCoordinator(
        cat,
        mode=CoordinatorMode.RULE_ONLY,
        policy_version="policy-v1",
        max_proposed_weight=Decimal(weight),
    )
    return coord.propose(gate.advance_next(), cycle_id="rg-0")


def test_risk_policy_blocks_ai_authorship_and_override_attempts() -> None:
    with pytest.raises(SimulationError, match="AI or automated"):
        RiskPolicyConfig(configured_by="ai-optimizer")
    with pytest.raises(SimulationError, match="ai_override_allowed"):
        RiskPolicyConfig(ai_override_allowed=True)

    gate = RiskGate(RiskPolicyConfig(max_position_weight=Decimal("0.40")))
    with pytest.raises(SimulationError, match="AI cannot clear"):
        gate.trigger_emergency_stop(reason="manual drill")
        gate.clear_emergency_stop(operator_id="ai-agent")
    gate.clear_emergency_stop(operator_id="human-operator", is_human=True)
    assert not gate.is_emergency_stop_active


def test_risk_gate_caps_position_and_rejects_drawdown_daily_loss_stale_rumor_and_stop() -> None:
    prop = _sample_proposal("0.75")
    policy = RiskPolicyConfig(
        max_position_weight=Decimal("0.40"),
        max_daily_loss_pct=Decimal("0.05"),
        max_drawdown_pct=Decimal("0.15"),
        max_data_staleness=timedelta(hours=2),
        max_unverified_rumor_weight=Decimal("0"),
    )
    rg = RiskGate(policy)

    healthy = PortfolioRiskState(
        as_of=prop.as_of,
        equity=Decimal("1000"),
        peak_equity=Decimal("1000"),
        daily_start_equity=Decimal("1000"),
        cash=Decimal("1000"),
        latest_data_at=prop.as_of,
    )
    # Caps 0.75 -> 0.40
    capped = rg.evaluate(prop, healthy)
    assert capped.status is RiskVerdictStatus.CAPPED
    assert capped.approved_weight == Decimal("0.40")
    assert not capped.blocked

    # Rejects runtime override attempt by caller/AI
    bypass = rg.evaluate(prop, healthy, requested_policy_override={"max_position_weight": "1.0"})
    assert bypass.status is RiskVerdictStatus.REJECTED_POLICY_BYPASS
    assert bypass.approved_weight == Decimal("0")

    # Rejects unverified rumor weight > policy (0)
    from dataclasses import replace

    rumor_prop = replace(prop, rumor_weight_used=Decimal("0.20"))
    rumor_verdict = rg.evaluate(rumor_prop, healthy)
    assert rumor_verdict.status is RiskVerdictStatus.REJECTED_RUMOR_WEIGHT
    assert rumor_verdict.approved_weight == Decimal("0")

    # Rejects stale market data
    stale_state = PortfolioRiskState(
        as_of=prop.as_of + timedelta(hours=3),
        equity=Decimal("1000"),
        peak_equity=Decimal("1000"),
        daily_start_equity=Decimal("1000"),
        cash=Decimal("1000"),
        latest_data_at=prop.as_of,
    )
    assert rg.evaluate(prop, stale_state).status is RiskVerdictStatus.REJECTED_STALE_DATA

    # Rejects daily loss breach (6% >= 5%)
    daily_breach = PortfolioRiskState(
        as_of=prop.as_of,
        equity=Decimal("940"),
        peak_equity=Decimal("1000"),
        daily_start_equity=Decimal("1000"),
        cash=Decimal("940"),
        latest_data_at=prop.as_of,
    )
    assert rg.evaluate(prop, daily_breach).status is RiskVerdictStatus.REJECTED_DAILY_LOSS

    # Rejects max drawdown breach (16% >= 15%)
    dd_breach = PortfolioRiskState(
        as_of=prop.as_of,
        equity=Decimal("840"),
        peak_equity=Decimal("1000"),
        daily_start_equity=Decimal("850"),
        cash=Decimal("840"),
        latest_data_at=prop.as_of,
    )
    dd_verdict = rg.evaluate(prop, dd_breach)
    assert dd_verdict.status is RiskVerdictStatus.REJECTED_DRAWDOWN
    assert dd_verdict.trigger_emergency_stop is True

    # Emergency stop blocks even valid proposals
    rg.trigger_emergency_stop(reason="manual halt")
    assert rg.evaluate(prop, healthy).status is RiskVerdictStatus.REJECTED_EMERGENCY_STOP

    # Clear stop -> WAIT proposal clears at 0 weight
    rg.clear_emergency_stop(operator_id="human-lead")
    wait_prop = replace(prop, decision_kind=DecisionKind.WAIT, proposed_weight=Decimal("0"))
    wait_verdict = rg.evaluate(wait_prop, healthy)
    assert wait_verdict.status is RiskVerdictStatus.PASS_WAIT
    assert wait_verdict.approved_weight == Decimal("0")
