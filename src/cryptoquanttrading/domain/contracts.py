"""Ports for future adapters; Phase 0 intentionally has no live exchange I/O."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

from cryptoquanttrading.domain.models import Candle, Market, Timeframe


class MarketDataSource(Protocol):
    """Obtain raw normalized candles on [start, end), with UTC timestamps."""

    def fetch_candles(
        self, market: Market, timeframe: Timeframe, start: datetime, end: datetime
    ) -> Sequence[Candle]: ...


class CandleStore(Protocol):
    """Persist candles and query immutable point-in-time snapshots."""

    def save(self, candles: Sequence[Candle]) -> int: ...

    def load(
        self, snapshot_id: str, market: Market, timeframe: Timeframe
    ) -> Sequence[Candle]: ...


@runtime_checkable
class TargetPosition(Protocol):
    """Strategy output: spot long exposure fraction 0..1 at a known UTC time."""

    @property
    def known_at(self) -> datetime: ...

    @property
    def weight(self) -> Decimal: ...


@runtime_checkable
class Strategy(Protocol):
    """Pure strategy. Its implementation must not perform data fetching or order execution."""

    def generate(self, available_candles: Sequence[Candle]) -> TargetPosition | None: ...
