"""Sequential Walk-Forward, untouched final holdout split, and parameter/cost sensitivity (P6-D)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType

from cryptoquanttrading.core.analytics import MetricValue, PerformanceReport
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research.experiments import (
    build_registered_strategy,
    compute_candles_digest,
    run_reproducible_experiment,
)
from cryptoquanttrading.core.research.grid_search import (
    GridSearchBudget,
    run_bounded_grid_search,
)
from cryptoquanttrading.core.strategies import StrategyRegistry
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Market, Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class WalkForwardFoldResult:
    """Single non-overlapping walk-forward fold tuning on train and scoring unseen OOS."""

    fold_index: int
    train_start: datetime
    train_end: datetime
    train_bar_count: int
    oos_start: datetime
    oos_end: datetime
    oos_bar_count: int
    search_id: str
    selected_parameters: Mapping[str, object] | None
    in_sample_cumulative_return: MetricValue
    oos_cumulative_return: MetricValue
    oos_max_drawdown: MetricValue
    oos_sharpe_ratio: MetricValue
    oos_report: PerformanceReport | None
    note: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "fold_index": self.fold_index,
            "train_start": self.train_start.isoformat(),
            "train_end": self.train_end.isoformat(),
            "train_bar_count": self.train_bar_count,
            "oos_start": self.oos_start.isoformat(),
            "oos_end": self.oos_end.isoformat(),
            "oos_bar_count": self.oos_bar_count,
            "search_id": self.search_id,
            "selected_parameters": (
                {
                    k: str(v) if isinstance(v, Decimal) else v
                    for k, v in self.selected_parameters.items()
                }
                if self.selected_parameters is not None
                else None
            ),
            "in_sample_cumulative_return": self.in_sample_cumulative_return.as_dict(),
            "oos_cumulative_return": self.oos_cumulative_return.as_dict(),
            "oos_max_drawdown": self.oos_max_drawdown.as_dict(),
            "oos_sharpe_ratio": self.oos_sharpe_ratio.as_dict(),
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class SensitivityCell:
    """Single cell in parameter × cost sensitivity matrix."""

    variant_index: int
    parameters: Mapping[str, object]
    fee_bps: Decimal
    slippage_bps: Decimal
    cumulative_return: Decimal
    max_drawdown: Decimal
    sharpe_ratio: MetricValue
    completed_trade_count: int

    def as_dict(self) -> dict[str, object]:
        return {
            "variant_index": self.variant_index,
            "parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.parameters.items()
            },
            "fee_bps": str(self.fee_bps),
            "slippage_bps": str(self.slippage_bps),
            "cumulative_return": str(self.cumulative_return),
            "max_drawdown": str(self.max_drawdown),
            "sharpe_ratio": self.sharpe_ratio.as_dict(),
            "completed_trade_count": self.completed_trade_count,
        }


@dataclass(frozen=True, slots=True)
class SensitivityReport:
    """Joint parameter perturbation & fee/slippage sensitivity diagnostic."""

    strategy_id: str
    data_digest: str
    cell_count: int
    min_cumulative_return: Decimal
    max_cumulative_return: Decimal
    return_spread: Decimal
    positive_cell_fraction: Decimal
    cells: tuple[SensitivityCell, ...]
    stability_warning: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "data_digest": self.data_digest,
            "cell_count": self.cell_count,
            "min_cumulative_return": str(self.min_cumulative_return),
            "max_cumulative_return": str(self.max_cumulative_return),
            "return_spread": str(self.return_spread),
            "positive_cell_fraction": str(self.positive_cell_fraction),
            "cells": [c.as_dict() for c in self.cells],
            "stability_warning": self.stability_warning,
        }


@dataclass(frozen=True, slots=True)
class WalkForwardReport:
    """Complete walk-forward, untouched holdout, and sensitivity validation summary."""

    strategy_id: str
    development_data_digest: str
    development_start: datetime
    development_end: datetime
    development_bar_count: int
    holdout_untouched_during_search: bool
    holdout_data_digest: str | None
    holdout_start: datetime | None
    holdout_end: datetime | None
    holdout_bar_count: int
    folds: tuple[WalkForwardFoldResult, ...]
    evaluated_oos_folds: int
    positive_oos_folds: int
    compounded_oos_return: MetricValue
    mean_oos_return: MetricValue
    locked_holdout_parameters: Mapping[str, object] | None
    holdout_report: PerformanceReport | None
    sensitivity: SensitivityReport | None
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "development_data_digest": self.development_data_digest,
            "development_start": self.development_start.isoformat(),
            "development_end": self.development_end.isoformat(),
            "development_bar_count": self.development_bar_count,
            "holdout_untouched_during_search": self.holdout_untouched_during_search,
            "holdout_data_digest": self.holdout_data_digest,
            "holdout_start": self.holdout_start.isoformat() if self.holdout_start else None,
            "holdout_end": self.holdout_end.isoformat() if self.holdout_end else None,
            "holdout_bar_count": self.holdout_bar_count,
            "folds": [f.as_dict() for f in self.folds],
            "evaluated_oos_folds": self.evaluated_oos_folds,
            "positive_oos_folds": self.positive_oos_folds,
            "compounded_oos_return": self.compounded_oos_return.as_dict(),
            "mean_oos_return": self.mean_oos_return.as_dict(),
            "locked_holdout_parameters": (
                {
                    k: str(v) if isinstance(v, Decimal) else v
                    for k, v in self.locked_holdout_parameters.items()
                }
                if self.locked_holdout_parameters is not None
                else None
            ),
            "holdout_report": (
                self.holdout_report.as_dict(include_series=False)
                if self.holdout_report is not None
                else None
            ),
            "sensitivity": self.sensitivity.as_dict() if self.sensitivity is not None else None,
            "warnings": list(self.warnings),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)


def _split_development_and_holdout(
    ordered_candles: tuple[Candle, ...],
    holdout_bars: int,
) -> tuple[tuple[Candle, ...], tuple[Candle, ...]]:
    if isinstance(holdout_bars, bool) or holdout_bars < 0:
        raise ValidationError("holdout_bars must be an integer >= 0")
    if holdout_bars >= len(ordered_candles):
        raise ValidationError("holdout_bars must be strictly smaller than total candle count")
    if holdout_bars == 0:
        return ordered_candles, ()
    cutoff = len(ordered_candles) - holdout_bars
    dev = ordered_candles[:cutoff]
    holdout = ordered_candles[cutoff:]
    if dev[-1].close_time > holdout[0].open_time:
        raise ValidationError("holdout segment overlaps development timestamps")
    return dev, holdout


def run_sensitivity_analysis(
    candles: Sequence[Candle],
    strategy_id: str,
    parameter_variants: Sequence[Mapping[str, object]],
    market: Market,
    timeframe: Timeframe,
    *,
    cost_pairs: Sequence[tuple[Decimal, Decimal]] = (
        (Decimal("0"), Decimal("0")),
        (Decimal("10"), Decimal("5")),
        (Decimal("20"), Decimal("10")),
    ),
    max_weight: Decimal = _ONE,
    initial_cash: Decimal = Decimal("10000"),
    base_execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    annual_risk_free_rate: Decimal = _ZERO,
    registry: StrategyRegistry | None = None,
) -> SensitivityReport:
    """Evaluate stability across neighboring strategy parameters and fee/slippage regimes."""
    variants = tuple(parameter_variants)
    if not variants:
        raise ValidationError("parameter_variants cannot be empty")
    if not cost_pairs:
        raise ValidationError("cost_pairs cannot be empty")

    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    data_digest = compute_candles_digest(ordered)
    base_rule = base_execution_rule if base_execution_rule is not None else ExecutionRule()

    cells: list[SensitivityCell] = []
    for v_idx, raw_params in enumerate(variants):
        clean_params = MappingProxyType(dict(sorted(raw_params.items())))
        strat = build_registered_strategy(
            strategy_id,
            parameters=clean_params,
            max_weight=max_weight,
            availability_mode=availability_mode,
            registry=registry,
        )
        for fee_bps, slip_bps in cost_pairs:
            rule = ExecutionRule(
                fee_bps=fee_bps,
                slippage_bps=slip_bps,
                min_order_notional=base_rule.min_order_notional,
                min_qty=base_rule.min_qty,
                qty_step=base_rule.qty_step,
                min_weight_delta=base_rule.min_weight_delta,
                fill_on_next_open=base_rule.fill_on_next_open,
            )
            rec = run_reproducible_experiment(
                ordered,
                strat,
                market,
                timeframe,
                experiment_name=f"sens:{strategy_id}:v{v_idx}:f{fee_bps}:s{slip_bps}",
                initial_cash=initial_cash,
                execution_rule=rule,
                availability_mode=availability_mode,
                observed_at_by_open_time=observed_at_by_open_time,
                annual_risk_free_rate=annual_risk_free_rate,
            )
            cells.append(
                SensitivityCell(
                    variant_index=v_idx,
                    parameters=clean_params,
                    fee_bps=fee_bps,
                    slippage_bps=slip_bps,
                    cumulative_return=rec.report.returns.cumulative_return,
                    max_drawdown=rec.report.drawdown.max_drawdown,
                    sharpe_ratio=rec.report.ratios.sharpe_ratio,
                    completed_trade_count=rec.report.trades.completed_trade_count,
                )
            )

    rets = [c.cumulative_return for c in cells]
    min_r = min(rets)
    max_r = max(rets)
    pos_frac = Decimal(sum(1 for r in rets if r > _ZERO)) / Decimal(len(cells))
    warn: str | None = None
    if pos_frac < Decimal("0.5"):
        warn = (
            f"Fragility warning: only {pos_frac:.2%} of parameter/cost sensitivity cells "
            "remained profitable."
        )

    return SensitivityReport(
        strategy_id=strategy_id,
        data_digest=data_digest,
        cell_count=len(cells),
        min_cumulative_return=min_r,
        max_cumulative_return=max_r,
        return_spread=max_r - min_r,
        positive_cell_fraction=pos_frac,
        cells=tuple(cells),
        stability_warning=warn,
    )


def _select_majority_or_latest_params(
    folds: Sequence[WalkForwardFoldResult],
) -> Mapping[str, object] | None:
    winners = [f.selected_parameters for f in folds if f.selected_parameters is not None]
    if not winners:
        return None
    counts = Counter(json.dumps({k: str(v) if isinstance(v, Decimal) else v for k, v in w.items()}, sort_keys=True) for w in winners)
    most_common_key, _ = max(
        counts.items(),
        key=lambda kv: (kv[1], kv[0]),
    )
    for w in reversed(winners):
        serialized = json.dumps({k: str(v) if isinstance(v, Decimal) else v for k, v in w.items()}, sort_keys=True)
        if serialized == most_common_key:
            return w
    return winners[-1]


def run_walk_forward_validation(
    candles: Sequence[Candle],
    strategy_id: str,
    param_grid: Mapping[str, Sequence[object]],
    market: Market,
    timeframe: Timeframe,
    *,
    train_bars: int,
    oos_bars: int,
    holdout_bars: int = 0,
    step_bars: int | None = None,
    anchored: bool = False,
    budget: GridSearchBudget | None = None,
    rank_by: str = "cumulative_return",
    max_weight: Decimal = _ONE,
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    annual_risk_free_rate: Decimal = _ZERO,
    run_sensitivity: bool = False,
    cost_pairs: Sequence[tuple[Decimal, Decimal]] | None = None,
    registry: StrategyRegistry | None = None,
) -> WalkForwardReport:
    """Run causal walk-forward optimization on development split, then score untouched holdout."""
    if isinstance(train_bars, bool) or train_bars < 2:
        raise ValidationError("train_bars must be an integer >= 2")
    if isinstance(oos_bars, bool) or oos_bars < 2:
        raise ValidationError("oos_bars must be an integer >= 2")
    step = oos_bars if step_bars is None else step_bars
    if isinstance(step, bool) or step < 1:
        raise ValidationError("step_bars must be an integer >= 1")

    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    if not ordered:
        raise ValidationError("candles cannot be empty")

    # Separate development data from untouched final holdout FIRST; grid search only ever sees `dev`.
    dev_candles, holdout_candles = _split_development_and_holdout(ordered, holdout_bars)
    if len(dev_candles) < train_bars + oos_bars:
        raise ValidationError(
            f"development slice has {len(dev_candles)} bars, fewer than train_bars + oos_bars ({train_bars + oos_bars})"
        )

    dev_digest = compute_candles_digest(dev_candles)
    holdout_digest = compute_candles_digest(holdout_candles) if holdout_candles else None
    rule = execution_rule if execution_rule is not None else ExecutionRule()

    folds: list[WalkForwardFoldResult] = []
    fold_idx = 0
    cursor = train_bars
    while cursor + oos_bars <= len(dev_candles):
        train_start_idx = 0 if anchored else cursor - train_bars
        train_slice = dev_candles[train_start_idx:cursor]
        oos_slice = dev_candles[cursor : cursor + oos_bars]
        assert train_slice[-1].close_time <= oos_slice[0].open_time

        grid_res = run_bounded_grid_search(
            train_slice,
            strategy_id,
            param_grid,
            market,
            timeframe,
            budget=budget,
            rank_by=rank_by,
            max_weight=max_weight,
            initial_cash=initial_cash,
            execution_rule=rule,
            availability_mode=availability_mode,
            observed_at_by_open_time=observed_at_by_open_time,
            annual_risk_free_rate=annual_risk_free_rate,
            registry=registry,
        )

        if grid_res.best_candidate is None or grid_res.best_candidate.experiment_record is None:
            folds.append(
                WalkForwardFoldResult(
                    fold_index=fold_idx,
                    train_start=train_slice[0].open_time,
                    train_end=train_slice[-1].close_time,
                    train_bar_count=len(train_slice),
                    oos_start=oos_slice[0].open_time,
                    oos_end=oos_slice[-1].close_time,
                    oos_bar_count=len(oos_slice),
                    search_id=grid_res.search_id,
                    selected_parameters=None,
                    in_sample_cumulative_return=MetricValue.na("no valid candidate passed train budget gates"),
                    oos_cumulative_return=MetricValue.na("no valid candidate selected in train window"),
                    oos_max_drawdown=MetricValue.na("no valid candidate selected in train window"),
                    oos_sharpe_ratio=MetricValue.na("no valid candidate selected in train window"),
                    oos_report=None,
                    note="fold skipped OOS execution because no train candidate met budget gates",
                )
            )
        else:
            chosen_params = grid_res.best_candidate.parameters
            in_sample_ret = grid_res.best_candidate.experiment_record.report.returns.cumulative_return
            oos_strategy = build_registered_strategy(
                strategy_id,
                parameters=chosen_params,
                max_weight=max_weight,
                availability_mode=availability_mode,
                registry=registry,
            )
            oos_rec = run_reproducible_experiment(
                oos_slice,
                oos_strategy,
                market,
                timeframe,
                experiment_name=f"wf-fold-{fold_idx}-oos",
                initial_cash=initial_cash,
                execution_rule=rule,
                availability_mode=availability_mode,
                observed_at_by_open_time=observed_at_by_open_time,
                annual_risk_free_rate=annual_risk_free_rate,
            )
            folds.append(
                WalkForwardFoldResult(
                    fold_index=fold_idx,
                    train_start=train_slice[0].open_time,
                    train_end=train_slice[-1].close_time,
                    train_bar_count=len(train_slice),
                    oos_start=oos_slice[0].open_time,
                    oos_end=oos_slice[-1].close_time,
                    oos_bar_count=len(oos_slice),
                    search_id=grid_res.search_id,
                    selected_parameters=chosen_params,
                    in_sample_cumulative_return=MetricValue.of(in_sample_ret),
                    oos_cumulative_return=MetricValue.of(oos_rec.report.returns.cumulative_return),
                    oos_max_drawdown=MetricValue.of(oos_rec.report.drawdown.max_drawdown),
                    oos_sharpe_ratio=oos_rec.report.ratios.sharpe_ratio,
                    oos_report=oos_rec.report,
                )
            )
        fold_idx += 1
        cursor += step

    oos_rets = [
        f.oos_cumulative_return.value
        for f in folds
        if f.oos_cumulative_return.is_available and f.oos_cumulative_return.value is not None
    ]
    positive_oos = sum(1 for r in oos_rets if r > _ZERO)
    if oos_rets:
        comp = _ONE
        for r in oos_rets:
            comp *= _ONE + r
        comp_oos = MetricValue.of(comp - _ONE)
        mean_oos = MetricValue.of(sum(oos_rets, start=_ZERO) / Decimal(len(oos_rets)))
    else:
        comp_oos = MetricValue.na("no OOS folds produced a valid candidate evaluation")
        mean_oos = MetricValue.na("no OOS folds produced a valid candidate evaluation")

    warnings: list[str] = []
    if len(folds) < 3:
        warnings.append(
            f"Only {len(folds)} walk-forward fold(s) evaluated; OOS consistency sample is small."
        )

    locked_params = _select_majority_or_latest_params(folds)
    holdout_report: PerformanceReport | None = None
    if holdout_candles and locked_params is not None:
        # Evaluate locked parameters ONCE on untouched holdout data (never used in parameter search).
        holdout_strat = build_registered_strategy(
            strategy_id,
            parameters=locked_params,
            max_weight=max_weight,
            availability_mode=availability_mode,
            registry=registry,
        )
        holdout_rec = run_reproducible_experiment(
            holdout_candles,
            holdout_strat,
            market,
            timeframe,
            experiment_name=f"holdout-final:{strategy_id}",
            initial_cash=initial_cash,
            execution_rule=rule,
            availability_mode=availability_mode,
            observed_at_by_open_time=observed_at_by_open_time,
            annual_risk_free_rate=annual_risk_free_rate,
            tags=("untouched_holdout",),
        )
        holdout_report = holdout_rec.report
    elif holdout_candles and locked_params is None:
        warnings.append("Holdout segment preserved untouched, but no development candidate qualified.")

    sensitivity_report: SensitivityReport | None = None
    if run_sensitivity:
        unique_variants: list[Mapping[str, object]] = []
        seen_json: set[str] = set()
        for f in folds:
            if f.selected_parameters is None:
                continue
            key = json.dumps(
                {k: str(v) if isinstance(v, Decimal) else v for k, v in f.selected_parameters.items()},
                sort_keys=True,
            )
            if key not in seen_json:
                seen_json.add(key)
                unique_variants.append(f.selected_parameters)
        if unique_variants:
            sensitivity_report = run_sensitivity_analysis(
                dev_candles,
                strategy_id,
                unique_variants,
                market,
                timeframe,
                cost_pairs=cost_pairs
                or (
                    (Decimal("0"), Decimal("0")),
                    (rule.fee_bps, rule.slippage_bps),
                    (rule.fee_bps * 2, rule.slippage_bps * 2),
                ),
                max_weight=max_weight,
                initial_cash=initial_cash,
                base_execution_rule=rule,
                availability_mode=availability_mode,
                observed_at_by_open_time=observed_at_by_open_time,
                annual_risk_free_rate=annual_risk_free_rate,
                registry=registry,
            )
            if sensitivity_report.stability_warning:
                warnings.append(sensitivity_report.stability_warning)

    return WalkForwardReport(
        strategy_id=strategy_id,
        development_data_digest=dev_digest,
        development_start=dev_candles[0].open_time,
        development_end=dev_candles[-1].close_time,
        development_bar_count=len(dev_candles),
        holdout_untouched_during_search=True,
        holdout_data_digest=holdout_digest,
        holdout_start=holdout_candles[0].open_time if holdout_candles else None,
        holdout_end=holdout_candles[-1].close_time if holdout_candles else None,
        holdout_bar_count=len(holdout_candles),
        folds=tuple(folds),
        evaluated_oos_folds=len(oos_rets),
        positive_oos_folds=positive_oos,
        compounded_oos_return=comp_oos,
        mean_oos_return=mean_oos,
        locked_holdout_parameters=locked_params,
        holdout_report=holdout_report,
        sensitivity=sensitivity_report,
        warnings=tuple(warnings),
    )
