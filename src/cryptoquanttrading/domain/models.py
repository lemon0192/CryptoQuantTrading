"""Phase 0 market identifiers and immutable OHLCV candle contract."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.errors import ValidationError

_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,32}$")


class AvailabilityMode(StrEnum):
    THEORETICAL_RECONSTRUCTION = "theoretical_reconstruction"
    STRICT_OBSERVED = "strict_observed"


class Exchange(StrEnum):
    BYBIT = "bybit"
    BINANCE = "binance"


class MarketKind(StrEnum):
    SPOT = "spot"
    PERPETUAL = "perpetual"


class Timeframe(StrEnum):
    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    HOUR_1 = "1h"
    HOUR_4 = "4h"
    DAY_1 = "1d"

    @property
    def duration(self) -> timedelta:
        seconds = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
        return timedelta(seconds=seconds[self.value])


def _utc_aware(value: datetime, name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValidationError(f"{name} must be a timezone-aware UTC datetime")


def _finite_decimal(value: Decimal, name: str, *, allow_zero: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"{name} must be a finite Decimal")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValidationError(f"{name} must be {'nonnegative' if allow_zero else 'positive'}")


@dataclass(frozen=True, slots=True)
class Market:
    exchange: Exchange
    kind: MarketKind
    symbol: str

    def __post_init__(self) -> None:
        if not isinstance(self.exchange, Exchange):
            raise ValidationError("market.exchange must be an Exchange")
        if not isinstance(self.kind, MarketKind):
            raise ValidationError("market.kind must be a MarketKind")
        if not isinstance(self.symbol, str) or not _SYMBOL_PATTERN.fullmatch(self.symbol):
            raise ValidationError("market.symbol must be an uppercase normalized symbol (e.g. BTCUSDT)")


@dataclass(frozen=True, slots=True)
class Candle:
    market: Market
    timeframe: Timeframe
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    available_at: datetime | None = field(default=None)

    def __post_init__(self) -> None:
        if not isinstance(self.market, Market):
            raise ValidationError("candle.market must be a Market")
        if not isinstance(self.timeframe, Timeframe):
            raise ValidationError("candle.timeframe must be a Timeframe")
        _utc_aware(self.open_time, "open_time")
        if self.open_time.timestamp() % self.timeframe.duration.total_seconds() != 0:
            raise ValidationError("open_time must align with the timeframe boundary in UTC")
        for name in ("open", "high", "low", "close"):
            _finite_decimal(getattr(self, name), name)
        _finite_decimal(self.volume, "volume", allow_zero=True)
        if self.high < max(self.open, self.close, self.low):
            raise ValidationError("high cannot be below open, low, or close")
        if self.low > min(self.open, self.close):
            raise ValidationError("low cannot exceed open or close")
        if self.available_at is not None:
            _utc_aware(self.available_at, "available_at")
            if self.available_at < self.close_time:
                raise ValidationError("available_at cannot precede the candle close time")

    @property
    def close_time(self) -> datetime:
        """Exclusive end of candle interval; never a known close before this time."""
        return self.open_time + self.timeframe.duration

    @property
    def known_at(self) -> datetime:
        """Earliest point-in-time when a completed candle may be consumed."""
        return self.available_at or self.close_time


def effective_available_at(
    candle: Candle,
    *,
    mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at: datetime | None = None,
) -> datetime | None:
    """Return point-in-time usability timestamp under `mode`, or None if unverifiable."""
    if not isinstance(candle, Candle):
        raise ValidationError("candle must be a Candle")
    if not isinstance(mode, AvailabilityMode):
        raise ValidationError("mode must be an AvailabilityMode")
    if observed_at is not None:
        _utc_aware(observed_at, "observed_at")
    if mode is AvailabilityMode.THEORETICAL_RECONSTRUCTION:
        return candle.known_at
    if observed_at is None or observed_at < candle.close_time:
        return None
    return max(candle.known_at, observed_at)


def is_candle_available(
    candle: Candle,
    as_of: datetime,
    *,
    mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at: datetime | None = None,
) -> bool:
    """Return True only when `candle` is strictly known at or before `as_of`."""
    _utc_aware(as_of, "as_of")
    available = effective_available_at(candle, mode=mode, observed_at=observed_at)
    return available is not None and available <= as_of
