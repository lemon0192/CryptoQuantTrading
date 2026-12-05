"""Calendar-aware opening briefing selection, with no UI or network dependencies."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.markets.sessions import (
    TZ_NY,
    TZ_SEOUL,
    CalendarOverride,
    session_open_close_utc,
)
from cryptoquanttrading.domain.instruments import CalendarCode
from cryptoquanttrading.domain.models import Candle

EQUITY_PUBLICATION_BUFFER = timedelta(minutes=30)
MACRO_MAX_AGE = timedelta(days=7)


def opening_reference(now: datetime, *, overrides: CalendarOverride | None = None) -> tuple[date, datetime, str]:
    day = now.astimezone(TZ_SEOUL).date()
    session = session_open_close_utc(CalendarCode.KR_EQUITY, day, overrides=overrides)
    if session is None:
        return day, now, "closed"
    open_at, _ = session
    return day, min(now, open_at), "preopen" if now < open_at else "reference"


def prior_us_closes(cutoff: datetime, count: int = 2) -> list[date]:
    dates: list[date] = []
    day = cutoff.astimezone(TZ_NY).date()
    for _ in range(30):
        session = session_open_close_utc(CalendarCode.US_EQUITY, day)
        if session and session[1] + EQUITY_PUBLICATION_BUFFER <= cutoff:
            dates.append(day)
            if len(dates) == count:
                break
        day -= timedelta(days=1)
    return dates


def opening_quote(symbol: str, bars: Sequence[Candle], cutoff: datetime, *, equity: bool) -> dict[str, object] | None:
    by_day = {bar.open_time.date(): bar for bar in bars if bar.market.symbol == symbol and bar.timeframe.value == "1d"}
    if equity:
        newest, previous = prior_us_closes(cutoff)
        current, prior = by_day.get(newest), by_day.get(previous)
    else:
        # Macro sources don't give an intraday publication clock. Only include already
        # completed observations and tell the reader that publication may lag.
        usable = sorted((bar for bar in by_day.values() if bar.known_at <= cutoff), key=lambda bar: bar.open_time)
        current = usable[-1] if usable else None
        prior = usable[-2] if len(usable) > 1 else None
        if current and cutoff - current.open_time > MACRO_MAX_AGE:
            return None
    if current is None:
        return None
    move: Decimal | None = None
    if prior:
        if symbol == "US10Y":
            move = (current.close - prior.close) * 100
        elif prior.close:
            move = (current.close / prior.close - 1) * 100
    return {
        "symbol": symbol, "observation_date": current.open_time.date().isoformat(),
        "value": float(current.close), "change": float(move) if move is not None else None,
    }


def opening_checkpoints(quotes: Iterable[dict[str, object]], disclosure_count: int, dilution: bool) -> list[str]:
    by_symbol = {quote["symbol"]: quote for quote in quotes}
    checks: list[str] = []
    if any(s in by_symbol for s in ("SPX", "IXIC")):
        checks.append("미국장 마감 방향이 국내 개장 후 지수와 주요 종목에도 이어지는지 살펴보세요.")
    macro_labels = [label for symbol, label in (("USDKRW", "환율"), ("US10Y", "미국 10년물 금리")) if symbol in by_symbol]
    if macro_labels:
        checks.append(f"{'·'.join(macro_labels)}: 발표 시차가 있어요. 관측치의 방향이 새 시세에서도 이어지는지 확인하세요.")
    if dilution:
        checks.append("희석 가능성이 있는 공시는 발행 규모·조건과 정정 여부를 원문에서 먼저 확인하세요.")
    elif disclosure_count:
        checks.append("국내 주요 공시는 원문과 후속 정정 여부를 함께 확인하세요.")
    return checks
