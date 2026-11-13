"""Tests for P6-H isolated AI strategy candidate generation and manual approval gates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.research import (
    HypothesisRegistry,
    HypothesisStatus,
    InMemoryExperimentLedger,
    StrategyCandidateProposal,
)
from cryptoquanttrading.core.strategies import default_strategy_registry
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import SimulationError, StrategyError, ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 3, 1, 0, tzinfo=UTC)


def _candles(count: int = 30) -> list[Candle]:
    items: list[Candle] = []
    for i in range(count):
        t = _T0 + timedelta(hours=i)
        px = Decimal("100") + Decimal(i)
        items.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=t,
                open=px,
                high=px + Decimal("2"),
                low=px - Decimal("1"),
                close=px + Decimal("1"),
                volume=Decimal("50"),
                available_at=t + timedelta(hours=1),
            )
        )
    return items


def _sample_proposal(proposal_id: str = "hyp-sma-001") -> StrategyCandidateProposal:
    return StrategyCandidateProposal(
        proposal_id=proposal_id,
        hypothesis_title="Faster SMA crossover sensitivity test",
        rationale="AI hypothesizes 3/8 window responds quicker in trending crypto sessions.",
        proposed_by="ai-research-proposer",
        proposed_at=_T0 + timedelta(hours=1),
        base_strategy_id="sma_cross",
        parameters={"fast_period": 3, "slow_period": 8},
        max_weight=Decimal("0.40"),
        model_version="local-qwen-v1",
        prompt_version="hypothesis-v1",
    )


def test_ai_proposal_blocks_arbitrary_code_auto_live_and_auto_mutation() -> None:
    with pytest.raises(SimulationError, match="auto_live_execution_allowed"):
        StrategyCandidateProposal(
            proposal_id="bad-live",
            hypothesis_title="Auto live",
            rationale="unsafe",
            proposed_by="ai-proposer",
            proposed_at=_T0,
            base_strategy_id="sma_cross",
            parameters={"fast_period": 3, "slow_period": 8},
            auto_live_execution_allowed=True,
        )

    with pytest.raises(SimulationError, match="auto_code_mutation_allowed"):
        StrategyCandidateProposal(
            proposal_id="bad-code-mut",
            hypothesis_title="Self rewrite",
            rationale="unsafe",
            proposed_by="ai-proposer",
            proposed_at=_T0,
            base_strategy_id="sma_cross",
            parameters={"fast_period": 3, "slow_period": 8},
            auto_code_mutation_allowed=True,
        )

    with pytest.raises(SimulationError, match="code_payload"):
        StrategyCandidateProposal(
            proposal_id="bad-code-payload",
            hypothesis_title="Inline python",
            rationale="unsafe",
            proposed_by="ai-proposer",
            proposed_at=_T0,
            base_strategy_id="sma_cross",
            parameters={"fast_period": 3, "slow_period": 8},
            code_payload="def generate(c): return None",
        )

    with pytest.raises(StrategyError):
        StrategyCandidateProposal(
            proposal_id="bad-strat",
            hypothesis_title="Unknown base strategy",
            rationale="invalid",
            proposed_by="ai-proposer",
            proposed_at=_T0,
            base_strategy_id="unregistered_bot",
            parameters={},
        )

    with pytest.raises((StrategyError, ValidationError)):
        StrategyCandidateProposal(
            proposal_id="bad-param",
            hypothesis_title="Injected parameter",
            rationale="invalid",
            proposed_by="ai-proposer",
            proposed_at=_T0,
            base_strategy_id="sma_cross",
            parameters={"fast_period": "eval('1+1')", "slow_period": 8},
        )


def test_hypothesis_sandbox_isolation_and_manual_approval_gate() -> None:
    baseline_registry_ids = tuple(
        d.strategy_id for d in default_strategy_registry().list_descriptors()
    )
    registry = HypothesisRegistry()
    ledger = InMemoryExperimentLedger()

    proposal = _sample_proposal()
    submitted = registry.submit_candidate(proposal)
    assert submitted.status is HypothesisStatus.CANDIDATE
    assert submitted.live_trading_allowed is False

    # Global strategy registry remains completely untouched
    assert (
        tuple(d.strategy_id for d in default_strategy_registry().list_descriptors())
        == baseline_registry_ids
    )

    # Cannot skip sandbox evaluation or promote via AI reviewer
    with pytest.raises(SimulationError, match="sandbox evaluation"):
        registry.approve_for_research(
            proposal.proposal_id,
            reviewer_id="quant-human-1",
            reviewed_at=_T0 + timedelta(hours=2),
        )
    with pytest.raises(SimulationError, match="outside sandbox|manual human approval"):
        registry.build_strategy_for_research(proposal.proposal_id)

    candles = _candles(30)
    obs_map = {c.open_time: c.open_time + timedelta(hours=1) for c in candles}
    evaluated = registry.evaluate_in_sandbox(
        proposal.proposal_id,
        candles,
        _BTC,
        _TF,
        evaluated_at=_T0 + timedelta(hours=30),
        observed_at_by_open_time=obs_map,
        snapshot_id="snap-sandbox-1",
        ledger=ledger,
    )
    assert evaluated.status is HypothesisStatus.SANDBOX_EVALUATED
    assert evaluated.live_trading_allowed is False
    assert evaluated.sandbox_experiment is not None
    assert len(ledger.list_records()) == 1

    # AI / automated reviewer cannot self-approve
    with pytest.raises(SimulationError, match="manual human"):
        registry.approve_for_research(
            proposal.proposal_id,
            reviewer_id="ai-reviewer",
            reviewed_at=_T0 + timedelta(hours=31),
        )
    with pytest.raises(SimulationError, match="manual human"):
        registry.approve_for_research(
            proposal.proposal_id,
            reviewer_id="quant-lead",
            reviewed_at=_T0 + timedelta(hours=31),
            reviewer_is_human=False,
        )

    approved = registry.approve_for_research(
        proposal.proposal_id,
        reviewer_id="quant-human-lead",
        reviewed_at=_T0 + timedelta(hours=31),
        note="Verified monotonic trend response in sandbox",
    )
    assert approved.status is HypothesisStatus.MANUALLY_APPROVED_FOR_RESEARCH
    assert approved.live_trading_allowed is False
    assert approved.reviewed_by == "quant-human-lead"

    strategy = registry.build_strategy_for_research(proposal.proposal_id)
    assert strategy.config.strategy_id == "sma_cross"
    assert strategy.config.parameters["fast_period"] == 3

    # Live execution remains permanently blocked even after manual research approval
    with pytest.raises(SimulationError, match="simulation-only"):
        registry.authorize_live_execution(proposal.proposal_id)


def test_rejected_proposal_cannot_evaluate_or_build() -> None:
    registry = HypothesisRegistry()
    proposal = _sample_proposal("hyp-reject-1")
    registry.submit_candidate(proposal)
    rejected = registry.reject(
        proposal.proposal_id,
        reviewer_id="quant-human-lead",
        reviewed_at=_T0 + timedelta(hours=2),
        reason="Excessive turnover parameter hypothesis",
    )
    assert rejected.status is HypothesisStatus.REJECTED
    with pytest.raises(SimulationError, match="rejected"):
        registry.evaluate_in_sandbox(
            proposal.proposal_id,
            _candles(20),
            _BTC,
            _TF,
            evaluated_at=_T0 + timedelta(hours=20),
        )
    with pytest.raises(SimulationError, match="manual human approval"):
        registry.build_strategy_for_research(proposal.proposal_id)
