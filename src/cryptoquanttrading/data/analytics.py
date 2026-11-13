"""Application service producing Phase 5 JSON/CSV performance & stress reports from snapshots (P5-D)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.core.analytics import (
    CostScenarioSpec,
    PerformanceReport,
    build_performance_report,
    run_cost_stress_report,
)
from cryptoquanttrading.core.backtest import ExecutionRule, run_backtest
from cryptoquanttrading.core.strategies import StrategyRegistry, default_strategy_registry
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import load_snapshot_candles


def run_snapshot_report(
    catalog: SQLiteCatalog,
    snapshot_id: str,
    strategy_id: str,
    *,
    parameters: Mapping[str, object] | None = None,
    max_weight: Decimal = Decimal("1"),
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    annual_risk_free_rate: Decimal = Decimal("0"),
    include_stress: bool = False,
    scenarios: Sequence[CostScenarioSpec] | None = None,
    registry: StrategyRegistry | None = None,
) -> PerformanceReport:
    """Verify snapshot SHA256, run causal backtest, and return Phase 5 performance report."""
    active_registry = registry if registry is not None else default_strategy_registry()
    strategy = active_registry.build(
        strategy_id,
        parameters=parameters,
        max_weight=max_weight,
        availability_mode=availability_mode,
    )
    record, candles, observed_by_open = load_snapshot_candles(catalog, snapshot_id)
    snap_market = Market(
        Exchange(str(record["exchange"])),
        MarketKind(str(record["kind"])),
        str(record["symbol"]),
    )
    snap_timeframe = Timeframe(str(record["timeframe"]))
    rule = execution_rule if execution_rule is not None else ExecutionRule()

    if include_stress:
        return run_cost_stress_report(
            candles,
            strategy,
            snap_market,
            snap_timeframe,
            initial_cash=initial_cash,
            base_execution_rule=rule,
            scenarios=scenarios,
            availability_mode=availability_mode,
            observed_at_by_open_time=observed_by_open,
            snapshot_id=str(record["id"]),
            snapshot_sha256=str(record["parquet_sha256"]),
            annual_risk_free_rate=annual_risk_free_rate,
        )

    bt = run_backtest(
        candles,
        strategy,
        snap_market,
        snap_timeframe,
        initial_cash=initial_cash,
        execution_rule=rule,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_by_open,
        snapshot_id=str(record["id"]),
        snapshot_sha256=str(record["parquet_sha256"]),
    )
    return build_performance_report(bt, annual_risk_free_rate=annual_risk_free_rate)


def export_report_files(
    report: PerformanceReport,
    output_dir: Path,
    *,
    prefix: str = "report",
) -> dict[str, Path]:
    """Write JSON + self-contained CSV reports into `output_dir` and return generated paths."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    json_path = output_dir / f"{prefix}.json"
    json_path.write_text(report.to_json(), encoding="utf-8")
    written["json"] = json_path

    summary_path = output_dir / f"{prefix}_summary.csv"
    summary_path.write_text(report.to_summary_csv(), encoding="utf-8")
    written["summary_csv"] = summary_path

    equity_path = output_dir / f"{prefix}_equity.csv"
    equity_path.write_text(report.to_equity_csv(), encoding="utf-8")
    written["equity_csv"] = equity_path

    trades_path = output_dir / f"{prefix}_trades.csv"
    trades_path.write_text(report.to_trades_csv(), encoding="utf-8")
    written["trades_csv"] = trades_path

    if report.stress_scenarios:
        stress_path = output_dir / f"{prefix}_stress.csv"
        stress_path.write_text(report.to_stress_csv(), encoding="utf-8")
        written["stress_csv"] = stress_path

    return written
