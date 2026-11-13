"""Deterministic research experiment provenance, versioning, and ledger contracts (P6-A)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType

from cryptoquanttrading.core.analytics import PerformanceReport, build_performance_report
from cryptoquanttrading.core.backtest import BacktestResult, ExecutionRule, run_backtest
from cryptoquanttrading.core.strategies import (
    PureStrategy,
    StrategyRegistry,
    default_strategy_registry,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
)
from cryptoquanttrading.errors import StorageError, ValidationError


def _encode_canonical(value: object) -> object:
    if isinstance(value, Decimal):
        return {"__decimal__": str(value.normalize() if value != 0 else Decimal("0"))}
    if isinstance(value, datetime):
        return {"__datetime__": value.isoformat()}
    if isinstance(value, Mapping):
        return {str(k): _encode_canonical(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_encode_canonical(item) for item in value]
    if isinstance(value, float):
        raise ValidationError("floats are disallowed in deterministic research contracts; use Decimal")
    return value


def canonical_sha256(payload: object) -> str:
    encoded = json.dumps(
        _encode_canonical(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_candles_digest(candles: Sequence[Candle]) -> str:
    """Compute canonical SHA256 digest of a candle sequence for deterministic dataset provenance."""
    ordered = sorted(candles, key=lambda c: c.open_time)
    if not ordered:
        raise ValidationError("cannot compute digest of empty candle sequence")
    rows = [
        [
            c.market.exchange.value,
            c.market.kind.value,
            c.market.symbol,
            c.timeframe.value,
            c.open_time.isoformat(),
            str(c.open),
            str(c.high),
            str(c.low),
            str(c.close),
            str(c.volume),
            c.available_at.isoformat() if c.available_at is not None else None,
        ]
        for c in ordered
    ]
    return canonical_sha256(rows)


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True, slots=True)
class ExperimentSpec:
    """Immutable provenance envelope yielding a deterministic experiment ID across identical inputs."""

    experiment_name: str
    market: Market
    timeframe: Timeframe
    data_digest: str
    strategy_id: str
    strategy_version: str
    strategy_config_hash: str
    parameters: Mapping[str, object]
    initial_cash: Decimal
    execution_rule: ExecutionRule
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION
    snapshot_id: str | None = None
    snapshot_sha256: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    annual_risk_free_rate: Decimal = Decimal("0")
    seed: int = 0
    code_version: str = "0.6.0"
    spec_hash: str = field(init=False)
    experiment_id: str = field(init=False)

    def __post_init__(self) -> None:
        _non_empty(self.experiment_name, "experiment_name")
        if not isinstance(self.market, Market):
            raise ValidationError("spec.market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("spec.timeframe must be a Timeframe")
        _non_empty(self.data_digest, "data_digest")
        _non_empty(self.strategy_id, "strategy_id")
        _non_empty(self.strategy_version, "strategy_version")
        _non_empty(self.strategy_config_hash, "strategy_config_hash")
        if not isinstance(self.execution_rule, ExecutionRule):
            raise ValidationError("spec.execution_rule must be an ExecutionRule")
        if not isinstance(self.availability_mode, AvailabilityMode):
            raise ValidationError("spec.availability_mode must be an AvailabilityMode")
        if not isinstance(self.initial_cash, Decimal) or not self.initial_cash.is_finite() or self.initial_cash <= 0:
            raise ValidationError("initial_cash must be a positive finite Decimal")
        if not isinstance(self.annual_risk_free_rate, Decimal) or not self.annual_risk_free_rate.is_finite():
            raise ValidationError("annual_risk_free_rate must be a finite Decimal")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
            raise ValidationError("seed must be an integer >= 0")
        _non_empty(self.code_version, "code_version")
        for opt_name in ("snapshot_id", "snapshot_sha256", "model_version", "prompt_version"):
            opt_val = getattr(self, opt_name)
            if opt_val is not None:
                _non_empty(opt_val, opt_name)

        clean_params = dict(sorted(self.parameters.items()))
        _encode_canonical(clean_params)
        object.__setattr__(self, "parameters", MappingProxyType(clean_params))

        canonical_payload = {
            "experiment_name": self.experiment_name,
            "market": {
                "exchange": self.market.exchange.value,
                "kind": self.market.kind.value,
                "symbol": self.market.symbol,
            },
            "timeframe": self.timeframe.value,
            "data_digest": self.data_digest,
            "snapshot_id": self.snapshot_id,
            "snapshot_sha256": self.snapshot_sha256,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "strategy_config_hash": self.strategy_config_hash,
            "parameters": clean_params,
            "initial_cash": self.initial_cash,
            "execution_rule": self.execution_rule.as_dict(),
            "availability_mode": self.availability_mode.value,
            "model_version": self.model_version,
            "prompt_version": self.prompt_version,
            "annual_risk_free_rate": self.annual_risk_free_rate,
            "seed": self.seed,
            "code_version": self.code_version,
        }
        digest = canonical_sha256(canonical_payload)
        object.__setattr__(self, "spec_hash", digest)
        object.__setattr__(self, "experiment_id", f"EXP-{digest[:12]}")

    def as_dict(self) -> dict[str, object]:
        return {
            "experiment_id": self.experiment_id,
            "spec_hash": self.spec_hash,
            "experiment_name": self.experiment_name,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "data_digest": self.data_digest,
            "snapshot_id": self.snapshot_id,
            "snapshot_sha256": self.snapshot_sha256,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "strategy_config_hash": self.strategy_config_hash,
            "parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.parameters.items()
            },
            "initial_cash": str(self.initial_cash),
            "execution_rule": self.execution_rule.as_dict(),
            "availability_mode": self.availability_mode.value,
            "model_version": self.model_version,
            "prompt_version": self.prompt_version,
            "annual_risk_free_rate": str(self.annual_risk_free_rate),
            "seed": self.seed,
            "code_version": self.code_version,
        }


@dataclass(frozen=True, slots=True)
class ExperimentRecord:
    """Immutable archived outcome of an executed deterministic research experiment."""

    spec: ExperimentSpec
    report: PerformanceReport
    result_digest: str
    recorded_at: datetime
    tags: tuple[str, ...] = ()
    notes: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.spec, ExperimentSpec):
            raise ValidationError("record.spec must be an ExperimentSpec")
        if not isinstance(self.report, PerformanceReport):
            raise ValidationError("record.report must be a PerformanceReport")
        _non_empty(self.result_digest, "result_digest")
        _utc_aware(self.recorded_at, "recorded_at")
        object.__setattr__(self, "tags", tuple(str(t) for t in self.tags))

    @property
    def experiment_id(self) -> str:
        return self.spec.experiment_id

    def as_dict(self, *, include_series: bool = False) -> dict[str, object]:
        return {
            "experiment_id": self.spec.experiment_id,
            "spec_hash": self.spec.spec_hash,
            "result_digest": self.result_digest,
            "recorded_at": self.recorded_at.isoformat(),
            "tags": list(self.tags),
            "notes": self.notes,
            "spec": self.spec.as_dict(),
            "report": self.report.as_dict(include_series=include_series),
        }


class InMemoryExperimentLedger:
    """Append-only research ledger verifying deterministic reproducibility on identical spec_hash."""

    def __init__(self) -> None:
        self._records: list[ExperimentRecord] = []
        self._by_id: dict[str, ExperimentRecord] = {}

    def record(self, entry: ExperimentRecord) -> ExperimentRecord:
        existing = self._by_id.get(entry.experiment_id)
        if existing is not None:
            if existing.result_digest != entry.result_digest:
                raise StorageError(
                    f"non-deterministic divergence detected for {entry.experiment_id}: "
                    f"{existing.result_digest} != {entry.result_digest}"
                )
            return existing
        self._by_id[entry.experiment_id] = entry
        self._records.append(entry)
        return entry

    def get(self, experiment_id: str) -> ExperimentRecord:
        rec = self._by_id.get(experiment_id)
        if rec is None:
            raise StorageError(f"experiment not found: {experiment_id}")
        return rec

    def list_records(self) -> tuple[ExperimentRecord, ...]:
        return tuple(self._records)


def compute_result_digest(report: PerformanceReport, backtest_result: BacktestResult) -> str:
    """Hash deterministic numerical outcomes of a simulation independent of wall-clock run time."""
    payload = {
        "final_equity": str(backtest_result.final_equity),
        "realized_pnl": str(backtest_result.realized_pnl),
        "unrealized_pnl": str(backtest_result.unrealized_pnl),
        "total_fees": str(backtest_result.total_fees),
        "net_pnl": str(backtest_result.net_pnl),
        "fills": [f.as_dict() for f in backtest_result.fills],
        "completed_trades": [t.as_dict() for t in backtest_result.completed_trades],
        "rejected_orders": [r.as_dict() for r in backtest_result.rejected_orders],
        "equity_curve": [p.as_dict() for p in backtest_result.equity_curve],
        "returns": report.returns.as_dict(),
        "drawdown": report.drawdown.as_dict(),
    }
    return canonical_sha256(payload)


def run_reproducible_experiment(
    candles: Sequence[Candle],
    strategy: PureStrategy,
    market: Market,
    timeframe: Timeframe,
    *,
    experiment_name: str,
    initial_cash: Decimal = Decimal("10000"),
    execution_rule: ExecutionRule | None = None,
    availability_mode: AvailabilityMode | None = None,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    snapshot_id: str | None = None,
    snapshot_sha256: str | None = None,
    model_version: str | None = None,
    prompt_version: str | None = None,
    annual_risk_free_rate: Decimal = Decimal("0"),
    seed: int = 0,
    tags: Sequence[str] = (),
    notes: str = "",
    recorded_at: datetime | None = None,
    ledger: InMemoryExperimentLedger | None = None,
) -> ExperimentRecord:
    """Run deterministic backtest + analytics report and return immutable ExperimentRecord."""
    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    if not ordered:
        raise ValidationError("candles cannot be empty")
    rule = execution_rule if execution_rule is not None else ExecutionRule()
    mode = availability_mode if availability_mode is not None else strategy.config.availability_mode
    data_digest = compute_candles_digest(ordered)

    spec = ExperimentSpec(
        experiment_name=experiment_name,
        market=market,
        timeframe=timeframe,
        data_digest=data_digest,
        strategy_id=strategy.config.strategy_id,
        strategy_version=strategy.config.strategy_version,
        strategy_config_hash=strategy.config.config_hash,
        parameters=strategy.config.parameters,
        initial_cash=initial_cash,
        execution_rule=rule,
        availability_mode=mode,
        snapshot_id=snapshot_id,
        snapshot_sha256=snapshot_sha256,
        model_version=model_version,
        prompt_version=prompt_version,
        annual_risk_free_rate=annual_risk_free_rate,
        seed=seed,
    )
    bt = run_backtest(
        ordered,
        strategy,
        market,
        timeframe,
        initial_cash=initial_cash,
        execution_rule=rule,
        availability_mode=mode,
        observed_at_by_open_time=observed_at_by_open_time,
        snapshot_id=snapshot_id,
        snapshot_sha256=snapshot_sha256,
    )
    report = build_performance_report(bt, annual_risk_free_rate=annual_risk_free_rate)
    result_digest = compute_result_digest(report, bt)
    stamp = recorded_at if recorded_at is not None else datetime.now(UTC)
    record = ExperimentRecord(
        spec=spec,
        report=report,
        result_digest=result_digest,
        recorded_at=stamp,
        tags=tuple(tags),
        notes=notes,
    )
    if ledger is not None:
        return ledger.record(record)
    return record


def build_registered_strategy(
    strategy_id: str,
    *,
    parameters: Mapping[str, object] | None = None,
    max_weight: Decimal = Decimal("1"),
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    registry: StrategyRegistry | None = None,
) -> PureStrategy:
    """Resolve a registered pure strategy cleanly inside core research workflows."""
    active_registry = registry if registry is not None else default_strategy_registry()
    return active_registry.build(
        strategy_id,
        parameters=parameters,
        max_weight=max_weight,
        availability_mode=availability_mode,
    )
