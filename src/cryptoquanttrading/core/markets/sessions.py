"""Phase 12 market session, DST-aware calendar, holiday & manual override engine.

Pure domain module (`core/`): uses stdlib `zoneinfo` only (zero network, DB, or UI imports).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from cryptoquanttrading.domain.instruments import CalendarCode

TZ_UTC = UTC
TZ_NY = ZoneInfo("America/New_York")
TZ_SEOUL = ZoneInfo("Asia/Seoul")


class MarketSessionState(StrEnum):
    CONTINUOUS_24_7 = "continuous_24_7"
    PRE_MARKET = "pre_market"
    REGULAR = "regular"
    AFTER_HOURS = "after_hours"
    CLOSED = "closed"
    WEEKEND = "weekend"
    HOLIDAY = "holiday"


SESSION_STATE_LABELS_KO: dict[MarketSessionState, str] = {
    MarketSessionState.CONTINUOUS_24_7: "24시간 가동",
    MarketSessionState.PRE_MARKET: "프리마켓",
    MarketSessionState.REGULAR: "정규장 개장",
    MarketSessionState.AFTER_HOURS: "애프터마켓",
    MarketSessionState.CLOSED: "장 마감",
    MarketSessionState.WEEKEND: "주말 휴장",
    MarketSessionState.HOLIDAY: "공휴일 휴장",
}


@dataclass(frozen=True, slots=True)
class CalendarOverride:
    """Manual holiday / early-close / delayed-open overrides (e.g. KR temporary holidays)."""

    extra_holidays: Mapping[date, str] = field(default_factory=dict)
    removed_holidays: frozenset[date] = frozenset()
    early_closes: Mapping[date, time] = field(default_factory=dict)
    delayed_opens: Mapping[date, time] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SessionSnapshot:
    """Point-in-time market session state evaluated strictly in UTC with local/KST views."""

    calendar_code: CalendarCode
    state: MarketSessionState
    state_label: str
    is_trading_active: bool
    is_regular: bool
    local_timezone: str
    local_time_str: str
    kst_time_str: str
    as_of_utc: datetime
    holiday_name: str = ""
    early_close_reason: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "calendar_code": self.calendar_code.value,
            "state": self.state.value,
            "state_label": self.state_label,
            "is_trading_active": self.is_trading_active,
            "is_regular": self.is_regular,
            "local_timezone": self.local_timezone,
            "local_time_str": self.local_time_str,
            "kst_time_str": self.kst_time_str,
            "as_of_utc": self.as_of_utc.astimezone(TZ_UTC).isoformat(),
            "holiday_name": self.holiday_name,
            "early_close_reason": self.early_close_reason,
        }


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian Easter algorithm (valid for all modern years)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month = (h + el - 7 * m + 114) // 31
    day = ((h + el - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        last_day = date(year, 12, 31)
    else:
        last_day = date(year, month + 1, 1) - timedelta(days=1)
    offset = (last_day.weekday() - weekday) % 7
    return last_day - timedelta(days=offset)


def _observed_us_holiday(d: date) -> date:
    if d.weekday() == 5:  # Saturday -> Friday
        return d - timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> Monday
        return d + timedelta(days=1)
    return d


def us_market_holidays(year: int) -> dict[date, str]:
    """Return NYSE/NASDAQ holidays for `year`."""
    holidays: dict[date, str] = {}
    jan1 = _observed_us_holiday(date(year, 1, 1))
    if jan1.year == year:
        holidays[jan1] = "New Year's Day"
    # If next year's Jan 1 falls on Saturday, Dec 31 of `year` is observed
    next_jan1 = _observed_us_holiday(date(year + 1, 1, 1))
    if next_jan1.year == year:
        holidays[next_jan1] = "New Year's Day (Observed)"

    holidays[_nth_weekday(year, 1, 0, 3)] = "Martin Luther King Jr. Day"
    holidays[_nth_weekday(year, 2, 0, 3)] = "Washington's Birthday"
    holidays[_easter_sunday(year) - timedelta(days=2)] = "Good Friday"
    holidays[_last_weekday(year, 5, 0)] = "Memorial Day"
    if year >= 2022:
        holidays[_observed_us_holiday(date(year, 6, 19))] = "Juneteenth"
    holidays[_observed_us_holiday(date(year, 7, 4))] = "Independence Day"
    holidays[_nth_weekday(year, 9, 0, 1)] = "Labor Day"
    holidays[_nth_weekday(year, 11, 3, 4)] = "Thanksgiving Day"
    holidays[_observed_us_holiday(date(year, 12, 25))] = "Christmas Day"
    return holidays


def us_early_closes(year: int) -> dict[date, tuple[time, str]]:
    """Return standard NYSE/NASDAQ 13:00 ET early-close dates."""
    early: dict[date, tuple[time, str]] = {}
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    early[thanksgiving + timedelta(days=1)] = (time(13, 0), "Day After Thanksgiving (13:00 ET)")
    july3 = date(year, 7, 3)
    if july3.weekday() < 4:  # Mon-Thu before Friday July 4 or regular July 4
        holidays = us_market_holidays(year)
        if july3 not in holidays and date(year, 7, 4) in holidays:
            early[july3] = (time(13, 0), "Independence Day Eve (13:00 ET)")
    dec24 = date(year, 12, 24)
    if dec24.weekday() < 5:
        holidays = us_market_holidays(year)
        if dec24 not in holidays:
            early[dec24] = (time(13, 0), "Christmas Eve (13:00 ET)")
    return early


# Pre-populated KRX lunar / substitute holidays (2024-2028) + fixed rules + manual overrides
_KRX_LUNAR_AND_SPECIAL: dict[date, str] = {
    # 2025
    date(2025, 1, 27): "임시공휴일 (설 연휴)",
    date(2025, 1, 28): "설날 연휴",
    date(2025, 1, 29): "설날",
    date(2025, 1, 30): "설날 연휴",
    date(2025, 3, 3): "삼일절 대체공휴일",
    date(2025, 5, 5): "어린이날 · 부처님오신날",
    date(2025, 5, 6): "어린이날 대체공휴일",
    date(2025, 6, 3): "대통령 선거일 (임시공휴일)",
    date(2025, 10, 6): "추석",
    date(2025, 10, 7): "추석 연휴",
    date(2025, 10, 8): "추석 대체공휴일",
    # 2026
    date(2026, 2, 16): "설날 연휴",
    date(2026, 2, 17): "설날",
    date(2026, 2, 18): "설날 연휴",
    date(2026, 3, 2): "삼일절 대체공휴일",
    date(2026, 5, 24): "부처님오신날",
    date(2026, 5, 25): "부처님오신날 대체공휴일",
    date(2026, 6, 3): "지방선거일",
    date(2026, 8, 17): "광복절 대체공휴일",
    date(2026, 9, 24): "추석 연휴",
    date(2026, 9, 25): "추석",
    date(2026, 10, 5): "개천절 대체공휴일",
    # 2027
    date(2027, 2, 6): "설날 연휴",
    date(2027, 2, 8): "설날 연휴",
    date(2027, 2, 9): "설날 대체공휴일",
    date(2027, 5, 13): "부처님오신날",
    date(2027, 8, 16): "광복절 대체공휴일",
    date(2027, 9, 14): "추석 연휴",
    date(2027, 9, 15): "추석",
    date(2027, 9, 16): "추석 연휴",
    date(2027, 10, 4): "개천절 대체공휴일",
    date(2027, 10, 11): "한글날 대체공휴일",
    date(2027, 12, 27): "성탄절 대체공휴일",
}


def krx_market_holidays(year: int) -> dict[date, str]:
    """Return known KRX market closure dates (fixed + lunar/substitute + year-end)."""
    holidays: dict[date, str] = {
        date(year, 1, 1): "신정",
        date(year, 3, 1): "삼일절",
        date(year, 5, 1): "근로자의날 (KRX 휴장)",
        date(year, 5, 5): "어린이날",
        date(year, 6, 6): "현충일",
        date(year, 8, 15): "광복절",
        date(year, 10, 3): "개천절",
        date(year, 10, 9): "한글날",
        date(year, 12, 25): "성탄절",
        date(year, 12, 31): "연말 휴장일 (KRX)",
    }
    for d, label in _KRX_LUNAR_AND_SPECIAL.items():
        if d.year == year:
            holidays[d] = label
    return holidays


def _holiday_lookup(
    calendar_code: CalendarCode,
    local_date: date,
    overrides: CalendarOverride | None,
) -> str | None:
    if overrides and local_date in overrides.removed_holidays:
        return None
    if overrides and local_date in overrides.extra_holidays:
        return overrides.extra_holidays[local_date]
    if calendar_code is CalendarCode.US_EQUITY:
        return us_market_holidays(local_date.year).get(local_date)
    if calendar_code is CalendarCode.KR_EQUITY:
        return krx_market_holidays(local_date.year).get(local_date)
    if calendar_code is CalendarCode.MACRO_DAILY:
        return us_market_holidays(local_date.year).get(local_date)
    return None


def _calendar_timezone(calendar_code: CalendarCode) -> tuple[ZoneInfo | object, str]:
    if calendar_code is CalendarCode.US_EQUITY:
        return TZ_NY, "America/New_York"
    if calendar_code is CalendarCode.KR_EQUITY:
        return TZ_SEOUL, "Asia/Seoul"
    return TZ_UTC, "UTC"


def evaluate_market_session(
    calendar_code: CalendarCode,
    as_of_utc: datetime,
    *,
    overrides: CalendarOverride | None = None,
) -> SessionSnapshot:
    """Evaluate trading session state at `as_of_utc` with full DST & override handling."""
    utc_dt = as_of_utc.astimezone(TZ_UTC) if as_of_utc.tzinfo else as_of_utc.replace(tzinfo=TZ_UTC)
    kst_str = utc_dt.astimezone(TZ_SEOUL).strftime("%Y-%m-%d %H:%M KST")

    if calendar_code is CalendarCode.CRYPTO_24_7:
        return SessionSnapshot(
            calendar_code=calendar_code,
            state=MarketSessionState.CONTINUOUS_24_7,
            state_label=SESSION_STATE_LABELS_KO[MarketSessionState.CONTINUOUS_24_7],
            is_trading_active=True,
            is_regular=True,
            local_timezone="UTC",
            local_time_str=utc_dt.strftime("%Y-%m-%d %H:%M UTC"),
            kst_time_str=kst_str,
            as_of_utc=utc_dt,
        )

    tz, tz_name = _calendar_timezone(calendar_code)
    local_dt = utc_dt.astimezone(tz)  # type: ignore[arg-type]
    local_d = local_dt.date()
    local_t = local_dt.time()
    local_str = local_dt.strftime("%Y-%m-%d %H:%M")

    if local_d.weekday() >= 5:
        return SessionSnapshot(
            calendar_code=calendar_code,
            state=MarketSessionState.WEEKEND,
            state_label=SESSION_STATE_LABELS_KO[MarketSessionState.WEEKEND],
            is_trading_active=False,
            is_regular=False,
            local_timezone=tz_name,
            local_time_str=local_str,
            kst_time_str=kst_str,
            as_of_utc=utc_dt,
        )

    hol = _holiday_lookup(calendar_code, local_d, overrides)
    if hol is not None:
        return SessionSnapshot(
            calendar_code=calendar_code,
            state=MarketSessionState.HOLIDAY,
            state_label=f"휴장 ({hol})",
            is_trading_active=False,
            is_regular=False,
            local_timezone=tz_name,
            local_time_str=local_str,
            kst_time_str=kst_str,
            as_of_utc=utc_dt,
            holiday_name=hol,
        )

    if calendar_code is CalendarCode.US_EQUITY:
        pre_open = time(4, 0)
        reg_open = (
            overrides.delayed_opens[local_d]
            if overrides and local_d in overrides.delayed_opens
            else time(9, 30)
        )
        early_info = us_early_closes(local_d.year).get(local_d)
        early_reason = ""
        if overrides and local_d in overrides.early_closes:
            reg_close = overrides.early_closes[local_d]
            early_reason = f"수동 조기 폐장 ({reg_close.strftime('%H:%M')} ET)"
        elif early_info is not None:
            reg_close, early_reason = early_info
        else:
            reg_close = time(16, 0)
        after_close_dt = (
            datetime.combine(local_d, time(20, 0))
            if early_reason == ""
            else min(
                datetime.combine(local_d, time(17, 0)),
                datetime.combine(local_d, reg_close) + timedelta(hours=4),
            )
        )
        after_close = after_close_dt.time()

        if pre_open <= local_t < reg_open:
            state = MarketSessionState.PRE_MARKET
        elif reg_open <= local_t < reg_close:
            state = MarketSessionState.REGULAR
        elif reg_close <= local_t < after_close:
            state = MarketSessionState.AFTER_HOURS
        else:
            state = MarketSessionState.CLOSED
    elif calendar_code is CalendarCode.KR_EQUITY:
        pre_open = time(8, 30)
        reg_open = (
            overrides.delayed_opens[local_d]
            if overrides and local_d in overrides.delayed_opens
            else time(9, 0)
        )
        early_reason = ""
        if overrides and local_d in overrides.early_closes:
            reg_close = overrides.early_closes[local_d]
            early_reason = f"수동 조기 폐장 ({reg_close.strftime('%H:%M')} KST)"
        else:
            reg_close = time(15, 30)
        after_open = time(15, 40)
        after_close = time(18, 0)

        if pre_open <= local_t < reg_open:
            state = MarketSessionState.PRE_MARKET
        elif reg_open <= local_t < reg_close:
            state = MarketSessionState.REGULAR
        elif after_open <= local_t < after_close and early_reason == "":
            state = MarketSessionState.AFTER_HOURS
        else:
            state = MarketSessionState.CLOSED
    else:  # MACRO_DAILY
        early_reason = ""
        state = MarketSessionState.REGULAR if time(8, 0) <= local_t < time(22, 0) else MarketSessionState.CLOSED

    return SessionSnapshot(
        calendar_code=calendar_code,
        state=state,
        state_label=SESSION_STATE_LABELS_KO[state],
        is_trading_active=state in {
            MarketSessionState.REGULAR,
            MarketSessionState.PRE_MARKET,
            MarketSessionState.AFTER_HOURS,
        },
        is_regular=state is MarketSessionState.REGULAR,
        local_timezone=tz_name,
        local_time_str=local_str,
        kst_time_str=kst_str,
        as_of_utc=utc_dt,
        early_close_reason=early_reason,
    )


def session_open_close_utc(
    calendar_code: CalendarCode,
    local_date: date,
    *,
    overrides: CalendarOverride | None = None,
) -> tuple[datetime, datetime] | None:
    """Return regular-session (open_utc, close_utc) for `local_date`, or None if holiday/weekend."""
    if calendar_code is CalendarCode.CRYPTO_24_7:
        start = datetime.combine(local_date, time(0, 0), tzinfo=TZ_UTC)
        return start, start + timedelta(days=1)

    if local_date.weekday() >= 5:
        return None
    if _holiday_lookup(calendar_code, local_date, overrides) is not None:
        return None

    tz, _ = _calendar_timezone(calendar_code)
    if calendar_code is CalendarCode.US_EQUITY:
        open_t = (
            overrides.delayed_opens[local_date]
            if overrides and local_date in overrides.delayed_opens
            else time(9, 30)
        )
        if overrides and local_date in overrides.early_closes:
            close_t = overrides.early_closes[local_date]
        else:
            early_info = us_early_closes(local_date.year).get(local_date)
            close_t = early_info[0] if early_info is not None else time(16, 0)
    elif calendar_code is CalendarCode.KR_EQUITY:
        open_t = (
            overrides.delayed_opens[local_date]
            if overrides and local_date in overrides.delayed_opens
            else time(9, 0)
        )
        close_t = (
            overrides.early_closes[local_date]
            if overrides and local_date in overrides.early_closes
            else time(15, 30)
        )
    else:  # MACRO_DAILY
        open_t = time(0, 0)
        close_t = time(21, 0)

    open_local = datetime.combine(local_date, open_t, tzinfo=tz)  # type: ignore[arg-type]
    close_local = datetime.combine(local_date, close_t, tzinfo=tz)  # type: ignore[arg-type]
    return open_local.astimezone(TZ_UTC), close_local.astimezone(TZ_UTC)


def is_closure_gap(
    calendar_code: CalendarCode,
    prev_open_utc: datetime,
    next_open_utc: datetime,
    bar_duration: timedelta,
    *,
    overrides: CalendarOverride | None = None,
) -> bool:
    """Detect whether transitioning from `prev_open_utc` to `next_open_utc` crosses a market closure/holiday."""
    if calendar_code is CalendarCode.CRYPTO_24_7:
        return False
    prev_utc = prev_open_utc.astimezone(TZ_UTC) if prev_open_utc.tzinfo else prev_open_utc.replace(tzinfo=TZ_UTC)
    next_utc = next_open_utc.astimezone(TZ_UTC) if next_open_utc.tzinfo else next_open_utc.replace(tzinfo=TZ_UTC)
    if next_utc <= prev_utc:
        return False

    tz, _ = _calendar_timezone(calendar_code)
    prev_local_date = prev_utc.astimezone(tz).date()  # type: ignore[arg-type]
    next_local_date = next_utc.astimezone(tz).date()  # type: ignore[arg-type]

    # Daily bars: normalize midpoint (+12h) to handle both 00:00 UTC and session-open daily bars
    if bar_duration >= timedelta(days=1):
        prev_trade_date = (prev_utc + timedelta(hours=12)).astimezone(tz).date()  # type: ignore[arg-type]
        next_trade_date = (next_utc + timedelta(hours=12)).astimezone(tz).date()  # type: ignore[arg-type]
        if (next_trade_date - prev_trade_date).days <= 1:
            return False
        cursor = prev_trade_date + timedelta(days=1)
        while cursor < next_trade_date:
            if cursor.weekday() >= 5 or _holiday_lookup(calendar_code, cursor, overrides) is not None:
                return True
            cursor += timedelta(days=1)
        return False

    # Intraday bars: if date changed or time delta exceeds bar_duration, check if session closed in between
    if next_local_date != prev_local_date:
        return True
    if next_utc - prev_utc > bar_duration:
        mid = prev_utc + bar_duration
        snap = evaluate_market_session(calendar_code, mid, overrides=overrides)
        if not snap.is_regular:
            return True
    return False
