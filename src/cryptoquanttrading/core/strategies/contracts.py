"""Immutable point-in-time strategy contracts (P3-A).

All types enforce strict UTC point-in-time boundaries and purity: strategies
may only consume verified past observations and return target position signals.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from cryptoquanttrading.data.quality import filter_available_candles
from cryptoquanttrading.domain.contracts import TargetPosition as TargetPositionProtocol
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
    is_candle_available,
)
from cryptoquanttrading.errors import StrategyError, ValidationError

_STRATEGY_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_ZERO = Decimal("0")
_ONE = Decimal("1")

ParameterScalar = str | int | bool | Decimal
ParameterValue = ParameterScalar | tuple[ParameterScalar, ...]


def _validate_param_scalar(value: object, key: str) -> ParameterScalar:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValidationError(f"parameter '{key}' Decimal must be finite")
        return value
    raise ValidationError(
        f"parameter '{key}' must be str, int, bool, or finite Decimal (floats are disallowed)"
    )


def _freeze_parameters(params: Mapping[str, object] | None) -> Mapping[str, ParameterValue]:
    if params is None:
        return MappingProxyType({})
    if not isinstance(params, Mapping):
        raise ValidationError("parameters must be a mapping")
    frozen: dict[str, ParameterValue] = {}
    for raw_key, raw_value in sorted(params.items()):
        if not isinstance(raw_key, str) or not raw_key:
            raise ValidationError("parameter names must be non-empty strings")
        if isinstance(raw_value, tuple):
            frozen[raw_key] = tuple(_validate_param_scalar(v, raw_key) for v in raw_value)
        else:
            frozen[raw_key] = _validate_param_scalar(raw_value, raw_key)
    return MappingProxyType(frozen)


def _freeze_metadata(metadata: Mapping[str, object] | None) -> Mapping[str, object]:
    if metadata is None:
        return MappingProxyType({})
    if not isinstance(metadata, Mapping):
        raise ValidationError("metadata must be a mapping")
    copied: dict[str, object] = {}
    for k, v in sorted(metadata.items()):
        if not isinstance(k, str) or not k:
            raise ValidationError("metadata keys must be non-empty strings")
        if isinstance(v, list):
            copied[k] = tuple(v)
        elif isinstance(v, dict):
            copied[k] = MappingProxyType(dict(v))
        else:
            copied[k] = v
    return MappingProxyType(copied)


def _encode_json_value(value: object) -> object:
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if isinstance(value, tuple):
        return [_encode_json_value(item) for item in value]
    if isinstance(value, Mapping):
        return {str(k): _encode_json_value(v) for k, v in sorted(value.items())}
    return value


class SignalSide(StrEnum):
    FLAT = "flat"
    LONG = "long"
    HOLD = "hold"


@dataclass(frozen=True, slots=True)
class TargetPosition:
    """Concrete immutable spot long exposure fraction [0, 1] at a known UTC time."""

    known_at: datetime
    weight: Decimal

    def __post_init__(self) -> None:
        _utc_aware(self.known_at, "known_at")
        if not isinstance(self.weight, Decimal) or not self.weight.is_finite():
            raise ValidationError("weight must be a finite Decimal")
        if self.weight < _ZERO or self.weight > _ONE:
            raise ValidationError("spot target position weight must be within [0, 1]")


@dataclass(frozen=True, slots=True)
class StrategyConfig:
    """Immutable strategy identity, version, and validated parameters."""

    strategy_id: str
    strategy_version: str
    parameters: Mapping[str, ParameterValue] = field(default_factory=dict)
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION
    max_weight: Decimal = _ONE

    def __post_init__(self) -> None:
        if not isinstance(self.strategy_id, str) or not _STRATEGY_ID_PATTERN.fullmatch(
            self.strategy_id
        ):
            raise ValidationError(
                "strategy_id must be 2-64 chars matching ^[a-z0-9][a-z0-9_-]{1,63}$"
            )
        if not isinstance(self.strategy_version, str) or not self.strategy_version.strip():
            raise ValidationError("strategy_version must be a non-empty string")
        if not isinstance(self.availability_mode, AvailabilityMode):
            raise ValidationError("availability_mode must be an AvailabilityMode")
        if not isinstance(self.max_weight, Decimal) or not self.max_weight.is_finite():
            raise ValidationError("max_weight must be a finite Decimal")
        if self.max_weight <= _ZERO or self.max_weight > _ONE:
            raise ValidationError("max_weight must be in (0, 1]")
        object.__setattr__(self, "parameters", _freeze_parameters(self.parameters))

    @property
    def config_hash(self) -> str:
        payload = {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "availability_mode": self.availability_mode.value,
            "max_weight": str(self.max_weight),
            "parameters": _encode_json_value(self.parameters),
        }
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "availability_mode": self.availability_mode.value,
            "max_weight": str(self.max_weight),
            "parameters": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.parameters.items()
            },
            "config_hash": self.config_hash,
        }


@dataclass(frozen=True, slots=True)
class Observation:
    """Immutable point-in-time market view guaranteed free of future candles."""

    market: Market
    timeframe: Timeframe
    as_of: datetime
    candles: tuple[Candle, ...]
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION
    observed_at_by_open_time: Mapping[datetime, datetime] = field(default_factory=dict)
    snapshot_id: str | None = None
    _prevalidated_gaps: int | None = field(
        default=None,
        repr=False,
        compare=False,
        kw_only=True,
    )
    _session_cache: dict[object, object] | None = field(
        default=None,
        repr=False,
        compare=False,
        kw_only=True,
    )

    def __post_init__(self) -> None:
        if self._prevalidated_gaps is not None or self._session_cache is not None:
            raise ValidationError("_prevalidated_gaps is reserved for verified sequential replay")
        if not isinstance(self.market, Market):
            raise ValidationError("observation.market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("observation.timeframe must be a Timeframe")
        _utc_aware(self.as_of, "as_of")
        if not isinstance(self.availability_mode, AvailabilityMode):
            raise ValidationError("availability_mode must be an AvailabilityMode")
        if self.snapshot_id is not None and (
            not isinstance(self.snapshot_id, str) or not self.snapshot_id.strip()
        ):
            raise ValidationError("snapshot_id must be a non-empty string when provided")

        if not isinstance(self.observed_at_by_open_time, Mapping):
            raise ValidationError("observed_at_by_open_time must be a mapping")
        clean_observed: dict[datetime, datetime] = {}
        for open_t, obs_t in sorted(self.observed_at_by_open_time.items()):
            _utc_aware(open_t, "observed_at_by_open_time key")
            _utc_aware(obs_t, "observed_at_by_open_time value")
            clean_observed[open_t] = obs_t
        object.__setattr__(self, "observed_at_by_open_time", MappingProxyType(clean_observed))

        normalized = tuple(self.candles)
        previous_open: datetime | None = None
        for candle in normalized:
            if not isinstance(candle, Candle):
                raise ValidationError("observation.candles must contain Candle instances")
            if candle.market != self.market or candle.timeframe != self.timeframe:
                raise ValidationError("candle market/timeframe mismatches observation")
            if previous_open is not None and candle.open_time <= previous_open:
                raise ValidationError("observation candles must be strictly ascending by open_time")
            previous_open = candle.open_time
            observed = clean_observed.get(candle.open_time)
            if not is_candle_available(
                candle,
                self.as_of,
                mode=self.availability_mode,
                observed_at=observed,
            ):
                raise ValidationError(
                    "observation cannot contain future or unobserved candle at open_time="
                    f"{candle.open_time.isoformat()}"
                )
        object.__setattr__(self, "candles", normalized)

    @classmethod
    def slice_available(
        cls,
        market: Market,
        timeframe: Timeframe,
        as_of: datetime,
        candles: Sequence[Candle],
        *,
        availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
        snapshot_id: str | None = None,
    ) -> Observation:
        """Build an Observation by safely filtering `candles` visible at `as_of`."""
        _utc_aware(as_of, "as_of")
        eligible = filter_available_candles(
            candles,
            as_of,
            mode=availability_mode,
            observed_at_by_open_time=observed_at_by_open_time,
        )
        relevant_observed = (
            {c.open_time: observed_at_by_open_time[c.open_time] for c in eligible if c.open_time in observed_at_by_open_time}
            if observed_at_by_open_time is not None
            else {}
        )
        return cls(
            market=market,
            timeframe=timeframe,
            as_of=as_of,
            candles=eligible,
            availability_mode=availability_mode,
            observed_at_by_open_time=relevant_observed,
            snapshot_id=snapshot_id,
        )

    @classmethod
    def _from_verified_sequence(
        cls,
        *,
        market: Market,
        timeframe: Timeframe,
        as_of: datetime,
        candles: tuple[Candle, ...],
        availability_mode: AvailabilityMode,
        observed_proxy: Mapping[datetime, datetime],
        snapshot_id: str | None,
        prevalidated_gaps: int,
        session_cache: dict[object, object] | None = None,
    ) -> Observation:
        """Internal O(1) builder for sequences validated bar-by-bar by BacktestSession."""
        _utc_aware(as_of, "as_of")
        obj = object.__new__(cls)
        object.__setattr__(obj, "market", market)
        object.__setattr__(obj, "timeframe", timeframe)
        object.__setattr__(obj, "as_of", as_of)
        object.__setattr__(obj, "candles", candles)
        object.__setattr__(obj, "availability_mode", availability_mode)
        object.__setattr__(obj, "observed_at_by_open_time", observed_proxy)
        object.__setattr__(obj, "snapshot_id", snapshot_id)
        object.__setattr__(obj, "_prevalidated_gaps", prevalidated_gaps)
        object.__setattr__(obj, "_session_cache", session_cache)
        return obj

    @property
    def latest_candle(self) -> Candle | None:
        return self.candles[-1] if self.candles else None

    @property
    def closes(self) -> tuple[Decimal, ...]:
        return tuple(c.close for c in self.candles)

    @property
    def highs(self) -> tuple[Decimal, ...]:
        return tuple(c.high for c in self.candles)

    @property
    def lows(self) -> tuple[Decimal, ...]:
        return tuple(c.low for c in self.candles)

    @property
    def opens(self) -> tuple[Decimal, ...]:
        return tuple(c.open for c in self.candles)

    @property
    def volumes(self) -> tuple[Decimal, ...]:
        return tuple(c.volume for c in self.candles)


@dataclass(frozen=True, slots=True)
class Signal:
    """Immutable strategy output that also satisfies domain TargetPosition."""

    strategy_id: str
    strategy_version: str
    market: Market
    timeframe: Timeframe
    known_at: datetime
    target_weight: Decimal
    side: SignalSide
    reason: str
    observation_as_of: datetime | None = None
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.strategy_id, str) or not _STRATEGY_ID_PATTERN.fullmatch(
            self.strategy_id
        ):
            raise ValidationError("invalid signal strategy_id")
        if not isinstance(self.strategy_version, str) or not self.strategy_version.strip():
            raise ValidationError("signal.strategy_version must be non-empty")
        if not isinstance(self.market, Market):
            raise ValidationError("signal.market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("signal.timeframe must be a Timeframe")
        _utc_aware(self.known_at, "known_at")
        if not isinstance(self.target_weight, Decimal) or not self.target_weight.is_finite():
            raise ValidationError("signal.target_weight must be a finite Decimal")
        if self.target_weight < _ZERO or self.target_weight > _ONE:
            raise ValidationError("signal.target_weight must be within [0, 1]")
        if not isinstance(self.side, SignalSide):
            raise ValidationError("signal.side must be a SignalSide")
        if self.side is SignalSide.LONG and self.target_weight == _ZERO:
            raise ValidationError("LONG signal cannot have zero target_weight")
        if self.side is SignalSide.FLAT and self.target_weight != _ZERO:
            raise ValidationError("FLAT signal must have zero target_weight")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValidationError("signal.reason must be a non-empty string")
        if self.observation_as_of is not None:
            _utc_aware(self.observation_as_of, "observation_as_of")
            if self.known_at > self.observation_as_of:
                raise ValidationError("signal.known_at cannot exceed observation_as_of")
        object.__setattr__(self, "metadata", _freeze_metadata(self.metadata))

    @property
    def weight(self) -> Decimal:
        """Implement `cryptoquanttrading.domain.contracts.TargetPosition.weight`."""
        return self.target_weight

    def to_target_position(self) -> TargetPosition:
        return TargetPosition(known_at=self.known_at, weight=self.target_weight)

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "exchange": self.market.exchange.value,
            "kind": self.market.kind.value,
            "symbol": self.market.symbol,
            "timeframe": self.timeframe.value,
            "known_at": self.known_at.isoformat(),
            "observation_as_of": (
                self.observation_as_of.isoformat()
                if self.observation_as_of is not None
                else None
            ),
            "side": self.side.value,
            "target_weight": str(self.target_weight),
            "reason": self.reason,
            "metadata": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.metadata.items()
            },
        }


@runtime_checkable
class PureStrategy(Protocol):
    """Stateless point-in-time strategy contract for research and replay."""

    @property
    def config(self) -> StrategyConfig: ...

    @property
    def required_warmup_bars(self) -> int: ...

    def evaluate(self, observation: Observation) -> Signal: ...

    def generate(self, available_candles: Sequence[Candle]) -> TargetPositionProtocol | None: ...


def generate_from_candles(
    strategy: PureStrategy, available_candles: Sequence[Candle]
) -> Signal | None:
    """Adapter bridging domain `Strategy.generate(candles)` to `PureStrategy.evaluate`."""
    ordered = sorted(available_candles, key=lambda candle: candle.open_time)
    if not ordered:
        return None
    latest = ordered[-1]
    observation = Observation(
        market=latest.market,
        timeframe=latest.timeframe,
        as_of=latest.known_at,
        candles=tuple(ordered),
    )
    signal = strategy.evaluate(observation)
    if signal.target_weight > strategy.config.max_weight:
        raise StrategyError("strategy returned weight exceeding configured max_weight")
    return signal
