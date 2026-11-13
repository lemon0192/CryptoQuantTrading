"""Incremental, resumable read-only OHLCV import orchestration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
from cryptoquanttrading.data.quality import QualityReport, inspect_candles, validate_range
from cryptoquanttrading.domain.models import Market, Timeframe
from cryptoquanttrading.storage.catalog import SQLiteCatalog


@dataclass(frozen=True, slots=True)
class IngestResult:
    fetched_windows: int
    skipped_complete_windows: int
    received_candles: int
    inserted_candles: int
    quality: QualityReport

    def as_dict(self) -> dict[str, object]:
        return {
            "fetched_windows": self.fetched_windows,
            "skipped_complete_windows": self.skipped_complete_windows,
            "received_candles": self.received_candles,
            "inserted_candles": self.inserted_candles,
            "quality": self.quality.as_dict(),
        }


def collect(
    source: BybitKlineSource,
    catalog: SQLiteCatalog,
    market: Market,
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    *,
    page_limit: int = 1000,
    on_window: Callable[[int, int], None] | None = None,
) -> IngestResult:
    """Fetch only windows with missing bars; commit each page before moving on.

    An interrupted run keeps already committed windows, so repeated runs resume
    without duplicating candles. Intentional early/listing gaps remain visible.
    """
    validate_range(start, end, timeframe)
    if not 1 <= page_limit <= 1000:
        from cryptoquanttrading.errors import ValidationError

        raise ValidationError("page_limit must be between 1 and 1000")
    total = int((end - start) / timeframe.duration)
    cursor = start
    fetched = 0
    skipped = 0
    received = 0
    inserted = 0
    index = 0
    window_count = (total + page_limit - 1) // page_limit
    while cursor < end:
        stop = min(cursor + timeframe.duration * page_limit, end)
        expected = int((stop - cursor) / timeframe.duration)
        existing = catalog.count(market, timeframe, cursor, stop)
        if existing == expected:
            skipped += 1
        else:
            batch = source.fetch_batch(market, timeframe, cursor, stop)
            # Each window is committed separately. If a subsequent network request
            # fails, the earlier windows remain usable for an exact resume.
            inserted += catalog.save_batch(market, timeframe, batch)
            received += len(batch.candles)
            fetched += 1
        index += 1
        if on_window is not None:
            on_window(index, window_count)
        cursor = stop
    quality = inspect_candles(market, timeframe, start, end, catalog.get_candles(
        market, timeframe, start, end
    ))
    return IngestResult(fetched, skipped, received, inserted, quality)
