"""Performance JSON/CSV reports and cost/slippage stress scenarios (P5-D)."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType

from cryptoquanttrading.core.analytics.ratios import (
    AnnualizationSpec,
    RiskAdjustedRatios,
    analyze_risk_adjusted_ratios,
)
from cryptoquanttrading.core.analytics.returns import (
    DrawdownSummary,
    ReturnMetrics,
    analyze_drawdowns,
    analyze_returns,
)
from cryptoquanttrading.core.analytics.trades import TradeStatistics, analyze_trades
from cryptoquanttrading.core.backtest.contracts import ExecutionRule
from cryptoquanttrading.core.backtest.engine import BacktestResult, CompletedTrade, run_backtest
from cryptoquanttrading.core.backtest.ledger import EquityPoint
from cryptoquanttrading.core.strategies import PureStrategy
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")

METRIC_DEFINITIONS: Mapping[str, str] = MappingProxyType({
    "cumulative_return": "(final_equity / initial_equity) - 1",
    "annualized_return": (
        "(1 + cumulative_return) ** (annual_days / elapsed_days) - 1; "
        "N/A when observation_count < 2 or elapsed <= 0"
    ),
    "drawdown": "1 - equity(t) / max(equity[0..t]); non-negative peak-to-value loss ratio",
    "max_drawdown": "max(drawdown(t)) over the evaluation period",
    "drawdown_recovery_duration": (
        "elapsed duration from high-water mark peak to recovery >= peak; "
        "None/N/A when no drawdown episode recovered"
    ),
    "sharpe_ratio": (
        "sqrt(periods_per_year) * mean(r - rf_per_bar) / sample_std(r - rf_per_bar, ddof=1); "
        "N/A if returns < 2 or std == 0"
    ),
    "sortino_ratio": (
        "sqrt(periods_per_year) * mean(r - rf_per_bar) / "
        "sqrt(mean(min(0, r - rf_per_bar)^2)); N/A if returns < 2 or downside_dev == 0"
    ),
    "calmar_ratio": "annualized_return / max_drawdown; N/A if CAGR is N/A or MDD == 0",
    "win_rate": "winning_completed_trades (net_pnl > 0) / completed_trade_count; N/A if 0 trades",
    "payoff_ratio": "average_win / average_loss magnitude; N/A without both winning and losing trades",
    "expectancy": "mean(completed_trade.net_pnl); N/A if completed_trade_count == 0",
    "profit_factor": (
        "sum(winning net_pnl) / sum(abs(losing net_pnl)); "
        "N/A if completed_trade_count == 0 or gross loss == 0"
    ),
    "cost_attribution": (
        "net_pnl includes fees + adverse fill slippage; gross_of_fees adds back fees; "
        "gross_before_all_costs adds back fees + slippage relative to reference bar open"
    ),
})


@dataclass(frozen=True, slots=True)
class CostScenarioSpec:
    """Fee & slippage scenario parameters applied over fixed strategy & execution sizing rules."""

    scenario_id: str
    label: str
    fee_bps: Decimal
    slippage_bps: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.scenario_id, str) or not self.scenario_id.strip():
            raise ValidationError("scenario_id must be a non-empty string")
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValidationError("label must be a non-empty string")
        for attr in ("fee_bps", "slippage_bps"):
            val = getattr(self, attr)
            if not isinstance(val, Decimal) or not val.is_finite() or val < _ZERO:
                raise ValidationError(f"{attr} must be a non-negative finite Decimal")


def default_cost_stress_scenarios(base_rule: ExecutionRule) -> tuple[CostScenarioSpec, ...]:
    """Generate zero-cost baseline, configured baseline, and higher-friction stress scenarios."""
    if base_rule.fee_bps == _ZERO and base_rule.slippage_bps == _ZERO:
        return (
            CostScenarioSpec("zero_cost_baseline", "Zero-Cost Baseline (0/0 bps)", _ZERO, _ZERO),
            CostScenarioSpec("stress_bybit_1x", "Standard Spot Friction (10/5 bps)", Decimal("10"), Decimal("5")),
            CostScenarioSpec("stress_2x", "High Friction Stress (20/15 bps)", Decimal("20"), Decimal("15")),
        )
    return (
        CostScenarioSpec("zero_cost_baseline", "Zero-Cost Baseline (0/0 bps)", _ZERO, _ZERO),
        CostScenarioSpec(
            "configured_baseline",
            f"Configured Baseline ({base_rule.fee_bps}/{base_rule.slippage_bps} bps)",
            base_rule.fee_bps,
            base_rule.slippage_bps,
        ),
        CostScenarioSpec(
            "stress_2x",
            f"2x Fee & Slippage ({base_rule.fee_bps * 2}/{base_rule.slippage_bps * 2} bps)",
            base_rule.fee_bps * 2,
            base_rule.slippage_bps * 2,
        ),
        CostScenarioSpec(
            "stress_3x",
            f"3x Fee & Slippage ({base_rule.fee_bps * 3}/{base_rule.slippage_bps * 3} bps)",
            base_rule.fee_bps * 3,
            base_rule.slippage_bps * 3,
        ),
    )


@dataclass(frozen=True, slots=True)
class CostStressScenarioResult:
    """Full performance outcome under a specific fee & slippage stress assumption."""

    scenario_id: str
    label: str
    execution_rule: ExecutionRule
    returns: ReturnMetrics
    drawdown: DrawdownSummary
    ratios: RiskAdjustedRatios
    trades: TradeStatistics
    net_return_delta_vs_zero_cost: Decimal | None
    survives_positive_net_return: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "scenario_id": self.scenario_id,
            "label": self.label,
            "cost_assumptions": self.execution_rule.as_dict(),
            "returns": self.returns.as_dict(),
            "drawdown": self.drawdown.as_dict(),
            "ratios": self.ratios.as_dict(),
            "trades": self.trades.as_dict(),
            "net_return_delta_vs_zero_cost": (
                str(self.net_return_delta_vs_zero_cost)
                if self.net_return_delta_vs_zero_cost is not None
                else None
            ),
            "survives_positive_net_return": self.survives_positive_net_return,
        }


@dataclass(frozen=True, slots=True)
class PerformanceReport:
    """Self-contained performance, risk, trade, and cost-stress report for JSON/CSV output."""

    report_schema_version: str
    scorecard_type: str
    provenance: Mapping[str, object]
    cost_assumptions: ExecutionRule
    annualization_spec: AnnualizationSpec
    metric_definitions: Mapping[str, str]
    returns: ReturnMetrics
    drawdown: DrawdownSummary
    ratios: RiskAdjustedRatios
    trades: TradeStatistics
    warnings: tuple[str, ...]
    stress_scenarios: tuple[CostStressScenarioResult, ...]
    equity_curve: tuple[EquityPoint, ...]
    completed_trades: tuple[CompletedTrade, ...]

    def as_dict(self, *, include_series: bool = True) -> dict[str, object]:
        payload: dict[str, object] = {
            "report_schema_version": self.report_schema_version,
            "scorecard_type": self.scorecard_type,
            "provenance": dict(self.provenance),
            "cost_assumptions": self.cost_assumptions.as_dict(),
            "annualization_spec": self.annualization_spec.as_dict(),
            "metric_definitions": dict(self.metric_definitions),
            "returns": self.returns.as_dict(),
            "drawdown": self.drawdown.as_dict(),
            "ratios": self.ratios.as_dict(),
            "trades": self.trades.as_dict(),
            "warnings": list(self.warnings),
            "stress_scenarios": [sc.as_dict() for sc in self.stress_scenarios],
        }
        if include_series:
            payload["equity_curve"] = [pt.as_dict() for pt in self.equity_curve]
            payload["drawdown_series"] = [pt.as_dict() for pt in self.drawdown.series]
            payload["completed_trades"] = [tr.as_dict() for tr in self.completed_trades]
        return payload

    def to_json(self, *, indent: int = 2, include_series: bool = True) -> str:
        return json.dumps(self.as_dict(include_series=include_series), indent=indent, ensure_ascii=False)

    def to_summary_csv(self) -> str:
        """Render key portfolio, risk, and trade metrics with formulas and cost assumptions."""
        buf = io.StringIO()
        fieldnames = [
            "section",
            "metric",
            "value",
            "status",
            "reason",
            "fee_bps",
            "slippage_bps",
            "annual_risk_free_rate",
            "periods_per_year",
            "annualization_basis",
            "definition",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()

        fee_s = str(self.cost_assumptions.fee_bps)
        slip_s = str(self.cost_assumptions.slippage_bps)
        rf_s = str(self.annualization_spec.annual_risk_free_rate)
        ppy_s = str(self.annualization_spec.periods_per_year)
        basis_s = self.annualization_spec.calendar_basis

        def _row(section: str, metric: str, value: str, status: str, reason: str | None, def_key: str) -> None:
            writer.writerow({
                "section": section,
                "metric": metric,
                "value": value,
                "status": status,
                "reason": reason or "",
                "fee_bps": fee_s,
                "slippage_bps": slip_s,
                "annual_risk_free_rate": rf_s,
                "periods_per_year": ppy_s,
                "annualization_basis": basis_s,
                "definition": self.metric_definitions.get(def_key, ""),
            })

        _row("returns", "initial_equity", str(self.returns.initial_equity), "calculated", None, "cumulative_return")
        _row("returns", "final_equity", str(self.returns.final_equity), "calculated", None, "cumulative_return")
        _row("returns", "cumulative_return", str(self.returns.cumulative_return), "calculated", None, "cumulative_return")
        _row(
            "returns",
            "annualized_return",
            self.returns.annualized_return.display,
            self.returns.annualized_return.status.value,
            self.returns.annualized_return.reason,
            "annualized_return",
        )
        _row("drawdown", "max_drawdown", str(self.drawdown.max_drawdown), "calculated", None, "max_drawdown")
        rec_sec = (
            str(int(self.drawdown.longest_recovery_duration.total_seconds()))
            if self.drawdown.longest_recovery_duration is not None
            else "N/A"
        )
        _row(
            "drawdown",
            "longest_recovery_seconds",
            rec_sec,
            "calculated" if self.drawdown.longest_recovery_duration is not None else "na",
            self.drawdown.longest_recovery_reason,
            "drawdown_recovery_duration",
        )
        for name, mv, key in (
            ("sharpe_ratio", self.ratios.sharpe_ratio, "sharpe_ratio"),
            ("sortino_ratio", self.ratios.sortino_ratio, "sortino_ratio"),
            ("calmar_ratio", self.ratios.calmar_ratio, "calmar_ratio"),
        ):
            _row("ratios", name, mv.display, mv.status.value, mv.reason, key)

        for name, mv, key in (
            ("win_rate", self.trades.win_rate, "win_rate"),
            ("payoff_ratio", self.trades.payoff_ratio, "payoff_ratio"),
            ("expectancy", self.trades.expectancy, "expectancy"),
            ("profit_factor", self.trades.profit_factor, "profit_factor"),
        ):
            _row("trades", name, mv.display, mv.status.value, mv.reason, key)

        ca = self.trades.cost_attribution
        _row("costs", "net_pnl", str(ca.net_pnl), "calculated", None, "cost_attribution")
        _row("costs", "gross_of_fees_pnl", str(ca.gross_of_fees_pnl), "calculated", None, "cost_attribution")
        _row("costs", "gross_before_all_costs_pnl", str(ca.gross_before_all_costs_pnl), "calculated", None, "cost_attribution")
        _row("costs", "total_fees", str(ca.total_fees), "calculated", None, "cost_attribution")
        _row("costs", "total_slippage_cost", str(ca.total_slippage_cost), "calculated", None, "cost_attribution")
        return buf.getvalue()

    def to_equity_csv(self) -> str:
        """Render aligned equity and drawdown series with execution cost context."""
        buf = io.StringIO()
        fieldnames = [
            "timestamp",
            "mark_price",
            "cash",
            "position_qty",
            "position_value",
            "equity",
            "peak_equity",
            "drawdown",
            "underwater",
            "realized_pnl",
            "unrealized_pnl",
            "total_fees",
            "strategy_id",
            "fee_bps",
            "slippage_bps",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        strategy_id = str(self.provenance.get("strategy_id", ""))
        for eq_pt, dd_pt in zip(self.equity_curve, self.drawdown.series, strict=True):
            writer.writerow({
                "timestamp": eq_pt.timestamp.isoformat(),
                "mark_price": str(eq_pt.mark_price),
                "cash": str(eq_pt.cash),
                "position_qty": str(eq_pt.position_qty),
                "position_value": str(eq_pt.position_value),
                "equity": str(eq_pt.equity),
                "peak_equity": str(dd_pt.peak_equity),
                "drawdown": str(dd_pt.drawdown),
                "underwater": str(dd_pt.underwater).lower(),
                "realized_pnl": str(eq_pt.realized_pnl),
                "unrealized_pnl": str(eq_pt.unrealized_pnl),
                "total_fees": str(eq_pt.total_fees),
                "strategy_id": strategy_id,
                "fee_bps": str(self.cost_assumptions.fee_bps),
                "slippage_bps": str(self.cost_assumptions.slippage_bps),
            })
        return buf.getvalue()

    def to_trades_csv(self) -> str:
        """Render completed trades ledger table with execution cost assumptions."""
        buf = io.StringIO()
        fieldnames = [
            "trade_id",
            "exit_fill_id",
            "exchange",
            "kind",
            "symbol",
            "entry_started_at",
            "exited_at",
            "quantity",
            "avg_entry_price",
            "exit_price",
            "gross_pnl",
            "fees",
            "net_pnl",
            "fee_bps",
            "slippage_bps",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for t in self.completed_trades:
            row = t.as_dict()
            row["fee_bps"] = str(self.cost_assumptions.fee_bps)
            row["slippage_bps"] = str(self.cost_assumptions.slippage_bps)
            writer.writerow(row)
        return buf.getvalue()

    def to_stress_csv(self) -> str:
        """Render cost and slippage stress scenarios with annualization assumptions."""
        buf = io.StringIO()
        fieldnames = [
            "scenario_id",
            "label",
            "fee_bps",
            "slippage_bps",
            "cumulative_return",
            "annualized_return",
            "max_drawdown",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "completed_trade_count",
            "win_rate",
            "profit_factor",
            "total_fees",
            "total_slippage_cost",
            "net_pnl",
            "gross_before_all_costs_pnl",
            "net_return_delta_vs_zero_cost",
            "survives_positive_net_return",
            "annual_risk_free_rate",
            "periods_per_year",
            "annualization_basis",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for sc in self.stress_scenarios:
            writer.writerow({
                "scenario_id": sc.scenario_id,
                "label": sc.label,
                "fee_bps": str(sc.execution_rule.fee_bps),
                "slippage_bps": str(sc.execution_rule.slippage_bps),
                "cumulative_return": str(sc.returns.cumulative_return),
                "annualized_return": sc.returns.annualized_return.display,
                "max_drawdown": str(sc.drawdown.max_drawdown),
                "sharpe_ratio": sc.ratios.sharpe_ratio.display,
                "sortino_ratio": sc.ratios.sortino_ratio.display,
                "calmar_ratio": sc.ratios.calmar_ratio.display,
                "completed_trade_count": sc.trades.completed_trade_count,
                "win_rate": sc.trades.win_rate.display,
                "profit_factor": sc.trades.profit_factor.display,
                "total_fees": str(sc.trades.cost_attribution.total_fees),
                "total_slippage_cost": str(sc.trades.cost_attribution.total_slippage_cost),
                "net_pnl": str(sc.trades.cost_attribution.net_pnl),
                "gross_before_all_costs_pnl": str(sc.trades.cost_attribution.gross_before_all_costs_pnl),
                "net_return_delta_vs_zero_cost": (
                    str(sc.net_return_delta_vs_zero_cost)
                    if sc.net_return_delta_vs_zero_cost is not None
                    else "N/A"
                ),
                "survives_positive_net_return": str(sc.survives_positive_net_return).lower(),
                "annual_risk_free_rate": str(sc.ratios.assumption_spec.annual_risk_free_rate),
                "periods_per_year": str(sc.ratios.assumption_spec.periods_per_year),
                "annualization_basis": sc.ratios.assumption_spec.calendar_basis,
            })
        return buf.getvalue()


def build_performance_report(
    result: BacktestResult,
    *,
    annual_risk_free_rate: Decimal = _ZERO,
    annual_days: Decimal = Decimal("365"),
    min_trades_warning: int = 5,
    stress_scenarios: Sequence[CostStressScenarioResult] = (),
) -> PerformanceReport:
    """Assemble a full performance report directly from a Phase 4 `BacktestResult`."""
    ret = analyze_returns(result, annual_days=annual_days)
    dd = analyze_drawdowns(result)
    ratios = analyze_risk_adjusted_ratios(
        result,
        annual_risk_free_rate=annual_risk_free_rate,
        annual_days=annual_days,
    )
    trades = analyze_trades(result, min_trades_warning=min_trades_warning)
    combined_warnings = tuple(dict.fromkeys([*ratios.warnings, *trades.warnings]))

    provenance: dict[str, object] = {
        "engine_version": result.engine_version,
        "strategy_id": result.strategy_id,
        "strategy_version": result.strategy_version,
        "config_hash": result.config_hash,
        "parameters": {
            k: str(v) if isinstance(v, Decimal) else v
            for k, v in result.parameters.items()
        },
        "exchange": result.market.exchange.value,
        "kind": result.market.kind.value,
        "symbol": result.market.symbol,
        "timeframe": result.timeframe.value,
        "availability_mode": result.availability_mode.value,
        "snapshot_id": result.snapshot_id,
        "snapshot_sha256": result.snapshot_sha256,
        "simulation_only": True,
    }

    return PerformanceReport(
        report_schema_version="1.0.0",
        scorecard_type="portfolio_return_and_risk",
        provenance=MappingProxyType(provenance),
        cost_assumptions=result.execution_rule,
        annualization_spec=ratios.assumption_spec,
        metric_definitions=METRIC_DEFINITIONS,
        returns=ret,
        drawdown=dd,
        ratios=ratios,
        trades=trades,
        warnings=combined_warnings,
        stress_scenarios=tuple(stress_scenarios),
        equity_curve=result.equity_curve,
        completed_trades=result.completed_trades,
    )


def run_cost_stress_report(
    candles: Sequence[Candle],
    strategy: PureStrategy,
    market: Market,
    timeframe: Timeframe,
    *,
    initial_cash: Decimal = Decimal("10000"),
    base_execution_rule: ExecutionRule | None = None,
    scenarios: Sequence[CostScenarioSpec] | None = None,
    availability_mode: AvailabilityMode | None = None,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    snapshot_id: str | None = None,
    snapshot_sha256: str | None = None,
    annual_risk_free_rate: Decimal = _ZERO,
    annual_days: Decimal = Decimal("365"),
    min_trades_warning: int = 5,
) -> PerformanceReport:
    """Run deterministic baseline + cost/slippage stress scenarios and build a combined report."""
    base_rule = base_execution_rule if base_execution_rule is not None else ExecutionRule()
    baseline_bt = run_backtest(
        candles,
        strategy,
        market,
        timeframe,
        initial_cash=initial_cash,
        execution_rule=base_rule,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_at_by_open_time,
        snapshot_id=snapshot_id,
        snapshot_sha256=snapshot_sha256,
    )

    spec_list = tuple(scenarios) if scenarios is not None else default_cost_stress_scenarios(base_rule)
    raw_runs: list[tuple[CostScenarioSpec, ExecutionRule, ReturnMetrics, DrawdownSummary, RiskAdjustedRatios, TradeStatistics]] = []
    zero_cost_return: Decimal | None = None

    for sc in spec_list:
        sc_rule = replace(base_rule, fee_bps=sc.fee_bps, slippage_bps=sc.slippage_bps)
        sc_bt = run_backtest(
            candles,
            strategy,
            market,
            timeframe,
            initial_cash=initial_cash,
            execution_rule=sc_rule,
            availability_mode=availability_mode,
            observed_at_by_open_time=observed_at_by_open_time,
            snapshot_id=snapshot_id,
            snapshot_sha256=snapshot_sha256,
        )
        sc_ret = analyze_returns(sc_bt, annual_days=annual_days)
        sc_dd = analyze_drawdowns(sc_bt)
        sc_rat = analyze_risk_adjusted_ratios(
            sc_bt,
            annual_risk_free_rate=annual_risk_free_rate,
            annual_days=annual_days,
        )
        sc_tr = analyze_trades(sc_bt, min_trades_warning=min_trades_warning)
        if sc.fee_bps == _ZERO and sc.slippage_bps == _ZERO and zero_cost_return is None:
            zero_cost_return = sc_ret.cumulative_return
        raw_runs.append((sc, sc_rule, sc_ret, sc_dd, sc_rat, sc_tr))

    stress_results = tuple(
        CostStressScenarioResult(
            scenario_id=sc.scenario_id,
            label=sc.label,
            execution_rule=sc_rule,
            returns=sc_ret,
            drawdown=sc_dd,
            ratios=sc_rat,
            trades=sc_tr,
            net_return_delta_vs_zero_cost=(
                sc_ret.cumulative_return - zero_cost_return
                if zero_cost_return is not None
                else None
            ),
            survives_positive_net_return=sc_ret.cumulative_return > _ZERO,
        )
        for sc, sc_rule, sc_ret, sc_dd, sc_rat, sc_tr in raw_runs
    )

    return build_performance_report(
        baseline_bt,
        annual_risk_free_rate=annual_risk_free_rate,
        annual_days=annual_days,
        min_trades_warning=min_trades_warning,
        stress_scenarios=stress_results,
    )
