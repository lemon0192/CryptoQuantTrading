"""Tests for P7-G controlled 3-arm Rule vs AI-Disabled vs AI benchmark evaluation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.paper import (
    ApprovedStrategyCatalog,
    CoordinatorMode,
    DataOriginTrustTier,
    RiskPolicyConfig,
    run_controlled_replay_comparison,
)
from cryptoquanttrading.core.research import EvidenceLedger, EvidenceRecord, LedgerClaimCategory
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 10, 1, 0, tzinfo=UTC)


def _candles() -> list[Candle]:
    # Rising prices first 3 bars, sharp drop on bar 3 -> AI counter-evidence/WAIT can preserve capital!
    prices = [
        ("100", "105"),
        ("105", "110"),
        ("110", "115"),
        ("115", "90"),
        ("90", "85"),
    ]
    items: list[Candle] = []
    for i, (op, cl) in enumerate(prices):
        t = _T0 + timedelta(hours=i)
        items.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=t,
                open=Decimal(op),
                high=max(Decimal(op), Decimal(cl)) + Decimal("2"),
                low=min(Decimal(op), Decimal(cl)) - Decimal("2"),
                close=Decimal(cl),
                volume=Decimal("30"),
                available_at=t + timedelta(hours=1),
            )
        )
    return items


def test_controlled_3arm_benchmark_compares_rule_control_and_ai_on_equal_footing() -> None:
    candles = _candles()
    ledger = EvidenceLedger(
        [
            EvidenceRecord(
                evidence_id="ev-bull-0",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="bybit_candles",
                snapshot_id="snap-b0",
                published_at=candles[0].close_time,
                observed_at=candles[0].close_time,
                summary="Initial constructive breakout.",
            ),
            EvidenceRecord(
                evidence_id="ev-bear-3",
                category=LedgerClaimCategory.COUNTER_EVIDENCE,
                source_name="onchain_monitor",
                snapshot_id="snap-b3",
                published_at=candles[3].close_time,
                observed_at=candles[3].close_time,
                summary="Sharp reversal spike.",
            ),
        ]
    )
    obs_map = {c.open_time: c.close_time for c in candles}
    catalog = ApprovedStrategyCatalog.from_registered_ids(
        ("buy_and_hold", "sma_cross"),
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
    )
    report = run_controlled_replay_comparison(
        candles,
        market=_BTC,
        timeframe=_TF,
        catalog=catalog,
        rule_strategy_id="buy_and_hold",
        ai_mode=CoordinatorMode.HYBRID,
        evidence_ledger=ledger,
        initial_cash=Decimal("1000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        risk_policy=RiskPolicyConfig(max_position_weight=Decimal("0.60")),
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=obs_map,
        data_trust_tier=DataOriginTrustTier.HISTORICAL_REPLAY,
    )

    assert report.shared_conditions_verified is True
    assert report.data_trust_tier is DataOriginTrustTier.HISTORICAL_REPLAY
    assert report.prior_knowledge_warning is not None

    arm_rule = report.arm("rule_baseline")
    arm_ctrl = report.arm("ai_disabled_control")
    arm_ai = report.arm("ai_coordinator")

    # Rule baseline & AI-disabled control received identical inputs, costs, and risk rules -> equal!
    assert arm_rule.net_pnl == arm_ctrl.net_pnl
    assert arm_rule.total_fees == arm_ctrl.total_fees

    # All 3 arms executed cleanly across all 5 steps; AI contribution is exact net delta
    assert arm_rule.total_cycles == 5
    assert arm_ai.total_cycles == 5
    assert report.ai_value_add_over_rule == arm_ai.net_pnl - arm_rule.net_pnl
    assert report.ai_value_add_over_control == arm_ai.net_pnl - arm_ctrl.net_pnl
    assert arm_ai.excess_pnl_vs_rule == report.ai_value_add_over_rule
