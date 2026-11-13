"""Tests for P9-F unified IS/OOS, baseline, Forward Paper, and cost-adjusted AI report."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from cryptoquanttrading.core.analytics import MetricStatus
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.paper import (
    ApprovedStrategyCatalog,
    CoordinatorMode,
    DataOriginTrustTier,
    UnifiedEvaluationReport,
    build_unified_evaluation_report,
)
from cryptoquanttrading.core.research import (
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
    RuleBasedContextAnalyst,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.release.integrity_audit import build_deterministic_candles


def test_p9f_unified_evaluation_oos_costs_and_honest_na_forward_split() -> None:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    candles = build_deterministic_candles(symbol="BTCUSDT", timeframe=tf, count=72, start=t0)

    catalog = ApprovedStrategyCatalog.from_registered_ids(
        ("sma_cross", "buy_and_hold"),
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    ledger = EvidenceLedger(
        (
            EvidenceRecord(
                evidence_id="p9f-fact-1",
                category=LedgerClaimCategory.VERIFIED_FACT,
                summary="Verified hourly market data snapshot",
                source_name="snapshot",
                snapshot_id="p9f-snap",
                published_at=t0,
                observed_at=t0,
            ),
        )
    )
    rule = ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5"))
    api_cost = Decimal("2.50")

    rep1 = build_unified_evaluation_report(
        candles,
        market=market,
        timeframe=tf,
        strategy_id="sma_cross",
        param_grid={"fast_period": [3, 4], "slow_period": [8, 10]},
        train_bars=24,
        oos_bars=12,
        holdout_bars=18,
        catalog=catalog,
        analyst=RuleBasedContextAnalyst(),
        ai_mode=CoordinatorMode.HYBRID,
        evidence_ledger=ledger,
        initial_cash=Decimal("10000"),
        execution_rule=rule,
        ai_api_cost_per_cycle=api_cost,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    rep2 = build_unified_evaluation_report(
        candles,
        market=market,
        timeframe=tf,
        strategy_id="sma_cross",
        param_grid={"fast_period": [3, 4], "slow_period": [8, 10]},
        train_bars=24,
        oos_bars=12,
        holdout_bars=18,
        catalog=catalog,
        analyst=RuleBasedContextAnalyst(),
        ai_mode=CoordinatorMode.HYBRID,
        evidence_ledger=ledger,
        initial_cash=Decimal("10000"),
        execution_rule=rule,
        ai_api_cost_per_cycle=api_cost,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )

    assert isinstance(rep1, UnifiedEvaluationReport)
    assert rep1.simulation_only is True
    assert rep1.report_digest == rep2.report_digest
    assert rep1.walk_forward_summary.fold_count >= 2
    assert rep1.walk_forward_summary.holdout_bar_count == 18
    assert rep1.walk_forward_summary.holdout_return.is_available

    row_ids = [r.arm_id for r in rep1.comparison_rows]
    assert row_ids == [
        "buy_and_hold",
        "rule_baseline",
        "ai_disabled_control",
        "ai_historical_replay",
        "ai_forward_live_paper",
    ]

    ai_hist = rep1.row("ai_historical_replay")
    assert ai_hist.data_trust_tier == DataOriginTrustTier.HISTORICAL_REPLAY.value
    assert ai_hist.ai_api_cost == api_cost * Decimal("18")
    assert ai_hist.net_pnl.value is not None
    assert ai_hist.all_in_net_pnl.value == ai_hist.net_pnl.value - ai_hist.ai_api_cost

    # Without forward candles, ai_forward_live_paper must stay honest N/A with explicit reason
    fwd = rep1.row("ai_forward_live_paper")
    assert fwd.data_trust_tier == DataOriginTrustTier.FORWARD_LIVE_PAPER.value
    assert fwd.all_in_net_pnl.status is MetricStatus.NA
    assert fwd.all_in_net_pnl.reason is not None and "no forward" in fwd.all_in_net_pnl.reason

    parsed = json.loads(rep1.to_json())
    assert parsed["report_digest"] == rep1.report_digest
    assert "Unified OOS & Forward Evaluation Report" in rep1.to_markdown()


def test_p9f_forward_live_paper_split_and_zero_ai_intervention_handling() -> None:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    all_candles = build_deterministic_candles(symbol="BTCUSDT", timeframe=tf, count=84, start=t0)
    hist_candles = all_candles[:64]
    fwd_candles = all_candles[64:]

    catalog = ApprovedStrategyCatalog.from_registered_ids(
        ("sma_cross", "buy_and_hold"),
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    ledger = EvidenceLedger(
        (
            EvidenceRecord(
                evidence_id="p9f-fact-fwd",
                category=LedgerClaimCategory.VERIFIED_FACT,
                summary="Verified live paper feed observation",
                source_name="live_paper_feed",
                snapshot_id="p9f-snap",
                published_at=t0,
                observed_at=t0,
            ),
        )
    )

    rep = build_unified_evaluation_report(
        hist_candles,
        market=market,
        timeframe=tf,
        strategy_id="sma_cross",
        param_grid={"fast_period": [3], "slow_period": [8]},
        train_bars=24,
        oos_bars=12,
        holdout_bars=14,
        catalog=catalog,
        analyst=RuleBasedContextAnalyst(),
        ai_mode=CoordinatorMode.HYBRID,
        evidence_ledger=ledger,
        forward_candles=fwd_candles,
        forward_evidence_ledger=ledger,
        min_forward_bars=10,
        ai_api_cost_per_cycle=Decimal("1.00"),
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )

    fwd_row = rep.row("ai_forward_live_paper")
    assert fwd_row.data_trust_tier == DataOriginTrustTier.FORWARD_LIVE_PAPER.value
    assert fwd_row.sample_bars == len(fwd_candles)
    assert fwd_row.all_in_net_pnl.status is MetricStatus.CALCULATED
    assert fwd_row.ai_api_cost == Decimal("1.00") * Decimal(len(fwd_candles))

    with pytest.raises(ValidationError):
        build_unified_evaluation_report(
            hist_candles,
            market=market,
            timeframe=tf,
            strategy_id="sma_cross",
            param_grid={"fast_period": [3], "slow_period": [8]},
            train_bars=24,
            oos_bars=12,
            holdout_bars=2,
            catalog=catalog,
        )
