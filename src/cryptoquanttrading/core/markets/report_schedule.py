"""Session-aware report slots and exact, non-substitutable market observations."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from cryptoquanttrading.core.markets.sessions import TZ_NY, TZ_SEOUL, session_open_close_utc
from cryptoquanttrading.domain.instruments import CalendarCode
from cryptoquanttrading.domain.models import Candle, Timeframe

REPORT_LABELS = {
    "kr_pre": "한국장 개장 전", "us_pre": "미국장 개장 전", "us_post": "미국장 마감 후", "crypto_weekend": "주말 코인 감시",
}
REPORT_HISTORY = timedelta(days=7)
PUBLICATION_DELAY = timedelta(minutes=45)


@dataclass(frozen=True, slots=True)
class ReportSlot:
    kind: str
    scheduled: datetime

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.scheduled.isoformat()}"


@dataclass(frozen=True, slots=True)
class ReportTarget:
    symbol: str
    current_at: datetime
    previous_at: datetime
    daily: bool


def report_slots(start: datetime, end: datetime) -> list[ReportSlot]:
    out: list[ReportSlot] = []
    day = start.astimezone(UTC).date() - timedelta(days=1)
    last = end.astimezone(UTC).date() + timedelta(days=1)
    while day <= last:
        kr = session_open_close_utc(CalendarCode.KR_EQUITY, day)
        us = session_open_close_utc(CalendarCode.US_EQUITY, day)
        if kr:
            out.append(ReportSlot("kr_pre", kr[0] - timedelta(minutes=20)))
        if us:
            out.extend((ReportSlot("us_pre", us[0] - timedelta(minutes=30)), ReportSlot("us_post", us[1] + PUBLICATION_DELAY)))
        if day.weekday() >= 5:
            out.append(ReportSlot("crypto_weekend", datetime.combine(day, time(9, 15), TZ_SEOUL).astimezone(UTC)))
        day += timedelta(days=1)
    return sorted((s for s in out if start <= s.scheduled <= end), key=lambda s: s.scheduled)


def recent_session_closes(calendar: CalendarCode, cutoff: datetime) -> tuple[datetime, datetime]:
    local = TZ_SEOUL if calendar is CalendarCode.KR_EQUITY else TZ_NY
    day = cutoff.astimezone(local).date()
    found: list[datetime] = []
    for _ in range(31):
        hours = session_open_close_utc(calendar, day)
        if hours and hours[1] + PUBLICATION_DELAY <= cutoff:
            found.append(hours[1])
            if len(found) == 2:
                return found[0], found[1]
        day -= timedelta(days=1)
    raise ValueError("확인 가능한 거래일을 찾지 못했어요.")


def report_targets(slot: ReportSlot) -> list[ReportTarget]:
    if slot.kind == "crypto_weekend":
        close = slot.scheduled.replace(minute=0, second=0, microsecond=0)
        return [ReportTarget(s, close, close - timedelta(hours=1), False) for s in ("BTCUSDT", "ETHUSDT")]
    us, prior_us = recent_session_closes(CalendarCode.US_EQUITY, slot.scheduled)
    if slot.kind == "kr_pre":
        kr, prior_kr = recent_session_closes(CalendarCode.KR_EQUITY, slot.scheduled)
        return [ReportTarget("KOSPI", kr, prior_kr, True), ReportTarget("SPX", us, prior_us, True)]
    return [ReportTarget(s, us, prior_us, True) for s in ("SPX", "IXIC")]


def _exact_bar(target: ReportTarget, bars: list[Candle], close: datetime, cutoff: datetime) -> Candle | None:
    for bar in bars:
        if bar.market.symbol != target.symbol:
            continue
        if close > cutoff:
            return None
        if target.daily and bar.timeframe is Timeframe.DAY_1 and bar.open_time.date() == close.date():
            # The provider's UTC-midnight label is not the exchange close. Honor
            # any actual extra availability lag above that normalized boundary.
            if bar.known_at <= bar.close_time or bar.known_at <= cutoff:
                return bar
        if not target.daily and bar.timeframe is Timeframe.HOUR_1 and bar.close_time == close and bar.known_at <= cutoff:
            return bar
    return None


def report_observation(target: ReportTarget, bars: list[Candle], cutoff: datetime, source: str) -> dict[str, object]:
    current = _exact_bar(target, bars, target.current_at, cutoff)
    prior = _exact_bar(target, bars, target.previous_at, cutoff)
    change = round(float((current.close / prior.close - 1) * 100), 3) if current and prior else None
    if current and not target.daily:
        source = f"{current.market.exchange.value.capitalize()} · 확정 1시간봉"
    return {
        "symbol": target.symbol, "observed_at": target.current_at.isoformat(), "source": source if current else None,
        "close": float(current.close) if current else None, "change_pct": change,
    }
