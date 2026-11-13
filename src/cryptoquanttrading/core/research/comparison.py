"""Identical-condition strategy comparison with explicit mismatch warnings (P6-B)."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from cryptoquanttrading.core.analytics import MetricValue
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research.experiments import (
    ExperimentRecord,
    InMemoryExperimentLedger,
    run_reproducible_experiment,
)
from cryptoquanttrading.core.strategies import PureStrategy
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class ComparisonMismatchWarning:
    """Explicit fairness mismatch between a compared experiment and the reference baseline."""

    field: str
    baseline_value: str
    other_value: str
    other_experiment_id: str
    message: str

    def as_dict(self) -> dict[str, object]:
        return {
            "field": self.field,
            "baseline_value": self.baseline_value,
            "other_value": self.other_value,
            "other_experiment_id": self.other_experiment_id,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class StrategyComparisonRow:
    """Comparable scorecard row across strategy runs sharing common metrics."""

    rank: int
    experiment_id: str
    experiment_name: str
    strategy_id: str
    strategy_version: str
    config_hash: str
    is_fair_baseline_match: bool
    initial_cash: Decimal
    cumulative_return: Decimal
    annualized_return: MetricValue
    max_drawdown: Decimal
    sharpe_ratio: MetricValue
    sortino_ratio: MetricValue
    calmar_ratio: MetricValue
    completed_trade_count: int
    win_rate: MetricValue
    profit_factor: MetricValue
    total_execution_costs: Decimal

    def as_dict(self) -> dict[str, object]:
        return {
            "rank": self.rank,
            "experiment_id": self.experiment_id,
            "experiment_name": self.experiment_name,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "config_hash": self.config_hash,
            "is_fair_baseline_match": self.is_fair_baseline_match,
            "initial_cash": str(self.initial_cash),
            "cumulative_return": str(self.cumulative_return),
            "annualized_return": self.annualized_return.as_dict(),
            "max_drawdown": str(self.max_drawdown),
            "sharpe_ratio": self.sharpe_ratio.as_dict(),
            "sortino_ratio": self.sortino_ratio.as_dict(),
            "calmar_ratio": self.calmar_ratio.as_dict(),
            "completed_trade_count": self.completed_trade_count,
            "win_rate": self.win_rate.as_dict(),
            "profit_factor": self.profit_factor.as_dict(),
            "total_execution_costs": str(self.total_execution_costs),
        }


@dataclass(frozen=True, slots=True)
class StrategyComparisonReport:
    """Side-by-side multi-strategy comparison highlighting fairness parity or violations."""

    baseline_experiment_id: str
    rank_by: str
    fair_comparison: bool
    mismatches: tuple[ComparisonMismatchWarning, ...]
    warnings: tuple[str, ...]
    rows: tuple[StrategyComparisonRow, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "baseline_experiment_id": self.baseline_experiment_id,
            "rank_by": self.rank_by,
            "fair_comparison": self.fair_comparison,
            "mismatches": [m.as_dict() for m in self.mismatches],
            "warnings": list(self.warnings),
            "rows": [r.as_dict() for r in self.rows],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)

    def to_csv(self) -> str:
        buf = io.StringIO()
        fieldnames = [
            "rank",
            "experiment_id",
            "experiment_name",
            "strategy_id",
            "strategy_version",
            "is_fair_baseline_match",
            "fair_comparison",
            "initial_cash",
            "cumulative_return",
            "annualized_return",
            "max_drawdown",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "completed_trade_count",
            "win_rate",
            "profit_factor",
            "total_execution_costs",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for r in self.rows:
            writer.writerow({
                "rank": r.rank,
                "experiment_id": r.experiment_id,
                "experiment_name": r.experiment_name,
                "strategy_id": r.strategy_id,
                "strategy_version": r.strategy_version,
                "is_fair_baseline_match": str(r.is_fair_baseline_match).lower(),
                "fair_comparison": str(self.fair_comparison).lower(),
                "initial_cash": str(r.initial_cash),
                "cumulative_return": str(r.cumulative_return),
                "annualized_return": r.annualized_return.display,
                "max_drawdown": str(r.max_drawdown),
                "sharpe_ratio": r.sharpe_ratio.display,
                "sortino_ratio": r.sortino_ratio.display,
                "calmar_ratio": r.calmar_ratio.display,
                "completed_trade_count": r.completed_trade_count,
                "win_rate": r.win_rate.display,
                "profit_factor": r.profit_factor.display,
                "total_execution_costs": str(r.total_execution_costs),
            })
        return buf.getvalue()


def _rank_key(record: ExperimentRecord, rank_by: str) -> tuple[int, Decimal, Decimal, str]:
    ret = record.report.returns.cumulative_return
    if rank_by == "cumulative_return":
        return (0, ret, -record.report.drawdown.max_drawdown, record.experiment_id)
    if rank_by == "sharpe_ratio":
        sh = record.report.ratios.sharpe_ratio
        if sh.is_available and sh.value is not None:
            return (0, sh.value, ret, record.experiment_id)
        return (1, ret, -record.report.drawdown.max_drawdown, record.experiment_id)
    if rank_by == "calmar_ratio":
        cal = record.report.ratios.calmar_ratio
        if cal.is_available and cal.value is not None:
            return (0, cal.value, ret, record.experiment_id)
        return (1, ret, -record.report.drawdown.max_drawdown, record.experiment_id)
    raise ValidationError(f"unsupported rank_by metric: {rank_by}")


def compare_experiment_records(
    records: Sequence[ExperimentRecord],
    *,
    baseline_index: int = 0,
    rank_by: str = "cumulative_return",
) -> StrategyComparisonReport:
    """Compare executed experiments and emit explicit warnings for mismatched conditions."""
    recs = tuple(records)
    if len(recs) < 2:
        raise ValidationError("compare_experiment_records requires at least 2 ExperimentRecords")
    if baseline_index < 0 or baseline_index >= len(recs):
        raise ValidationError("baseline_index out of range")
    if rank_by not in ("cumulative_return", "sharpe_ratio", "calmar_ratio"):
        raise ValidationError(f"unsupported rank_by metric: {rank_by}")

    base = recs[baseline_index]
    mismatches: list[ComparisonMismatchWarning] = []
    matched_flags: dict[str, bool] = {base.experiment_id: True}

    def _base_conditions(r: ExperimentRecord) -> list[tuple[str, str]]:
        return [
            ("market", f"{r.spec.market.exchange.value}:{r.spec.market.kind.value}:{r.spec.market.symbol}"),
            ("timeframe", r.spec.timeframe.value),
            ("period_start", r.report.returns.period_start.isoformat()),
            ("period_end", r.report.returns.period_end.isoformat()),
            ("data_digest", r.spec.data_digest),
            ("snapshot_id", str(r.spec.snapshot_id)),
            ("snapshot_sha256", str(r.spec.snapshot_sha256)),
            ("initial_cash", str(r.spec.initial_cash)),
            ("fee_bps", str(r.spec.execution_rule.fee_bps)),
            ("slippage_bps", str(r.spec.execution_rule.slippage_bps)),
            ("min_order_notional", str(r.spec.execution_rule.min_order_notional)),
            ("min_qty", str(r.spec.execution_rule.min_qty)),
            ("qty_step", str(r.spec.execution_rule.qty_step)),
            ("min_weight_delta", str(r.spec.execution_rule.min_weight_delta)),
            ("availability_mode", r.spec.availability_mode.value),
            ("annual_risk_free_rate", str(r.spec.annual_risk_free_rate)),
        ]

    base_map = dict(_base_conditions(base))
    for other in recs:
        if other.experiment_id == base.experiment_id:
            continue
        other_ok = True
        for field_name, other_val in _base_conditions(other):
            base_val = base_map[field_name]
            if other_val != base_val:
                other_ok = False
                mismatches.append(
                    ComparisonMismatchWarning(
                        field=field_name,
                        baseline_value=base_val,
                        other_value=other_val,
                        other_experiment_id=other.experiment_id,
                        message=(
                            f"Comparison mismatch on '{field_name}' for {other.experiment_id} "
                            f"({other.spec.strategy_id}): baseline={base_val}, candidate={other_val}"
                        ),
                    )
                )
        matched_flags[other.experiment_id] = other_ok

    ranked = sorted(
        recs,
        key=lambda r: (
            _rank_key(r, rank_by)[0],
            -_rank_key(r, rank_by)[1],
            -_rank_key(r, rank_by)[2],
            r.experiment_id,
        ),
    )

    rows = tuple(
        StrategyComparisonRow(
            rank=idx + 1,
            experiment_id=rec.experiment_id,
            experiment_name=rec.spec.experiment_name,
            strategy_id=rec.spec.strategy_id,
            strategy_version=rec.spec.strategy_version,
            config_hash=rec.spec.strategy_config_hash,
            is_fair_baseline_match=matched_flags[rec.experiment_id],
            initial_cash=rec.spec.initial_cash,
            cumulative_return=rec.report.returns.cumulative_return,
            annualized_return=rec.report.returns.annualized_return,
            max_drawdown=rec.report.drawdown.max_drawdown,
            sharpe_ratio=rec.report.ratios.sharpe_ratio,
            sortino_ratio=rec.report.ratios.sortino_ratio,
            calmar_ratio=rec.report.ratios.calmar_ratio,
            completed_trade_count=rec.report.trades.completed_trade_count,
            win_rate=rec.report.trades.win_rate,
            profit_factor=rec.report.trades.profit_factor,
            total_execution_costs=rec.report.trades.cost_attribution.total_execution_costs,
        )
        for idx, rec in enumerate(ranked)
    )

    warnings: list[str] = []
    if mismatches:
        warnings.append(
            f"Comparison conditions do not match across {len(mismatches)} field(s); "
            "ranking across mismatched periods, capital, snapshots, or cost rules can be misleading."
        )

    return StrategyComparisonReport(
        baseline_experiment_id=base.experiment_id,
        rank_by=rank_by,
        fair_comparison=len(mismatches) == 0,
        mismatches=tuple(mismatches),
        warnings=tuple(warnings),
        rows=rows,
    )


def run_fair_strategy_comparison(
    candles: Sequence[Candle],
    strategies: Sequence[PureStrategy],
    market: Market,
    timeframe: Timeframe,
    *,
    experiment_prefix: str = "cmp",
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode | None = None,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    snapshot_id: str | None = None,
    snapshot_sha256: str | None = None,
    annual_risk_free_rate: Decimal = _ZERO,
    rank_by: str = "cumulative_return",
    ledger: InMemoryExperimentLedger | None = None,
) -> tuple[StrategyComparisonReport, tuple[ExperimentRecord, ...]]:
    """Run multiple strategies under guaranteed identical period, capital, fees, and mode."""
    strat_list = tuple(strategies)
    if len(strat_list) < 2:
        raise ValidationError("run_fair_strategy_comparison requires at least 2 strategies")

    # Enforce uniform availability_mode across strategies when none is explicitly forced.
    effective_mode = (
        availability_mode
        if availability_mode is not None
        else strat_list[0].config.availability_mode
    )
    records = tuple(
        run_reproducible_experiment(
            candles,
            strat,
            market,
            timeframe,
            experiment_name=f"{experiment_prefix}:{strat.config.strategy_id}:{strat.config.config_hash[:8]}",
            initial_cash=initial_cash,
            execution_rule=execution_rule,
            availability_mode=effective_mode,
            observed_at_by_open_time=observed_at_by_open_time,
            snapshot_id=snapshot_id,
            snapshot_sha256=snapshot_sha256,
            annual_risk_free_rate=annual_risk_free_rate,
            ledger=ledger,
        )
        for strat in strat_list
    )
    report = compare_experiment_records(records, baseline_index=0, rank_by=rank_by)
    return report, records
