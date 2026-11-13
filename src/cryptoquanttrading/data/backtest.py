"""Application service running Phase 4 backtests over verified Parquet snapshots (P4-D)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from cryptoquanttrading.core.backtest import BacktestResult, ExecutionRule, run_backtest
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


def run_snapshot_backtest(
    catalog: SQLiteCatalog,
    snapshot_id: str,
    strategy_id: str,
    *,
    parameters: Mapping[str, object] | None = None,
    max_weight: Decimal = Decimal("1"),
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    registry: StrategyRegistry | None = None,
) -> BacktestResult:
    """Load and SHA256-verify `snapshot_id`, then execute a causal T+1 backtest."""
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

    return run_backtest(
        candles,
        strategy,
        snap_market,
        snap_timeframe,
        initial_cash=initial_cash,
        execution_rule=execution_rule,
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_by_open,
        snapshot_id=str(record["id"]),
        snapshot_sha256=str(record["parquet_sha256"]),
    )
