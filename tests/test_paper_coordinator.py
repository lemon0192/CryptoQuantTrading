"""Tests for P7-E AIStrategyCoordinator: approved strategies, WAIT handling, and provenance."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.forecasts import DecisionKind
from cryptoquanttrading.core.paper import (
    AIStrategyCoordinator,
    ApprovedStrategyCatalog,
    CoordinatorMode,
    ObservationGate,
)
from cryptoquanttrading.core.research import (
    AnalystOutcomeStatus,
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
    MockContextAnalyst,
)
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import StrategyError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 8, 1, 0, tzinfo=UTC)


def _candles() -> list[Candle]:
    items: list[Candle] = []
    for i, close in enumerate(["100", "105", "110"]):
        t = _T0 + timedelta(hours=i)
        c = Decimal(close)
        items.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=t,
                open=c - Decimal("1"),
                high=c + Decimal("2"),
                low=c - Decimal("2"),
                close=c,
                volume=Decimal("20"),
                available_at=t + timedelta(hours=1),
            )
        )
    return items


def test_approved_catalog_blocks_unregistered_strategies() -> None:
    with pytest.raises(StrategyError, match="unknown strategy"):
        ApprovedStrategyCatalog.from_registered_ids(("buy_and_hold", "rogue_ai_bot"))


def test_coordinator_rule_only_works_without_ai_and_records_versions() -> None:
    gate = ObservationGate(
        _candles(),
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    catalog = ApprovedStrategyCatalog.from_registered_ids(
        ("buy_and_hold", "sma_cross"),
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    coord = AIStrategyCoordinator(
        catalog,
        mode=CoordinatorMode.RULE_ONLY,
        default_rule_strategy_id="buy_and_hold",
        max_proposed_weight=Decimal("0.60"),
    )
    view = gate.advance_next()
    proposal = coord.propose(view, cycle_id="c-0")

    assert proposal.decision_kind is DecisionKind.SELECT_STRATEGY
    assert proposal.selected_strategy_id == "buy_and_hold"
    assert proposal.proposed_weight == Decimal("0.60")
    assert proposal.model_version.startswith("rule-only:buy_and_hold@")
    assert len(proposal.input_snapshot_digest) == 64
    assert proposal.requires_risk_gate is True


def test_coordinator_hybrid_blends_ai_selection_with_approved_strategy_and_allows_wait() -> None:
    candles = _candles()
    ledger = EvidenceLedger(
        [
            EvidenceRecord(
                evidence_id="fact-0",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="bybit_snapshot",
                snapshot_id="snap-h1",
                published_at=candles[0].close_time,
                observed_at=candles[0].close_time,
                summary="Constructive market breadth.",
            )
        ]
    )
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        evidence_ledger=ledger,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    catalog = ApprovedStrategyCatalog(
        {
            "buy_and_hold": BuyAndHoldStrategy(
                max_weight=Decimal("0.50"),
                availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
            ),
        }
    )

    ai_select = {
        "summary": "Momentum favors buy_and_hold.",
        "probabilities": {"up": "0.60", "flat": "0.25", "down": "0.15"},
        "scenarios": {
            "bull": {"name": "bull", "trigger_condition": "Breaks high", "invalidation": "Break low"},
            "bear": {"name": "bear", "trigger_condition": "Loss of support", "invalidation": "Reclaim"},
            "sideways": {"name": "sideways", "trigger_condition": "Range", "invalidation": "Breakout"},
        },
        "cited_evidence_ids": ["fact-0"],
        "invalidation": "Trend breakdown",
        "decision_kind": "SELECT_STRATEGY",
        "selected_strategy_id": "buy_and_hold",
        "target_weight": "0.65",
        "entry_trigger": "Next open",
        "model_version": "qwen2.5:local",
        "prompt_version": "coord-v1",
    }
    coord = AIStrategyCoordinator(
        catalog,
        analyst=MockContextAnalyst(ai_select),
        mode=CoordinatorMode.HYBRID,
        max_proposed_weight=Decimal("0.70"),
    )
    view0 = gate.advance_next()
    prop0 = coord.propose(view0, cycle_id="hyb-0")
    assert prop0.analyst_status is AnalystOutcomeStatus.ACCEPTED
    assert prop0.decision_kind is DecisionKind.SELECT_STRATEGY
    assert prop0.selected_strategy_id == "buy_and_hold"
    # Hybrid bounds AI's 0.65 by BuyAndHoldStrategy max_weight=0.50 -> 0.50
    assert prop0.proposed_weight == Decimal("0.50")
    assert prop0.model_version == "qwen2.5:local"
    assert prop0.prompt_version == "coord-v1"

    # Explicit AI WAIT allows staying out of the market
    ai_wait = dict(ai_select)
    ai_wait["decision_kind"] = "WAIT"
    ai_wait["selected_strategy_id"] = None
    ai_wait["target_weight"] = "0"
    coord_wait = AIStrategyCoordinator(
        catalog,
        analyst=MockContextAnalyst(ai_wait),
        mode=CoordinatorMode.HYBRID,
    )
    prop1 = coord_wait.propose(gate.advance_next(), cycle_id="hyb-1")
    assert prop1.decision_kind is DecisionKind.WAIT
    assert prop1.proposed_weight == Decimal("0")

    # Oversized target_weight > max_proposed_weight abstains via policy gate
    ai_oversized = dict(ai_select)
    ai_oversized["target_weight"] = "0.90"
    coord_over = AIStrategyCoordinator(
        catalog,
        analyst=MockContextAnalyst(ai_oversized),
        mode=CoordinatorMode.HYBRID,
        max_proposed_weight=Decimal("0.70"),
    )
    prop2 = coord_over.propose(gate.advance_next(), cycle_id="hyb-2")
    assert prop2.analyst_status is AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR
    assert prop2.decision_kind is DecisionKind.WAIT
    assert prop2.proposed_weight == Decimal("0")
