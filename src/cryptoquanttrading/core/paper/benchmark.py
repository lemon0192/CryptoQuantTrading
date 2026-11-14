"""Controlled 3-arm Paper/Replay benchmark measuring marginal AI contribution (P7-G)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.analytics import PerformanceReport
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.forecasts import DecisionKind
from cryptoquanttrading.core.paper.coordinator import (
    AIStrategyCoordinator,
    ApprovedStrategyCatalog,
    CoordinatorMode,
)
from cryptoquanttrading.core.paper.gate import ObservationGate
from cryptoquanttrading.core.paper.risk_gate import PortfolioRiskState, RiskGate, RiskPolicyConfig
from cryptoquanttrading.core.paper.wallet_runner import PaperAccountConfig, PaperExecutionSession
from cryptoquanttrading.core.research.analyst import AIContextAnalyst
from cryptoquanttrading.core.research.evidence import EvidenceLedger
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")


class DataOriginTrustTier(StrEnum):
    """Explicit epistemic weighting between historical replay and forward live collection."""

    HISTORICAL_REPLAY = "historical_replay_prior_knowledge_risk"
    FORWARD_LIVE_PAPER = "forward_real_time_higher_trust"


@dataclass(frozen=True, slots=True)
class BenchmarkArmSummary:
    """Evaluated outcome for one benchmark arm sharing identical market data, costs & risk."""

    arm_id: str
    mode_description: str
    performance: PerformanceReport
    final_equity: Decimal
    net_pnl: Decimal
    total_return_pct: Decimal
    total_fees: Decimal
    completed_trades_count: int
    fill_count: int
    wait_cycles: int
    total_cycles: int
    risk_rejections: int
    risk_capped_count: int
    excess_pnl_vs_rule: Decimal
    excess_pnl_vs_ai_disabled: Decimal

    def as_dict(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "mode_description": self.mode_description,
            "final_equity": str(self.final_equity),
            "net_pnl": str(self.net_pnl),
            "total_return_pct": str(self.total_return_pct),
            "total_fees": str(self.total_fees),
            "completed_trades_count": self.completed_trades_count,
            "fill_count": self.fill_count,
            "wait_cycles": self.wait_cycles,
            "total_cycles": self.total_cycles,
            "risk_rejections": self.risk_rejections,
            "risk_capped_count": self.risk_capped_count,
            "excess_pnl_vs_rule": str(self.excess_pnl_vs_rule),
            "excess_pnl_vs_ai_disabled": str(self.excess_pnl_vs_ai_disabled),
            "performance": self.performance.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class ControlledReplayBenchmarkReport:
    """Simultaneous Rule vs AI-Disabled vs AI comparison under identical information & fees."""

    benchmark_id: str
    market: Market
    timeframe: Timeframe
    initial_cash: Decimal
    execution_rule: ExecutionRule
    policy_version: str
    availability_mode: AvailabilityMode
    data_trust_tier: DataOriginTrustTier
    prior_knowledge_warning: str | None
    arms: tuple[BenchmarkArmSummary, ...]
    ai_value_add_over_rule: Decimal
    ai_value_add_over_control: Decimal
    shared_conditions_verified: bool = True

    def arm(self, arm_id: str) -> BenchmarkArmSummary:
        for item in self.arms:
            if item.arm_id == arm_id:
                return item
        raise ValidationError(f"unknown benchmark arm_id: {arm_id}")

    def as_dict(self) -> dict[str, object]:
        return {
            "benchmark_id": self.benchmark_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "initial_cash": str(self.initial_cash),
            "execution_rule": self.execution_rule.as_dict(),
            "policy_version": self.policy_version,
            "availability_mode": self.availability_mode.value,
            "data_trust_tier": self.data_trust_tier.value,
            "prior_knowledge_warning": self.prior_knowledge_warning,
            "ai_value_add_over_rule": str(self.ai_value_add_over_rule),
            "ai_value_add_over_control": str(self.ai_value_add_over_control),
            "shared_conditions_verified": self.shared_conditions_verified,
            "arms": [a.as_dict() for a in self.arms],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)


@dataclass(slots=True)
class _ArmRuntime:
    arm_id: str
    description: str
    coordinator: AIStrategyCoordinator
    risk_gate: RiskGate
    paper: PaperExecutionSession
    peak_equity: Decimal
    daily_start_equity: Decimal
    current_day: date
    wait_cycles: int = 0
    total_cycles: int = 0
    risk_rejections: int = 0
    risk_capped_count: int = 0


def run_controlled_replay_comparison(
    candles: Sequence[Candle],
    *,
    market: Market,
    timeframe: Timeframe,
    catalog: ApprovedStrategyCatalog,
    rule_strategy_id: str,
    analyst: AIContextAnalyst | None = None,
    ai_mode: CoordinatorMode = CoordinatorMode.HYBRID,
    control_strategy_id: str | None = None,
    evidence_ledger: EvidenceLedger | None = None,
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    risk_policy: RiskPolicyConfig | None = None,
    availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    data_trust_tier: DataOriginTrustTier = DataOriginTrustTier.HISTORICAL_REPLAY,
    benchmark_id: str = "controlled-replay-bench",
) -> ControlledReplayBenchmarkReport:
    """Evaluate Rule Baseline, AI-Disabled Control, and AI Coordinator in lockstep."""
    if ai_mode is CoordinatorMode.RULE_ONLY:
        raise ValidationError("ai_mode for AI arm cannot be CoordinatorMode.RULE_ONLY")

    rule = execution_rule if execution_rule is not None else ExecutionRule()
    policy = risk_policy if risk_policy is not None else RiskPolicyConfig()
    ctrl_strat = control_strategy_id if control_strategy_id is not None else rule_strategy_id
    # Validate requested strategies exist in approved catalog
    catalog.get(rule_strategy_id)
    catalog.get(ctrl_strat)

    gate = ObservationGate(
        candles,
        market=market,
        timeframe=timeframe,
        evidence_ledger=evidence_ledger,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_at_by_open_time,
    )
    opened_at = sorted(candles, key=lambda c: c.open_time)[0].open_time
    start_day = opened_at.date()

    def _make_arm(
        arm_id: str,
        description: str,
        coord: AIStrategyCoordinator,
    ) -> _ArmRuntime:
        cfg = PaperAccountConfig(
            account_id=f"{benchmark_id}:{arm_id}",
            market=market,
            timeframe=timeframe,
            initial_cash=initial_cash,
            execution_rule=rule,
            availability_mode=availability_mode,
        )
        return _ArmRuntime(
            arm_id=arm_id,
            description=description,
            coordinator=coord,
            risk_gate=RiskGate(policy),
            paper=PaperExecutionSession(cfg, opened_at=opened_at),
            peak_equity=initial_cash,
            daily_start_equity=initial_cash,
            current_day=start_day,
        )

    prior_risk = data_trust_tier is DataOriginTrustTier.HISTORICAL_REPLAY
    arm_rule = _make_arm(
        "rule_baseline",
        f"Pure rule strategy ({rule_strategy_id})",
        AIStrategyCoordinator(
            catalog,
            mode=CoordinatorMode.RULE_ONLY,
            default_rule_strategy_id=rule_strategy_id,
            policy_version=policy.policy_version,
            prior_knowledge_risk_flagged=prior_risk,
        ),
    )
    arm_ctrl = _make_arm(
        "ai_disabled_control",
        f"Coordinator control with AI disabled ({ctrl_strat})",
        AIStrategyCoordinator(
            catalog,
            mode=CoordinatorMode.RULE_ONLY,
            default_rule_strategy_id=ctrl_strat,
            policy_version=policy.policy_version,
            prior_knowledge_risk_flagged=prior_risk,
        ),
    )
    arm_ai = _make_arm(
        "ai_coordinator",
        f"AI coordinator ({ai_mode.value})",
        AIStrategyCoordinator(
            catalog,
            analyst=analyst,
            mode=ai_mode,
            default_rule_strategy_id=rule_strategy_id,
            policy_version=policy.policy_version,
            prior_knowledge_risk_flagged=prior_risk,
        ),
    )

    arms = (arm_rule, arm_ctrl, arm_ai)
    while gate.has_next:
        view = gate.advance_next()
        bar = view.latest_bar
        if bar is None or not view.current_bar_observed:
            continue
        obs_t = (
            observed_at_by_open_time.get(bar.open_time)
            if observed_at_by_open_time is not None
            else None
        )
        bar_day = view.as_of.date()

        for arm in arms:
            mark_eq = arm.paper.current_equity(bar.close)
            if mark_eq > arm.peak_equity:
                arm.peak_equity = mark_eq
            if bar_day > arm.current_day:
                arm.current_day = bar_day
                arm.daily_start_equity = mark_eq

            cur_pos_val = arm.paper.position.quantity * bar.close
            cur_weight = cur_pos_val / mark_eq if mark_eq > _ZERO else _ZERO
            state = PortfolioRiskState(
                as_of=view.as_of,
                equity=mark_eq,
                peak_equity=arm.peak_equity,
                daily_start_equity=arm.daily_start_equity,
                cash=arm.paper.cash,
                current_position_weight=cur_weight,
                latest_data_at=bar.close_time,
            )
            proposal = arm.coordinator.propose(
                view,
                cycle_id=f"{arm.arm_id}-{view.step_index}",
            )
            verdict = arm.risk_gate.evaluate(proposal, state)

            arm.total_cycles += 1
            if verdict.blocked:
                arm.risk_rejections += 1
            elif verdict.status.value == "capped":
                arm.risk_capped_count += 1
            if verdict.approved_weight == _ZERO or proposal.decision_kind in (
                DecisionKind.WAIT,
                DecisionKind.NO_TRADE,
            ):
                arm.wait_cycles += 1

            arm.paper.step_bar(
                bar,
                target_weight=verdict.approved_weight,
                strategy_id=verdict.approved_strategy_id or f"{arm.arm_id}_wait",
                reason="; ".join(verdict.reasons),
                observed_at=obs_t,
            )

    raw_results = [
        (arm, arm.paper.build_result(), arm.paper.build_performance_report())
        for arm in arms
    ]
    rule_pnl = raw_results[0][1].net_pnl
    ctrl_pnl = raw_results[1][1].net_pnl
    ai_pnl = raw_results[2][1].net_pnl

    summaries: list[BenchmarkArmSummary] = []
    for arm, bt_res, perf in raw_results:
        ret_pct = (
            (bt_res.net_pnl / initial_cash) * _HUNDRED
            if initial_cash > _ZERO
            else _ZERO
        )
        summaries.append(
            BenchmarkArmSummary(
                arm_id=arm.arm_id,
                mode_description=arm.description,
                performance=perf,
                final_equity=bt_res.final_equity,
                net_pnl=bt_res.net_pnl,
                total_return_pct=ret_pct,
                total_fees=bt_res.total_fees,
                completed_trades_count=len(bt_res.completed_trades),
                fill_count=len(bt_res.fills),
                wait_cycles=arm.wait_cycles,
                total_cycles=arm.total_cycles,
                risk_rejections=arm.risk_rejections,
                risk_capped_count=arm.risk_capped_count,
                excess_pnl_vs_rule=bt_res.net_pnl - rule_pnl,
                excess_pnl_vs_ai_disabled=bt_res.net_pnl - ctrl_pnl,
            )
        )

    warning = (
        "Historical replay carries pretraining prior-knowledge risk for AI models; "
        "real-time forward paper results carry higher epistemic trust."
        if prior_risk
        else None
    )
    return ControlledReplayBenchmarkReport(
        benchmark_id=benchmark_id,
        market=market,
        timeframe=timeframe,
        initial_cash=initial_cash,
        execution_rule=rule,
        policy_version=policy.policy_version,
        availability_mode=availability_mode,
        data_trust_tier=data_trust_tier,
        prior_knowledge_warning=warning,
        arms=tuple(summaries),
        ai_value_add_over_rule=ai_pnl - rule_pnl,
        ai_value_add_over_control=ai_pnl - ctrl_pnl,
    )
