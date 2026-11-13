"""Unified In-Sample/OOS, baseline, Forward Paper, and cost-adjusted AI report (P9-F)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from cryptoquanttrading.core.analytics import MetricValue, build_performance_report
from cryptoquanttrading.core.backtest import ExecutionRule, run_backtest
from cryptoquanttrading.core.paper.benchmark import (
    DataOriginTrustTier,
    run_controlled_replay_comparison,
)
from cryptoquanttrading.core.paper.coordinator import (
    ApprovedStrategyCatalog,
    CoordinatorMode,
)
from cryptoquanttrading.core.paper.risk_gate import RiskPolicyConfig
from cryptoquanttrading.core.research.analyst import AIContextAnalyst
from cryptoquanttrading.core.research.evidence import EvidenceLedger
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.core.research.validation import (
    GridSearchBudget,
    run_walk_forward_validation,
)
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy, StrategyRegistry
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class WalkForwardOosSummary:
    """In-Sample vs Dev-OOS vs Untouched Holdout walk-forward progression summary."""

    strategy_id: str
    fold_count: int
    mean_in_sample_return: MetricValue
    compounded_oos_return: MetricValue
    mean_oos_return: MetricValue
    holdout_bar_count: int
    holdout_return: MetricValue
    holdout_max_drawdown: MetricValue
    holdout_sharpe_ratio: MetricValue

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "fold_count": self.fold_count,
            "mean_in_sample_return": self.mean_in_sample_return.as_dict(),
            "compounded_oos_return": self.compounded_oos_return.as_dict(),
            "mean_oos_return": self.mean_oos_return.as_dict(),
            "holdout_bar_count": self.holdout_bar_count,
            "holdout_return": self.holdout_return.as_dict(),
            "holdout_max_drawdown": self.holdout_max_drawdown.as_dict(),
            "holdout_sharpe_ratio": self.holdout_sharpe_ratio.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class ArmComparisonRow:
    """Single row in the equal-cost, equal-data unified comparison table."""

    arm_id: str
    split_label: str
    data_trust_tier: str
    sample_bars: int
    active_interventions: int | None
    net_pnl: MetricValue
    ai_api_cost: Decimal
    all_in_net_pnl: MetricValue
    all_in_return_pct: MetricValue
    total_fees: MetricValue
    max_drawdown: MetricValue
    sharpe_ratio: MetricValue
    excess_all_in_pnl_vs_buy_hold: MetricValue
    excess_all_in_pnl_vs_rule: MetricValue
    excess_all_in_pnl_vs_ai_disabled: MetricValue
    note: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "split_label": self.split_label,
            "data_trust_tier": self.data_trust_tier,
            "sample_bars": self.sample_bars,
            "active_interventions": self.active_interventions,
            "net_pnl": self.net_pnl.as_dict(),
            "ai_api_cost": str(self.ai_api_cost),
            "all_in_net_pnl": self.all_in_net_pnl.as_dict(),
            "all_in_return_pct": self.all_in_return_pct.as_dict(),
            "total_fees": self.total_fees.as_dict(),
            "max_drawdown": self.max_drawdown.as_dict(),
            "sharpe_ratio": self.sharpe_ratio.as_dict(),
            "excess_all_in_pnl_vs_buy_hold": self.excess_all_in_pnl_vs_buy_hold.as_dict(),
            "excess_all_in_pnl_vs_rule": self.excess_all_in_pnl_vs_rule.as_dict(),
            "excess_all_in_pnl_vs_ai_disabled": self.excess_all_in_pnl_vs_ai_disabled.as_dict(),
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class UnifiedEvaluationReport:
    """Unified OOS, baseline, and Forward Paper evaluation ledger (P9-F)."""

    evaluation_id: str
    market: Market
    timeframe: Timeframe
    initial_cash: Decimal
    execution_rule: ExecutionRule
    ai_api_cost_per_cycle: Decimal
    availability_mode: AvailabilityMode
    walk_forward_summary: WalkForwardOosSummary
    comparison_rows: tuple[ArmComparisonRow, ...]
    warnings: tuple[str, ...]
    report_digest: str
    simulation_only: bool = True

    def row(self, arm_id: str) -> ArmComparisonRow:
        for item in self.comparison_rows:
            if item.arm_id == arm_id:
                return item
        raise ValidationError(f"unknown evaluation row arm_id: {arm_id}")

    def as_dict(self) -> dict[str, object]:
        return {
            "evaluation_id": self.evaluation_id,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "initial_cash": str(self.initial_cash),
            "execution_rule": self.execution_rule.as_dict(),
            "ai_api_cost_per_cycle": str(self.ai_api_cost_per_cycle),
            "availability_mode": self.availability_mode.value,
            "walk_forward_summary": self.walk_forward_summary.as_dict(),
            "comparison_rows": [r.as_dict() for r in self.comparison_rows],
            "warnings": list(self.warnings),
            "report_digest": self.report_digest,
            "simulation_only": self.simulation_only,
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)

    def to_markdown(self) -> str:
        wf = self.walk_forward_summary
        lines = [
            f"# Unified OOS & Forward Evaluation Report ({self.market.symbol} / {self.timeframe.value})",
            "",
            f"- Evaluation ID: `{self.evaluation_id}`",
            f"- Simulation Only: `{self.simulation_only}`",
            (
                f"- Cost Basis: Fee `{self.execution_rule.fee_bps} bps`, "
                f"Slippage `{self.execution_rule.slippage_bps} bps`, "
                f"AI API `{self.ai_api_cost_per_cycle}/cycle`"
            ),
            (
                f"- Walk-Forward (`{wf.strategy_id}`, folds=`{wf.fold_count}`): "
                f"Mean IS=`{wf.mean_in_sample_return.display}`, "
                f"Compounded OOS=`{wf.compounded_oos_return.display}`, "
                f"Holdout (`{wf.holdout_bar_count}` bars)=`{wf.holdout_return.display}`"
            ),
            "",
            (
                "| Arm | Split | Trust Tier | Net PnL | AI API Cost | All-in Net PnL | "
                "All-in Return % | Max DD | vs Rule | Note |"
            ),
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for r in self.comparison_rows:
            lines.append(
                f"| `{r.arm_id}` | `{r.split_label}` | `{r.data_trust_tier}` | "
                f"{r.net_pnl.display} | {r.ai_api_cost} | {r.all_in_net_pnl.display} | "
                f"{r.all_in_return_pct.display} | {r.max_drawdown.display} | "
                f"{r.excess_all_in_pnl_vs_rule.display} | {r.note} |"
            )
        if self.warnings:
            lines.append("")
            lines.append("## Warnings & Notes")
            for w in self.warnings:
                lines.append(f"- {w}")
        lines.append("")
        return "\n".join(lines)


def build_unified_evaluation_report(
    candles: Sequence[Candle],
    *,
    market: Market,
    timeframe: Timeframe,
    strategy_id: str,
    param_grid: Mapping[str, Sequence[object]],
    train_bars: int,
    oos_bars: int,
    holdout_bars: int,
    catalog: ApprovedStrategyCatalog,
    analyst: AIContextAnalyst | None = None,
    ai_mode: CoordinatorMode = CoordinatorMode.HYBRID,
    evidence_ledger: EvidenceLedger | None = None,
    forward_candles: Sequence[Candle] | None = None,
    forward_observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    forward_evidence_ledger: EvidenceLedger | None = None,
    min_forward_bars: int = 10,
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    risk_policy: RiskPolicyConfig | None = None,
    ai_api_cost_per_cycle: Decimal = _ZERO,
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    evaluation_id: str = "unified-oos-eval",
    budget: GridSearchBudget | None = None,
    registry: StrategyRegistry | None = None,
) -> UnifiedEvaluationReport:
    """Evaluate Walk-Forward IS/OOS, Holdout baselines, and optional Forward Paper equally."""
    if holdout_bars < 5:
        raise ValidationError("holdout_bars must be >= 5 for untouched holdout evaluation")
    if isinstance(min_forward_bars, bool) or min_forward_bars < 5:
        raise ValidationError("min_forward_bars must be >= 5")
    if (
        isinstance(ai_api_cost_per_cycle, bool)
        or not isinstance(ai_api_cost_per_cycle, Decimal)
        or not ai_api_cost_per_cycle.is_finite()
        or ai_api_cost_per_cycle < _ZERO
    ):
        raise ValidationError("ai_api_cost_per_cycle must be a non-negative finite Decimal")

    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    rule = execution_rule if execution_rule is not None else ExecutionRule()
    policy = risk_policy if risk_policy is not None else RiskPolicyConfig()

    wf_report = run_walk_forward_validation(
        ordered,
        strategy_id,
        param_grid,
        market,
        timeframe,
        train_bars=train_bars,
        oos_bars=oos_bars,
        holdout_bars=holdout_bars,
        budget=budget,
        initial_cash=initial_cash,
        execution_rule=rule,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_at_by_open_time,
        registry=registry,
    )

    is_rets = [
        f.in_sample_cumulative_return.value
        for f in wf_report.folds
        if f.in_sample_cumulative_return.is_available
        and f.in_sample_cumulative_return.value is not None
    ]
    mean_is = (
        MetricValue.of(sum(is_rets, start=_ZERO) / Decimal(len(is_rets)))
        if is_rets
        else MetricValue.na("no valid in-sample fold returns computed")
    )
    if wf_report.holdout_report is not None:
        holdout_ret = MetricValue.of(wf_report.holdout_report.returns.cumulative_return)
        holdout_dd = MetricValue.of(wf_report.holdout_report.drawdown.max_drawdown)
        holdout_sharpe = wf_report.holdout_report.ratios.sharpe_ratio
    else:
        na_msg = "untouched holdout skipped because no development candidate qualified"
        holdout_ret = MetricValue.na(na_msg)
        holdout_dd = MetricValue.na(na_msg)
        holdout_sharpe = MetricValue.na(na_msg)

    wf_summary = WalkForwardOosSummary(
        strategy_id=strategy_id,
        fold_count=len(wf_report.folds),
        mean_in_sample_return=mean_is,
        compounded_oos_return=wf_report.compounded_oos_return,
        mean_oos_return=wf_report.mean_oos_return,
        holdout_bar_count=holdout_bars,
        holdout_return=holdout_ret,
        holdout_max_drawdown=holdout_dd,
        holdout_sharpe_ratio=holdout_sharpe,
    )

    holdout_candles = ordered[-holdout_bars:]
    bh_strat = BuyAndHoldStrategy(availability_mode=availability_mode)
    bh_bt = run_backtest(
        holdout_candles,
        bh_strat,
        market=market,
        timeframe=timeframe,
        initial_cash=initial_cash,
        execution_rule=rule,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_at_by_open_time,
    )
    bh_perf = build_performance_report(bh_bt)
    bh_pnl = bh_bt.net_pnl

    holdout_3arm = run_controlled_replay_comparison(
        holdout_candles,
        market=market,
        timeframe=timeframe,
        catalog=catalog,
        rule_strategy_id=strategy_id,
        analyst=analyst,
        ai_mode=ai_mode,
        evidence_ledger=evidence_ledger,
        initial_cash=initial_cash,
        execution_rule=rule,
        risk_policy=policy,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_at_by_open_time,
        data_trust_tier=DataOriginTrustTier.HISTORICAL_REPLAY,
        benchmark_id=f"{evaluation_id}:holdout",
    )

    rule_arm = holdout_3arm.arm("rule_baseline")
    ctrl_arm = holdout_3arm.arm("ai_disabled_control")
    ai_hist_arm = holdout_3arm.arm("ai_coordinator")

    rule_pnl = rule_arm.net_pnl
    ctrl_pnl = ctrl_arm.net_pnl

    def _ret_pct(pnl: Decimal) -> Decimal:
        return (pnl / initial_cash) * _HUNDRED if initial_cash > _ZERO else _ZERO

    rows: list[ArmComparisonRow] = [
        ArmComparisonRow(
            arm_id="buy_and_hold",
            split_label="untouched_holdout_oos",
            data_trust_tier="deterministic_market_benchmark",
            sample_bars=len(holdout_candles),
            active_interventions=None,
            net_pnl=MetricValue.of(bh_pnl),
            ai_api_cost=_ZERO,
            all_in_net_pnl=MetricValue.of(bh_pnl),
            all_in_return_pct=MetricValue.of(_ret_pct(bh_pnl)),
            total_fees=MetricValue.of(bh_bt.total_fees),
            max_drawdown=MetricValue.of(bh_perf.drawdown.max_drawdown),
            sharpe_ratio=bh_perf.ratios.sharpe_ratio,
            excess_all_in_pnl_vs_buy_hold=MetricValue.of(_ZERO),
            excess_all_in_pnl_vs_rule=MetricValue.of(bh_pnl - rule_pnl),
            excess_all_in_pnl_vs_ai_disabled=MetricValue.of(bh_pnl - ctrl_pnl),
            note="Passive Buy & Hold benchmark on untouched holdout slice",
        )
    ]

    for target_arm_id, src_arm, note in (
        ("rule_baseline", rule_arm, f"Pure deterministic strategy ({strategy_id})"),
        ("ai_disabled_control", ctrl_arm, "AI disabled control under identical RiskGate"),
    ):
        rows.append(
            ArmComparisonRow(
                arm_id=target_arm_id,
                split_label="untouched_holdout_oos",
                data_trust_tier="deterministic_rule_replay",
                sample_bars=len(holdout_candles),
                active_interventions=0,
                net_pnl=MetricValue.of(src_arm.net_pnl),
                ai_api_cost=_ZERO,
                all_in_net_pnl=MetricValue.of(src_arm.net_pnl),
                all_in_return_pct=MetricValue.of(_ret_pct(src_arm.net_pnl)),
                total_fees=MetricValue.of(src_arm.total_fees),
                max_drawdown=MetricValue.of(src_arm.performance.drawdown.max_drawdown),
                sharpe_ratio=src_arm.performance.ratios.sharpe_ratio,
                excess_all_in_pnl_vs_buy_hold=MetricValue.of(src_arm.net_pnl - bh_pnl),
                excess_all_in_pnl_vs_rule=MetricValue.of(src_arm.net_pnl - rule_pnl),
                excess_all_in_pnl_vs_ai_disabled=MetricValue.of(src_arm.net_pnl - ctrl_pnl),
                note=note,
            )
        )

    warnings: list[str] = list(wf_report.warnings)
    if holdout_3arm.prior_knowledge_warning:
        warnings.append(holdout_3arm.prior_knowledge_warning)

    ai_hist_cost = ai_api_cost_per_cycle * Decimal(ai_hist_arm.total_cycles)
    ai_hist_all_in = ai_hist_arm.net_pnl - ai_hist_cost
    ai_hist_active = ai_hist_arm.total_cycles - ai_hist_arm.wait_cycles
    if ai_hist_active == 0:
        warnings.append(
            "AI abstained on all historical holdout cycles (WAIT only); no active AI alpha attribution."
        )
    rows.append(
        ArmComparisonRow(
            arm_id="ai_historical_replay",
            split_label="untouched_holdout_oos",
            data_trust_tier=DataOriginTrustTier.HISTORICAL_REPLAY.value,
            sample_bars=len(holdout_candles),
            active_interventions=ai_hist_active,
            net_pnl=MetricValue.of(ai_hist_arm.net_pnl),
            ai_api_cost=ai_hist_cost,
            all_in_net_pnl=MetricValue.of(ai_hist_all_in),
            all_in_return_pct=MetricValue.of(_ret_pct(ai_hist_all_in)),
            total_fees=MetricValue.of(ai_hist_arm.total_fees),
            max_drawdown=MetricValue.of(ai_hist_arm.performance.drawdown.max_drawdown),
            sharpe_ratio=ai_hist_arm.performance.ratios.sharpe_ratio,
            excess_all_in_pnl_vs_buy_hold=MetricValue.of(ai_hist_all_in - bh_pnl),
            excess_all_in_pnl_vs_rule=MetricValue.of(ai_hist_all_in - rule_pnl),
            excess_all_in_pnl_vs_ai_disabled=MetricValue.of(ai_hist_all_in - ctrl_pnl),
            note="AI coordinator on historical replay (prior-knowledge risk applies)",
        )
    )

    fwd_list = tuple(sorted(forward_candles, key=lambda c: c.open_time)) if forward_candles else ()
    if len(fwd_list) < min_forward_bars:
        na_reason = (
            f"insufficient forward live paper samples ({len(fwd_list)} < {min_forward_bars} bars required)"
            if fwd_list
            else "no forward live paper samples collected yet"
        )
        warnings.append(f"ai_forward_live_paper reported as N/A: {na_reason}")
        na_val = MetricValue.na(na_reason)
        rows.append(
            ArmComparisonRow(
                arm_id="ai_forward_live_paper",
                split_label="forward_live_paper",
                data_trust_tier=DataOriginTrustTier.FORWARD_LIVE_PAPER.value,
                sample_bars=len(fwd_list),
                active_interventions=None,
                net_pnl=na_val,
                ai_api_cost=_ZERO,
                all_in_net_pnl=na_val,
                all_in_return_pct=na_val,
                total_fees=na_val,
                max_drawdown=na_val,
                sharpe_ratio=na_val,
                excess_all_in_pnl_vs_buy_hold=na_val,
                excess_all_in_pnl_vs_rule=na_val,
                excess_all_in_pnl_vs_ai_disabled=na_val,
                note=f"N/A: {na_reason}",
            )
        )
    else:
        fwd_bh_bt = run_backtest(
            fwd_list,
            bh_strat,
            market=market,
            timeframe=timeframe,
            initial_cash=initial_cash,
            execution_rule=rule,
            availability_mode=availability_mode,
            observed_at_by_open_time=forward_observed_at_by_open_time,
        )
        fwd_3arm = run_controlled_replay_comparison(
            fwd_list,
            market=market,
            timeframe=timeframe,
            catalog=catalog,
            rule_strategy_id=strategy_id,
            analyst=analyst,
            ai_mode=ai_mode,
            evidence_ledger=(
                forward_evidence_ledger if forward_evidence_ledger is not None else evidence_ledger
            ),
            initial_cash=initial_cash,
            execution_rule=rule,
            risk_policy=policy,
            availability_mode=availability_mode,
            observed_at_by_open_time=forward_observed_at_by_open_time,
            data_trust_tier=DataOriginTrustTier.FORWARD_LIVE_PAPER,
            benchmark_id=f"{evaluation_id}:forward",
        )
        fwd_rule = fwd_3arm.arm("rule_baseline")
        fwd_ctrl = fwd_3arm.arm("ai_disabled_control")
        fwd_ai = fwd_3arm.arm("ai_coordinator")
        fwd_api_cost = ai_api_cost_per_cycle * Decimal(fwd_ai.total_cycles)
        fwd_all_in = fwd_ai.net_pnl - fwd_api_cost
        fwd_active = fwd_ai.total_cycles - fwd_ai.wait_cycles
        rows.append(
            ArmComparisonRow(
                arm_id="ai_forward_live_paper",
                split_label="forward_live_paper",
                data_trust_tier=DataOriginTrustTier.FORWARD_LIVE_PAPER.value,
                sample_bars=len(fwd_list),
                active_interventions=fwd_active,
                net_pnl=MetricValue.of(fwd_ai.net_pnl),
                ai_api_cost=fwd_api_cost,
                all_in_net_pnl=MetricValue.of(fwd_all_in),
                all_in_return_pct=MetricValue.of(_ret_pct(fwd_all_in)),
                total_fees=MetricValue.of(fwd_ai.total_fees),
                max_drawdown=MetricValue.of(fwd_ai.performance.drawdown.max_drawdown),
                sharpe_ratio=fwd_ai.performance.ratios.sharpe_ratio,
                excess_all_in_pnl_vs_buy_hold=MetricValue.of(fwd_all_in - fwd_bh_bt.net_pnl),
                excess_all_in_pnl_vs_rule=MetricValue.of(fwd_all_in - fwd_rule.net_pnl),
                excess_all_in_pnl_vs_ai_disabled=MetricValue.of(fwd_all_in - fwd_ctrl.net_pnl),
                note="Real-time forward live paper slice compared against matched forward baselines",
            )
        )

    digest = canonical_sha256(
        {
            "evaluation_id": evaluation_id,
            "symbol": market.symbol,
            "timeframe": timeframe.value,
            "walk_forward": wf_summary.as_dict(),
            "rows": [r.as_dict() for r in rows],
        }
    )
    return UnifiedEvaluationReport(
        evaluation_id=evaluation_id,
        market=market,
        timeframe=timeframe,
        initial_cash=initial_cash,
        execution_rule=rule,
        ai_api_cost_per_cycle=ai_api_cost_per_cycle,
        availability_mode=availability_mode,
        walk_forward_summary=wf_summary,
        comparison_rows=tuple(rows),
        warnings=tuple(warnings),
        report_digest=digest,
        simulation_only=True,
    )
