"""Phase 12 split/dividend price adjustment and turnover calculation utilities.

Pure domain module (`core/`): zero network, DB, or UI imports.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo

from cryptoquanttrading.core.markets.sessions import TZ_NY, TZ_SEOUL, TZ_UTC
from cryptoquanttrading.domain.instruments import CalendarCode
from cryptoquanttrading.domain.models import Candle, Timeframe
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")


class CorporateActionType(StrEnum):
    SPLIT = "split"
    DIVIDEND = "dividend"


@dataclass(frozen=True, slots=True)
class CorporateAction:
    """Split or cash-dividend event with ex-date in the instrument's calendar."""

    ex_date: date
    action_type: CorporateActionType
    value: Decimal  # split ratio (e.g. Decimal("10") for 10-for-1) or cash dividend per share
    calendar_code: CalendarCode = CalendarCode.US_EQUITY

    def __post_init__(self) -> None:
        if not isinstance(self.value, Decimal) or not self.value.is_finite() or self.value <= _ZERO:
            raise ValidationError("corporate action value must be a positive finite Decimal")


def bar_turnover(candle: Candle) -> Decimal:
    """Compute bar traded notional/turnover (`close * volume`) invariant under stock splits."""
    return candle.close * candle.volume


def _bar_local_date(candle: Candle, calendar_code: CalendarCode) -> date:
    tz: ZoneInfo | object = TZ_UTC
    if calendar_code is CalendarCode.US_EQUITY:
        tz = TZ_NY
    elif calendar_code is CalendarCode.KR_EQUITY:
        tz = TZ_SEOUL
    ref_dt = candle.open_time + timedelta(hours=12) if candle.timeframe is Timeframe.DAY_1 else candle.open_time
    return ref_dt.astimezone(tz).date()  # type: ignore[arg-type]


def apply_corporate_actions(
    candles: Sequence[Candle],
    actions: Sequence[CorporateAction],
    *,
    as_of: datetime | None = None,
) -> tuple[Candle, ...]:
    """Backward-adjust historical OHLCV prior to each action's ex_date.

    - Only actions whose `ex_date` has already occurred relative to `as_of` (if provided) are applied
      to avoid future corporate action leakage during historical replay.
    - Stock splits divide historical OHLC by `ratio` and multiply `volume` by `ratio` so
      `close * volume` (turnover) remains continuous.
    - Cash dividends multiply historical OHLC by `(prev_close - div) / prev_close` when positive.
    """
    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    if not ordered or not actions:
        return ordered

    sorted_actions = sorted(actions, key=lambda a: a.ex_date, reverse=True)
    ref_utc = as_of.astimezone(TZ_UTC) if as_of is not None and as_of.tzinfo else (
        as_of.replace(tzinfo=TZ_UTC) if as_of is not None else None
    )

    working: list[Candle] = list(ordered)
    for act in sorted_actions:
        if ref_utc is not None:
            tz: ZoneInfo | object = (
                TZ_NY
                if act.calendar_code is CalendarCode.US_EQUITY
                else TZ_SEOUL
                if act.calendar_code is CalendarCode.KR_EQUITY
                else TZ_UTC
            )
            if ref_utc.astimezone(tz).date() < act.ex_date:  # type: ignore[arg-type]
                continue

        if act.action_type is CorporateActionType.SPLIT:
            ratio = act.value
            updated: list[Candle] = []
            for c in working:
                if _bar_local_date(c, act.calendar_code) < act.ex_date:
                    updated.append(
                        Candle(
                            market=c.market,
                            timeframe=c.timeframe,
                            open_time=c.open_time,
                            open=c.open / ratio,
                            high=c.high / ratio,
                            low=c.low / ratio,
                            close=c.close / ratio,
                            volume=c.volume * ratio,
                            available_at=c.available_at,
                        )
                    )
                else:
                    updated.append(c)
            working = updated
        else:  # DIVIDEND
            pre_bars = [c for c in working if _bar_local_date(c, act.calendar_code) < act.ex_date]
            if not pre_bars:
                continue
            prev_close = pre_bars[-1].close
            if prev_close <= act.value:
                continue
            factor = (prev_close - act.value) / prev_close
            updated = []
            for c in working:
                if _bar_local_date(c, act.calendar_code) < act.ex_date:
                    updated.append(
                        Candle(
                            market=c.market,
                            timeframe=c.timeframe,
                            open_time=c.open_time,
                            open=c.open * factor,
                            high=c.high * factor,
                            low=c.low * factor,
                            close=c.close * factor,
                            volume=c.volume,
                            available_at=c.available_at,
                        )
                    )
                else:
                    updated.append(c)
            working = updated

    return tuple(working)
