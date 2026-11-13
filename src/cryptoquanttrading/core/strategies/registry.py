"""Strategy registry and deterministic snapshot signal runner (P3-D)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType

from cryptoquanttrading.core.indicators import GapPolicy
from cryptoquanttrading.core.strategies.builtin import (
    BuyAndHoldStrategy,
    DonchianBreakoutStrategy,
    RsiMeanReversionStrategy,
    SmaCrossStrategy,
)
from cryptoquanttrading.core.strategies.contracts import (
    Observation,
    PureStrategy,
    Signal,
    _encode_json_value,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
    effective_available_at,
)
from cryptoquanttrading.errors import StrategyError, ValidationError

_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class StrategyDescriptor:
    """Immutable catalog description for a registered pure strategy."""

    strategy_id: str
    strategy_version: str
    description: str
    allowed_parameters: tuple[str, ...]
    default_parameters: Mapping[str, object]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "default_parameters",
            MappingProxyType(dict(sorted(self.default_parameters.items()))),
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "description": self.description,
            "allowed_parameters": list(self.allowed_parameters),
            "default_parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.default_parameters.items()
            },
        }


StrategyFactory = Callable[
    [Mapping[str, object], Decimal, AvailabilityMode], PureStrategy
]


@dataclass(frozen=True, slots=True)
class _Entry:
    descriptor: StrategyDescriptor
    factory: StrategyFactory


class StrategyRegistry:
    """Explicit registry preventing arbitrary unverified code injection."""

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}

    def register(
        self,
        descriptor: StrategyDescriptor,
        factory: StrategyFactory,
    ) -> None:
        if descriptor.strategy_id in self._entries:
            raise StrategyError(f"strategy already registered: {descriptor.strategy_id}")
        self._entries[descriptor.strategy_id] = _Entry(descriptor=descriptor, factory=factory)

    def list_descriptors(self) -> tuple[StrategyDescriptor, ...]:
        return tuple(
            self._entries[key].descriptor for key in sorted(self._entries)
        )

    def get(self, strategy_id: str) -> StrategyDescriptor:
        entry = self._entries.get(strategy_id)
        if entry is None:
            raise StrategyError(f"unknown strategy: {strategy_id}")
        return entry.descriptor

    def build(
        self,
        strategy_id: str,
        *,
        parameters: Mapping[str, object] | None = None,
        max_weight: Decimal = _ONE,
        availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    ) -> PureStrategy:
        entry = self._entries.get(strategy_id)
        if entry is None:
            raise StrategyError(f"unknown strategy: {strategy_id}")
        raw_params = dict(parameters) if parameters is not None else {}
        unknown = sorted(set(raw_params) - set(entry.descriptor.allowed_parameters))
        if unknown:
            raise StrategyError(
                f"unsupported parameters for '{strategy_id}': {', '.join(unknown)}"
            )
        merged: dict[str, object] = dict(entry.descriptor.default_parameters)
        merged.update(raw_params)
        return entry.factory(merged, max_weight, availability_mode)


def _gap_policy_from_mapping(params: Mapping[str, object]) -> GapPolicy:
    raw = params.get("gap_policy", GapPolicy.REJECT.value)
    if isinstance(raw, GapPolicy):
        return raw
    if isinstance(raw, str):
        try:
            return GapPolicy(raw)
        except ValueError as exc:
            raise ValidationError("parameter 'gap_policy' must be 'reject' or 'allow_gaps'") from exc
    raise ValidationError("parameter 'gap_policy' must be 'reject' or 'allow_gaps'")


def _require_decimal(value: object, name: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value)
        except Exception as exc:
            raise ValidationError(f"parameter '{name}' must be a valid Decimal") from exc
    raise ValidationError(f"parameter '{name}' must be a valid Decimal")


def _require_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"parameter '{name}' must be an integer")
    return value


def _build_buy_and_hold(
    params: Mapping[str, object], max_weight: Decimal, mode: AvailabilityMode
) -> PureStrategy:
    return BuyAndHoldStrategy(
        max_weight=max_weight,
        availability_mode=mode,
        gap_policy=_gap_policy_from_mapping(params),
    )


def _build_sma_cross(
    params: Mapping[str, object], max_weight: Decimal, mode: AvailabilityMode
) -> PureStrategy:
    return SmaCrossStrategy(
        fast_period=_require_int(params["fast_period"], "fast_period"),
        slow_period=_require_int(params["slow_period"], "slow_period"),
        max_weight=max_weight,
        availability_mode=mode,
        gap_policy=_gap_policy_from_mapping(params),
    )


def _build_donchian_breakout(
    params: Mapping[str, object], max_weight: Decimal, mode: AvailabilityMode
) -> PureStrategy:
    return DonchianBreakoutStrategy(
        entry_period=_require_int(params["entry_period"], "entry_period"),
        exit_period=_require_int(params["exit_period"], "exit_period"),
        max_weight=max_weight,
        availability_mode=mode,
        gap_policy=_gap_policy_from_mapping(params),
    )


def _build_rsi_mean_reversion(
    params: Mapping[str, object], max_weight: Decimal, mode: AvailabilityMode
) -> PureStrategy:
    return RsiMeanReversionStrategy(
        period=_require_int(params["period"], "period"),
        oversold=_require_decimal(params["oversold"], "oversold"),
        overbought=_require_decimal(params["overbought"], "overbought"),
        max_weight=max_weight,
        availability_mode=mode,
        gap_policy=_gap_policy_from_mapping(params),
    )


def default_strategy_registry() -> StrategyRegistry:
    """Return a fresh registry populated with audited Phase 3 built-in strategies."""
    registry = StrategyRegistry()
    registry.register(
        StrategyDescriptor(
            strategy_id=BuyAndHoldStrategy.STRATEGY_ID,
            strategy_version=BuyAndHoldStrategy.STRATEGY_VERSION,
            description="Baseline spot Long exposure whenever a closed bar exists.",
            allowed_parameters=("gap_policy",),
            default_parameters={"gap_policy": GapPolicy.REJECT.value},
        ),
        _build_buy_and_hold,
    )
    registry.register(
        StrategyDescriptor(
            strategy_id=SmaCrossStrategy.STRATEGY_ID,
            strategy_version=SmaCrossStrategy.STRATEGY_VERSION,
            description="Fast vs slow SMA crossover spot Long/Flat strategy.",
            allowed_parameters=("fast_period", "slow_period", "gap_policy"),
            default_parameters={
                "fast_period": 10,
                "slow_period": 20,
                "gap_policy": GapPolicy.REJECT.value,
            },
        ),
        _build_sma_cross,
    )
    registry.register(
        StrategyDescriptor(
            strategy_id=DonchianBreakoutStrategy.STRATEGY_ID,
            strategy_version=DonchianBreakoutStrategy.STRATEGY_VERSION,
            description="Prior N-bar Donchian high breakout / M-bar low exit strategy.",
            allowed_parameters=("entry_period", "exit_period", "gap_policy"),
            default_parameters={
                "entry_period": 20,
                "exit_period": 10,
                "gap_policy": GapPolicy.REJECT.value,
            },
        ),
        _build_donchian_breakout,
    )
    registry.register(
        StrategyDescriptor(
            strategy_id=RsiMeanReversionStrategy.STRATEGY_ID,
            strategy_version=RsiMeanReversionStrategy.STRATEGY_VERSION,
            description="Wilder RSI oversold entry / overbought exit Long/Flat strategy.",
            allowed_parameters=("period", "oversold", "overbought", "gap_policy"),
            default_parameters={
                "period": 14,
                "oversold": Decimal("30"),
                "overbought": Decimal("70"),
                "gap_policy": GapPolicy.REJECT.value,
            },
        ),
        _build_rsi_mean_reversion,
    )
    return registry


@dataclass(frozen=True, slots=True)
class SignalSeriesReport:
    """Versioned, reproducible output of evaluating a strategy on a snapshot."""

    strategy_id: str
    strategy_version: str
    config_hash: str
    market: Market
    timeframe: Timeframe
    availability_mode: AvailabilityMode
    snapshot_id: str | None
    snapshot_sha256: str | None
    parameters: Mapping[str, object]
    signals: tuple[Signal, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "parameters", MappingProxyType(dict(self.parameters)))

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "config_hash": self.config_hash,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "availability_mode": self.availability_mode.value,
            "snapshot_id": self.snapshot_id,
            "snapshot_sha256": self.snapshot_sha256,
            "parameters": _encode_json_value(self.parameters),
            "signal_count": len(self.signals),
            "signals": [sig.as_dict() for sig in self.signals],
        }


def evaluate_snapshot_signals(
    candles: Sequence[Candle],
    strategy: PureStrategy,
    market: Market,
    timeframe: Timeframe,
    *,
    snapshot_id: str | None = None,
    snapshot_sha256: str | None = None,
    availability_mode: AvailabilityMode | None = None,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
    as_of: datetime | None = None,
) -> SignalSeriesReport:
    """Run `strategy` sequentially at each bar's point-in-time availability or single `as_of`."""
    mode = (
        availability_mode
        if availability_mode is not None
        else strategy.config.availability_mode
    )
    ordered = tuple(sorted(candles, key=lambda c: c.open_time))

    signals: list[Signal] = []
    if as_of is not None:
        _utc_aware(as_of, "as_of")
        obs = Observation.slice_available(
            market=market,
            timeframe=timeframe,
            as_of=as_of,
            candles=ordered,
            availability_mode=mode,
            observed_at_by_open_time=observed_at_by_open_time,
            snapshot_id=snapshot_id,
        )
        sig = strategy.evaluate(obs)
        if sig.target_weight > strategy.config.max_weight:
            raise StrategyError("strategy returned weight exceeding configured max_weight")
        signals.append(sig)
    else:
        checkpoints: set[datetime] = set()
        for candle in ordered:
            obs_t = (
                observed_at_by_open_time.get(candle.open_time)
                if observed_at_by_open_time is not None
                else None
            )
            avail = effective_available_at(candle, mode=mode, observed_at=obs_t)
            if avail is not None:
                checkpoints.add(avail)
        for checkpoint in sorted(checkpoints):
            obs = Observation.slice_available(
                market=market,
                timeframe=timeframe,
                as_of=checkpoint,
                candles=ordered,
                availability_mode=mode,
                observed_at_by_open_time=observed_at_by_open_time,
                snapshot_id=snapshot_id,
            )
            sig = strategy.evaluate(obs)
            if sig.target_weight > strategy.config.max_weight:
                raise StrategyError("strategy returned weight exceeding configured max_weight")
            signals.append(sig)

    return SignalSeriesReport(
        strategy_id=strategy.config.strategy_id,
        strategy_version=strategy.config.strategy_version,
        config_hash=strategy.config.config_hash,
        market=market,
        timeframe=timeframe,
        availability_mode=mode,
        snapshot_id=snapshot_id,
        snapshot_sha256=snapshot_sha256,
        parameters=dict(strategy.config.parameters),
        signals=tuple(signals),
    )
