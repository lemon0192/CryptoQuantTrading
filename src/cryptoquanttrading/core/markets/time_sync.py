"""Phase 12 UTC storage, KST display formatting, and leak-free cross-market time alignment.

Pure domain module (`core/`): zero network, DB, or UI imports.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from cryptoquanttrading.core.markets.sessions import (
    TZ_SEOUL,
    CalendarOverride,
    session_open_close_utc,
)
from cryptoquanttrading.domain.instruments import CalendarCode
from cryptoquanttrading.domain.models import Candle


def ensure_utc(dt: datetime) -> datetime:
    """Normalize any datetime into timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_kst(dt: datetime) -> datetime:
    """Convert any UTC/aware datetime to Asia/Seoul (KST) for screen presentation."""
    return ensure_utc(dt).astimezone(TZ_SEOUL)


def format_kst(dt: datetime, fmt: str = "%Y-%m-%d %H:%M KST") -> str:
    """Format a UTC timestamp as Korean Standard Time for display."""
    return to_kst(dt).strftime(fmt)


def common_session_close_anchors(
    calendar_code: CalendarCode,
    dates: Sequence[date],
    *,
    overrides: CalendarOverride | None = None,
) -> tuple[datetime, ...]:
    """Compute UTC close timestamps for `dates` on `calendar_code` (handles DST & early close)."""
    anchors: list[datetime] = []
    for d in sorted(set(dates)):
        bounds = session_open_close_utc(calendar_code, d, overrides=overrides)
        if bounds is not None:
            anchors.append(bounds[1])
    return tuple(anchors)


@dataclass(frozen=True, slots=True)
class AlignedCrossMarketPoint:
    """Multi-asset observation aligned strictly at a common UTC anchor (no future leak)."""

    anchor_utc: datetime
    anchor_kst: str
    candles_by_symbol: Mapping[str, Candle]


def align_cross_market_series(
    series_by_symbol: Mapping[str, Sequence[Candle]],
    anchor_times_utc: Sequence[datetime],
    *,
    max_staleness: timedelta | None = None,
) -> tuple[AlignedCrossMarketPoint, ...]:
    """Align multi-asset candle series to common UTC anchors using only `known_at <= anchor_utc`.

    Only symbols that have at least one strictly closed/known candle at or before `anchor_utc`
    (and within `max_staleness` if provided) are included. Never leaks future bars.
    """
    if not series_by_symbol or not anchor_times_utc:
        return ()

    sorted_series: dict[str, list[Candle]] = {
        sym: sorted(bars, key=lambda c: c.known_at) for sym, bars in series_by_symbol.items()
    }
    anchors = sorted(ensure_utc(a) for a in anchor_times_utc)
    symbols = list(sorted_series.keys())
    cursors: dict[str, int] = {sym: 0 for sym in symbols}
    latest_known: dict[str, Candle] = {}
    out: list[AlignedCrossMarketPoint] = []

    for anchor in anchors:
        snapshot: dict[str, Candle] = {}
        complete = True
        for sym in symbols:
            bars = sorted_series[sym]
            idx = cursors[sym]
            while idx < len(bars) and ensure_utc(bars[idx].known_at) <= anchor:
                latest_known[sym] = bars[idx]
                idx += 1
            cursors[sym] = idx
            cand = latest_known.get(sym)
            if cand is None:
                complete = False
                break
            if max_staleness is not None and (anchor - ensure_utc(cand.known_at)) > max_staleness:
                complete = False
                break
            snapshot[sym] = cand
        if complete:
            out.append(
                AlignedCrossMarketPoint(
                    anchor_utc=anchor,
                    anchor_kst=format_kst(anchor),
                    candles_by_symbol=snapshot,
                )
            )
    return tuple(out)
