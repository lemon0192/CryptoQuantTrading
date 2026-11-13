"""Bounded Grid Search preserving full selected, rejected, and failed candidate history (P6-C)."""

from __future__ import annotations

import csv
import io
import itertools
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from cryptoquanttrading.core.analytics import MetricValue
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research.experiments import (
    ExperimentRecord,
    InMemoryExperimentLedger,
    build_registered_strategy,
    canonical_sha256,
    compute_candles_digest,
    run_reproducible_experiment,
)
from cryptoquanttrading.core.strategies import StrategyRegistry
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import CQTError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")


class CandidateStatus(StrEnum):
    SELECTED = "selected"
    REJECTED = "rejected"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class GridSearchBudget:
    """Hard candidate limit and acceptance gates guarding against unbounded optimization."""

    max_candidates: int = 50
    min_completed_trades: int = 1
    max_allowed_drawdown: Decimal | None = None
    require_positive_net_return: bool = False
    overfitting_caution_threshold: int = 8

    def __post_init__(self) -> None:
        if isinstance(self.max_candidates, bool) or self.max_candidates < 1:
            raise ValidationError("max_candidates must be an integer >= 1")
        if isinstance(self.min_completed_trades, bool) or self.min_completed_trades < 0:
            raise ValidationError("min_completed_trades must be an integer >= 0")
        if self.max_allowed_drawdown is not None:
            if (
                not isinstance(self.max_allowed_drawdown, Decimal)
                or not self.max_allowed_drawdown.is_finite()
                or self.max_allowed_drawdown <= _ZERO
                or self.max_allowed_drawdown > _ONE
            ):
                raise ValidationError("max_allowed_drawdown must be within (0, 1]")
        if isinstance(self.overfitting_caution_threshold, bool) or self.overfitting_caution_threshold < 2:
            raise ValidationError("overfitting_caution_threshold must be an integer >= 2")

    def as_dict(self) -> dict[str, object]:
        return {
            "max_candidates": self.max_candidates,
            "min_completed_trades": self.min_completed_trades,
            "max_allowed_drawdown": (
                str(self.max_allowed_drawdown) if self.max_allowed_drawdown is not None else None
            ),
            "require_positive_net_return": self.require_positive_net_return,
            "overfitting_caution_threshold": self.overfitting_caution_threshold,
        }


@dataclass(frozen=True, slots=True)
class GridCandidateRecord:
    """Full audit record for a single parameter candidate (selected, rejected, or failed)."""

    candidate_index: int
    parameters: Mapping[str, object]
    status: CandidateStatus
    score: MetricValue
    experiment_record: ExperimentRecord | None = None
    rejection_reasons: tuple[str, ...] = ()
    error_code: str | None = None
    error_message: str | None = None

    def as_dict(self) -> dict[str, object]:
        ret_str: str | None = None
        mdd_str: str | None = None
        trades_cnt: int | None = None
        exp_id: str | None = None
        if self.experiment_record is not None:
            exp_id = self.experiment_record.experiment_id
            ret_str = str(self.experiment_record.report.returns.cumulative_return)
            mdd_str = str(self.experiment_record.report.drawdown.max_drawdown)
            trades_cnt = self.experiment_record.report.trades.completed_trade_count
        return {
            "candidate_index": self.candidate_index,
            "parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.parameters.items()
            },
            "status": self.status.value,
            "score": self.score.as_dict(),
            "experiment_id": exp_id,
            "cumulative_return": ret_str,
            "max_drawdown": mdd_str,
            "completed_trade_count": trades_cnt,
            "rejection_reasons": list(self.rejection_reasons),
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


@dataclass(frozen=True, slots=True)
class GridSearchReport:
    """Bounded grid search output keeping every attempted, rejected, and failed candidate."""

    search_id: str
    strategy_id: str
    rank_by: str
    budget: GridSearchBudget
    total_candidates: int
    selected_count: int
    rejected_count: int
    failed_count: int
    best_candidate: GridCandidateRecord | None
    candidates: tuple[GridCandidateRecord, ...]
    overfitting_warning: str

    def as_dict(self) -> dict[str, object]:
        return {
            "search_id": self.search_id,
            "strategy_id": self.strategy_id,
            "rank_by": self.rank_by,
            "budget": self.budget.as_dict(),
            "total_candidates": self.total_candidates,
            "selected_count": self.selected_count,
            "rejected_count": self.rejected_count,
            "failed_count": self.failed_count,
            "best_candidate": self.best_candidate.as_dict() if self.best_candidate else None,
            "candidates": [c.as_dict() for c in self.candidates],
            "overfitting_warning": self.overfitting_warning,
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)

    def to_csv(self) -> str:
        buf = io.StringIO()
        fieldnames = [
            "candidate_index",
            "status",
            "score",
            "score_status",
            "experiment_id",
            "cumulative_return",
            "max_drawdown",
            "completed_trade_count",
            "parameters_json",
            "rejection_reasons",
            "error_code",
            "error_message",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for c in self.candidates:
            row_dict = c.as_dict()
            writer.writerow({
                "candidate_index": c.candidate_index,
                "status": c.status.value,
                "score": c.score.display,
                "score_status": c.score.status.value,
                "experiment_id": row_dict["experiment_id"] or "",
                "cumulative_return": row_dict["cumulative_return"] or "",
                "max_drawdown": row_dict["max_drawdown"] or "",
                "completed_trade_count": (
                    row_dict["completed_trade_count"]
                    if row_dict["completed_trade_count"] is not None
                    else ""
                ),
                "parameters_json": json.dumps(row_dict["parameters"], sort_keys=True),
                "rejection_reasons": "; ".join(c.rejection_reasons),
                "error_code": c.error_code or "",
                "error_message": c.error_message or "",
            })
        return buf.getvalue()


def _expand_grid(param_grid: Mapping[str, Sequence[object]]) -> tuple[Mapping[str, object], ...]:
    if not isinstance(param_grid, Mapping) or not param_grid:
        raise ValidationError("param_grid must be a non-empty mapping of parameter lists")
    keys = sorted(param_grid)
    value_lists: list[list[object]] = []
    for k in keys:
        vals = list(param_grid[k])
        if not vals:
            raise ValidationError(f"parameter '{k}' grid values cannot be empty")
        value_lists.append(vals)
    combos: list[Mapping[str, object]] = []
    for prod in itertools.product(*value_lists):
        combos.append(MappingProxyType(dict(zip(keys, prod, strict=True))))
    return tuple(combos)


def _extract_score(record: ExperimentRecord, rank_by: str) -> MetricValue:
    if rank_by == "cumulative_return":
        return MetricValue.of(record.report.returns.cumulative_return)
    if rank_by == "sharpe_ratio":
        return record.report.ratios.sharpe_ratio
    if rank_by == "calmar_ratio":
        return record.report.ratios.calmar_ratio
    if rank_by == "net_pnl":
        return MetricValue.of(record.report.returns.total_pnl)
    raise ValidationError(f"unsupported rank_by metric: {rank_by}")


def run_bounded_grid_search(
    candles: Sequence[Candle],
    strategy_id: str,
    param_grid: Mapping[str, Sequence[object]],
    market: Market,
    timeframe: Timeframe,
    *,
    budget: GridSearchBudget | None = None,
    rank_by: str = "cumulative_return",
    max_weight: Decimal = _ONE,
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    snapshot_id: str | None = None,
    snapshot_sha256: str | None = None,
    annual_risk_free_rate: Decimal = _ZERO,
    registry: StrategyRegistry | None = None,
    ledger: InMemoryExperimentLedger | None = None,
) -> GridSearchReport:
    """Run deterministic grid search strictly within budget while retaining every outcome."""
    if rank_by not in ("cumulative_return", "sharpe_ratio", "calmar_ratio", "net_pnl"):
        raise ValidationError(f"unsupported rank_by metric: {rank_by}")
    active_budget = budget if budget is not None else GridSearchBudget()
    combinations = _expand_grid(param_grid)
    if len(combinations) > active_budget.max_candidates:
        raise ValidationError(
            f"grid size {len(combinations)} exceeds max_candidates budget ({active_budget.max_candidates}); "
            "narrow parameter search space or adjust explicit GridSearchBudget"
        )

    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    data_digest = compute_candles_digest(ordered)
    rule = execution_rule if execution_rule is not None else ExecutionRule()
    search_hash = canonical_sha256({
        "strategy_id": strategy_id,
        "param_grid": {k: list(param_grid[k]) for k in sorted(param_grid)},
        "budget": active_budget.as_dict(),
        "rank_by": rank_by,
        "data_digest": data_digest,
        "initial_cash": initial_cash,
        "execution_rule": rule.as_dict(),
        "availability_mode": availability_mode.value,
    })
    search_id = f"GRID-{search_hash[:12]}"

    candidates: list[GridCandidateRecord] = []
    for idx, params in enumerate(combinations):
        try:
            strategy = build_registered_strategy(
                strategy_id,
                parameters=params,
                max_weight=max_weight,
                availability_mode=availability_mode,
                registry=registry,
            )
            rec = run_reproducible_experiment(
                ordered,
                strategy,
                market,
                timeframe,
                experiment_name=f"{search_id}:cand-{idx}",
                initial_cash=initial_cash,
                execution_rule=rule,
                availability_mode=availability_mode,
                observed_at_by_open_time=observed_at_by_open_time,
                snapshot_id=snapshot_id,
                snapshot_sha256=snapshot_sha256,
                annual_risk_free_rate=annual_risk_free_rate,
                tags=("grid_search", search_id),
                ledger=ledger,
            )
        except CQTError as exc:
            candidates.append(
                GridCandidateRecord(
                    candidate_index=idx,
                    parameters=params,
                    status=CandidateStatus.FAILED,
                    score=MetricValue.na(f"candidate execution failed: {exc.code}"),
                    error_code=exc.code,
                    error_message=str(exc),
                )
            )
            continue

        score = _extract_score(rec, rank_by)
        reject_reasons: list[str] = []
        if rec.report.trades.completed_trade_count < active_budget.min_completed_trades:
            reject_reasons.append(
                f"completed trades ({rec.report.trades.completed_trade_count}) < "
                f"min_completed_trades ({active_budget.min_completed_trades})"
            )
        if (
            active_budget.max_allowed_drawdown is not None
            and rec.report.drawdown.max_drawdown > active_budget.max_allowed_drawdown
        ):
            reject_reasons.append(
                f"max drawdown ({rec.report.drawdown.max_drawdown}) > "
                f"max_allowed_drawdown ({active_budget.max_allowed_drawdown})"
            )
        if active_budget.require_positive_net_return and rec.report.returns.cumulative_return <= _ZERO:
            reject_reasons.append("cumulative_return <= 0 while require_positive_net_return=True")
        if not score.is_available:
            reject_reasons.append(f"rank metric '{rank_by}' is N/A: {score.reason}")

        status = CandidateStatus.REJECTED if reject_reasons else CandidateStatus.SELECTED
        candidates.append(
            GridCandidateRecord(
                candidate_index=idx,
                parameters=params,
                status=status,
                score=score,
                experiment_record=rec,
                rejection_reasons=tuple(reject_reasons),
            )
        )

    selected = [c for c in candidates if c.status is CandidateStatus.SELECTED]
    rejected_cnt = sum(1 for c in candidates if c.status is CandidateStatus.REJECTED)
    failed_cnt = sum(1 for c in candidates if c.status is CandidateStatus.FAILED)

    best: GridCandidateRecord | None = None
    if selected:
        best = max(
            selected,
            key=lambda c: (
                c.score.value if c.score.value is not None else Decimal("-999999"),
                -c.candidate_index,
            ),
        )

    if len(combinations) >= active_budget.overfitting_caution_threshold:
        overfit_warn = (
            f"Multiple-testing caution: evaluated {len(combinations)} grid combinations; "
            "validate selected parameters out-of-sample before trusting performance."
        )
    else:
        overfit_warn = (
            f"Evaluated {len(combinations)} parameter combinations; verify out-of-sample robustness "
            "on untouched holdout data."
        )

    return GridSearchReport(
        search_id=search_id,
        strategy_id=strategy_id,
        rank_by=rank_by,
        budget=active_budget,
        total_candidates=len(candidates),
        selected_count=len(selected),
        rejected_count=rejected_cnt,
        failed_count=failed_cnt,
        best_candidate=best,
        candidates=tuple(candidates),
        overfitting_warning=overfit_warn,
    )
