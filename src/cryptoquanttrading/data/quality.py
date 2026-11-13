"""Strict candle-range quality checks. Never synthesize missing prices."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
    is_candle_available,
)
from cryptoquanttrading.errors import DataIntegrityError, ValidationError

MAX_EXPECTED_BARS = 2_000_000


@dataclass(frozen=True, slots=True)
class MissingRange:
    start: datetime
    end: datetime
    count: int

    def as_dict(self) -> dict[str, object]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat(), "count": self.count}


@dataclass(frozen=True, slots=True)
class QualityReport:
    expected_count: int
    actual_count: int
    missing_count: int
    missing_ranges: tuple[MissingRange, ...]

    @property
    def complete(self) -> bool:
        return self.missing_count == 0 and self.actual_count == self.expected_count

    def as_dict(self) -> dict[str, object]:
        return {
            "expected_count": self.expected_count,
            "actual_count": self.actual_count,
            "missing_count": self.missing_count,
            "complete": self.complete,
            "missing_ranges": [gap.as_dict() for gap in self.missing_ranges],
        }


def validate_range(start: datetime, end: datetime, timeframe: Timeframe) -> int:
    _utc_aware(start, "start")
    _utc_aware(end, "end")
    if not isinstance(timeframe, Timeframe):
        raise ValidationError("timeframe must be a Timeframe")
    if end <= start:
        raise ValidationError("end must be strictly after start")
    seconds = int(timeframe.duration.total_seconds())
    if start.timestamp() % seconds or end.timestamp() % seconds:
        raise ValidationError("range must align with UTC timeframe boundaries")
    count = int((end - start) / timeframe.duration)
    if count > MAX_EXPECTED_BARS:
        raise ValidationError(f"requested range exceeds {MAX_EXPECTED_BARS} candles")
    return count


def inspect_candles(
    market: Market,
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    candles: Sequence[Candle],
) -> QualityReport:
    expected = validate_range(start, end, timeframe)
    seen: set[datetime] = set()
    for candle in candles:
        if candle.market != market or candle.timeframe != timeframe:
            raise DataIntegrityError("candle belongs to a different market or timeframe")
        if not start <= candle.open_time < end:
            raise DataIntegrityError("candle timestamp falls outside requested interval")
        if candle.open_time in seen:
            raise DataIntegrityError("duplicate candle timestamp detected")
        seen.add(candle.open_time)

    ordered = sorted(seen)
    gaps: list[MissingRange] = []
    cursor = start
    missing = 0
    for opened in [*ordered, end]:
        if opened > cursor:
            count = int((opened - cursor) / timeframe.duration)
            gaps.append(MissingRange(cursor, opened, count))
            missing += count
        cursor = opened + timeframe.duration
    return QualityReport(expected, len(ordered), missing, tuple(gaps))


def filter_available_candles(
    candles: Sequence[Candle],
    as_of: datetime,
    *,
    mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
) -> tuple[Candle, ...]:
    """Filter out future/unobserved candles for point-in-time replay."""
    _utc_aware(as_of, "as_of")
    if not isinstance(mode, AvailabilityMode):
        raise ValidationError("mode must be an AvailabilityMode")
    eligible = [
        candle
        for candle in candles
        if is_candle_available(
            candle,
            as_of,
            mode=mode,
            observed_at=(
                observed_at_by_open_time.get(candle.open_time)
                if observed_at_by_open_time is not None
                else None
            ),
        )
    ]
    return tuple(sorted(eligible, key=lambda candle: candle.open_time))
