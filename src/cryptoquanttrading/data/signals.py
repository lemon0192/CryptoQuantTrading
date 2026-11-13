"""Application service running pure Phase 3 strategies over verified snapshots (P3-D)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation

from cryptoquanttrading.core.strategies import (
    SignalSeriesReport,
    StrategyRegistry,
    default_strategy_registry,
    evaluate_snapshot_signals,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import load_snapshot_candles

_INT_PATTERN = re.compile(r"^[+-]?\d+$")
_DEC_PATTERN = re.compile(r"^[+-]?\d+\.\d+$")


def parse_cli_parameters(pairs: Sequence[str] | None) -> dict[str, object]:
    """Parse `--param key=value` pairs strictly without converting numbers to floats."""
    if not pairs:
        return {}
    parsed: dict[str, object] = {}
    for item in pairs:
        if "=" not in item:
            raise ValidationError(f"parameter '{item}' must use key=value syntax")
        key, raw_val = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValidationError("parameter name cannot be empty")
        if raw_val.lower() == "true":
            parsed[key] = True
        elif raw_val.lower() == "false":
            parsed[key] = False
        elif _INT_PATTERN.fullmatch(raw_val):
            parsed[key] = int(raw_val)
        elif _DEC_PATTERN.fullmatch(raw_val):
            try:
                parsed[key] = Decimal(raw_val)
            except InvalidOperation as exc:
                raise ValidationError(f"invalid Decimal parameter value for '{key}'") from exc
        else:
            parsed[key] = raw_val
    return parsed


def run_snapshot_signals(
    catalog: SQLiteCatalog,
    snapshot_id: str,
    strategy_id: str,
    *,
    parameters: Mapping[str, object] | None = None,
    max_weight: Decimal = Decimal("1"),
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    as_of: datetime | None = None,
    registry: StrategyRegistry | None = None,
) -> SignalSeriesReport:
    """Verify snapshot integrity, resolve raw provenance, and evaluate a pure strategy."""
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

    return evaluate_snapshot_signals(
        candles,
        strategy,
        snap_market,
        snap_timeframe,
        snapshot_id=str(record["id"]),
        snapshot_sha256=str(record["parquet_sha256"]),
        availability_mode=availability_mode,
        observed_at_by_open_time=observed_by_open,
        as_of=as_of,
    )
