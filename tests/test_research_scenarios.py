"""Tests for P6-F ScenarioPlanner bull/bear/sideways branches and immutable forecast revisions."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.forecasts import DecisionKind, Scenario
from cryptoquanttrading.core.research import (
    EvidenceLedger,
    EvidenceRecord,
    ForecastRevisionLog,
    LedgerClaimCategory,
    ScenarioPlanner,
    ScenarioTriad,
)
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import SimulationError, ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_T0 = datetime(2026, 1, 10, 0, tzinfo=UTC)


def _triad() -> ScenarioTriad:
    return ScenarioTriad(
        bull=Scenario("bull", "Close breaks above 95k with volume", "Drop back below 92k", "bullish"),
        bear=Scenario("bear", "Break below 90k support", "Reclaim 92.5k close", "bearish"),
        sideways=Scenario("sideways", "Range bound between 90k and 95k", "Clean breakout outside range", "neutral"),
    )


def _ledger() -> EvidenceLedger:
    return EvidenceLedger([
        EvidenceRecord(
            evidence_id="ev-snap-1",
            category=LedgerClaimCategory.VERIFIED_FACT,
            source_name="bybit_snapshot",
            snapshot_id="snap_001",
            published_at=_T0,
            observed_at=_T0,
            summary="Close settled at 92000",
        ),
        EvidenceRecord(
            evidence_id="ev-rumor-1",
            category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
            source_name="chat",
            source_url="https://example.invalid/rumor",
            published_at=_T0,
            observed_at=_T0,
            summary="Unverified rumor",
        ),
    ])


def test_scenario_planner_locks_initial_thesis_and_tracks_post_outcome_revision() -> None:
    ledger = _ledger()
    rev_log = ForecastRevisionLog()

    fc1 = ScenarioPlanner.build_forecast(
        forecast_id="FC-100",
        as_of=_T0,
        market=_BTC,
        timeframe=Timeframe.HOUR_1,
        horizon=timedelta(hours=24),
        triad=_triad(),
        probabilities={"down": Decimal("0.25"), "flat": Decimal("0.35"), "up": Decimal("0.40")},
        thresholds={"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")},
        evidence_ledger=ledger,
        cited_evidence_ids=["ev-snap-1"],
        invalidation="Close below 90k invalidates bullish bias",
        decision_kind=DecisionKind.SELECT_STRATEGY,
        selected_strategy_id="sma_cross",
        target_weight=Decimal("0.5"),
        rationale="Trend above slow SMA with verified support",
        model_version="rules-v1",
        risk_policy_version="risk-v1",
        revision_log=rev_log,
    )

    assert len(fc1.scenarios) == 3
    assert [s.name for s in fc1.scenarios] == ["bull", "bear", "sideways"]
    assert fc1.revision == 1
    assert fc1.action_plan is not None and fc1.action_plan.simulation_only is True

    init_entry = rev_log.initial_revision("FC-100")
    assert init_entry.revised_after_expiry is False

    # Cannot overwrite revision 1 directly!
    with pytest.raises(SimulationError, match="already locked"):
        rev_log.lock_initial(fc1)

    # Post-outcome update MUST create revision 2 cleanly and flag `revised_after_expiry=True`.
    fc2 = ScenarioPlanner.create_revision(
        fc1,
        revised_at=_T0 + timedelta(hours=30),
        reason="post-expiry regime reassessment to WAIT",
        probabilities={"down": Decimal("0.45"), "flat": Decimal("0.40"), "up": Decimal("0.15")},
        decision_kind=DecisionKind.WAIT,
        revision_log=rev_log,
    )
    assert fc2.revision == 2
    assert fc2.decision.kind is DecisionKind.WAIT
    assert fc2.decision.target_weight == Decimal("0")

    revs = rev_log.revisions("FC-100")
    assert len(revs) == 2
    assert revs[0].forecast.probabilities["up"] == Decimal("0.40")
    assert revs[0].revised_after_expiry is False
    assert revs[1].previous_digest == revs[0].content_digest
    assert revs[1].revised_after_expiry is True
    assert json.loads(rev_log.to_json())["FC-100"][1]["revision"] == 2


def test_scenario_planner_blocks_unverified_rumors_and_incomplete_triads() -> None:
    ledger = _ledger()
    with pytest.raises(SimulationError, match="strict replay blocked"):
        ScenarioPlanner.build_forecast(
            forecast_id="FC-RUMOR",
            as_of=_T0,
            market=_BTC,
            timeframe=Timeframe.HOUR_1,
            horizon=timedelta(hours=24),
            triad=_triad(),
            probabilities={"down": Decimal("0.3"), "flat": Decimal("0.4"), "up": Decimal("0.3")},
            thresholds={"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")},
            evidence_ledger=ledger,
            cited_evidence_ids=["ev-rumor-1"],
            invalidation="none",
            decision_kind=DecisionKind.WAIT,
            rationale="cannot use rumor",
            model_version="rules-v1",
            risk_policy_version="risk-v1",
        )

    with pytest.raises(ValidationError, match="must be 'sideways'"):
        ScenarioTriad(
            bull=Scenario("bull", "a", "b"),
            bear=Scenario("bear", "a", "b"),
            sideways=Scenario("bull", "wrong name", "b"),
        )
