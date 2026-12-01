"""Phase 13 scheduled macro & market event calendar (FOMC, CPI, NFP, Options Expiry).

Pure domain module (`core/`): zero network, DB, or UI imports.
All timestamps are stored in UTC; KST strings are derived for display only.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from cryptoquanttrading.core.markets.sessions import TZ_NY, TZ_SEOUL, _nth_weekday


class EventCategory(StrEnum):
    FOMC = "fomc"
    CPI = "cpi"
    NFP = "nfp"
    OPTIONS_EXPIRY = "options_expiry"


class EventImpact(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"


@dataclass(frozen=True, slots=True)
class ScheduledMarketEvent:
    """High-impact scheduled macro/derivatives event with UTC release timestamp."""

    event_id: str
    category: EventCategory
    title_ko: str
    impact: EventImpact
    scheduled_utc: datetime
    description_ko: str

    def as_dict(self, *, as_of_utc: datetime) -> dict[str, object]:
        ref = as_of_utc.astimezone(UTC) if as_of_utc.tzinfo else as_of_utc.replace(tzinfo=UTC)
        delta_h = round((self.scheduled_utc - ref).total_seconds() / 3600.0, 1)
        return {
            "event_id": self.event_id,
            "category": self.category.value,
            "title_ko": self.title_ko,
            "impact": self.impact.value,
            "scheduled_utc": self.scheduled_utc.isoformat(),
            "scheduled_kst": self.scheduled_utc.astimezone(TZ_SEOUL).strftime("%m-%d %H:%M KST"),
            "hours_until": delta_h,
            "is_standby": -6.0 <= delta_h <= 48.0,
            "description_ko": self.description_ko,
        }


@dataclass(frozen=True, slots=True)
class EventStandbyReport:
    """48-hour event-standby summary for the Situation Room."""

    is_standby: bool
    standby_label: str
    standby_events: tuple[ScheduledMarketEvent, ...]
    next_event: ScheduledMarketEvent | None
    widen_scenario_dispersion: bool

    def as_dict(self, *, as_of_utc: datetime) -> dict[str, object]:
        return {
            "is_standby": self.is_standby,
            "standby_label": self.standby_label,
            "widen_scenario_dispersion": self.widen_scenario_dispersion,
            "standby_events": [e.as_dict(as_of_utc=as_of_utc) for e in self.standby_events],
            "next_event": self.next_event.as_dict(as_of_utc=as_of_utc) if self.next_event else None,
        }


# FOMC 2-day meeting decision dates (14:00 America/New_York)
_FOMC_DATES: tuple[date, ...] = (
    # 2025
    date(2025, 1, 29),
    date(2025, 3, 19),
    date(2025, 5, 7),
    date(2025, 6, 18),
    date(2025, 7, 30),
    date(2025, 9, 17),
    date(2025, 10, 29),
    date(2025, 12, 10),
    # 2026
    date(2026, 1, 28),
    date(2026, 3, 18),
    date(2026, 4, 29),
    date(2026, 6, 17),
    date(2026, 7, 29),
    date(2026, 9, 16),
    date(2026, 10, 28),
    date(2026, 12, 9),
    # 2027
    date(2027, 1, 27),
    date(2027, 3, 17),
    date(2027, 4, 28),
    date(2027, 6, 16),
    date(2027, 7, 28),
    date(2027, 9, 15),
    date(2027, 10, 27),
    date(2027, 12, 8),
)


def _ny_to_utc(d: date, local_t: time) -> datetime:
    return datetime.combine(d, local_t, tzinfo=TZ_NY).astimezone(UTC)


def _cpi_date_for_month(year: int, month: int) -> date:
    """Approximate US CPI release date (around 12th, weekday)."""
    d = date(year, month, 12)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def build_scheduled_events(years: Sequence[int] = (2025, 2026, 2027)) -> tuple[ScheduledMarketEvent, ...]:
    """Generate deterministic UTC-stamped FOMC, CPI, NFP, and Quadruple Witching events."""
    events: list[ScheduledMarketEvent] = []
    year_set = set(years)

    for d in _FOMC_DATES:
        if d.year in year_set:
            events.append(
                ScheduledMarketEvent(
                    event_id=f"fomc_{d.isoformat()}",
                    category=EventCategory.FOMC,
                    title_ko="미 연준 FOMC 금리 결정",
                    impact=EventImpact.CRITICAL,
                    scheduled_utc=_ny_to_utc(d, time(14, 0)),
                    description_ko="기준금리 결정 및 점도표·의장 기자회견 발표",
                )
            )

    for y in sorted(year_set):
        for m in range(1, 13):
            # US Nonfarm Payrolls: 1st Friday of month, 08:30 ET
            nfp_d = _nth_weekday(y, m, 4, 1)
            events.append(
                ScheduledMarketEvent(
                    event_id=f"nfp_{nfp_d.isoformat()}",
                    category=EventCategory.NFP,
                    title_ko="미국 비농업 고용지표 (NFP)",
                    impact=EventImpact.HIGH,
                    scheduled_utc=_ny_to_utc(nfp_d, time(8, 30)),
                    description_ko="고용자 수·실업률·임금 상승률 발표",
                )
            )
            # US CPI: ~12th weekday, 08:30 ET
            cpi_d = _cpi_date_for_month(y, m)
            events.append(
                ScheduledMarketEvent(
                    event_id=f"cpi_{cpi_d.isoformat()}",
                    category=EventCategory.CPI,
                    title_ko="미국 소비자물가지수 (CPI)",
                    impact=EventImpact.CRITICAL,
                    scheduled_utc=_ny_to_utc(cpi_d, time(8, 30)),
                    description_ko="헤드라인·근원 물가 상승률 발표",
                )
            )
            # Quadruple Witching (Mar/Jun/Sep/Dec 3rd Friday, 16:00 ET)
            if m in {3, 6, 9, 12}:
                opex_d = _nth_weekday(y, m, 4, 3)
                events.append(
                    ScheduledMarketEvent(
                        event_id=f"opex_{opex_d.isoformat()}",
                        category=EventCategory.OPTIONS_EXPIRY,
                        title_ko="미국 네 마녀의 날 (선물·옵션 동시 만기)",
                        impact=EventImpact.HIGH,
                        scheduled_utc=_ny_to_utc(opex_d, time(16, 0)),
                        description_ko="지수·개별주식 선물·옵션 동시 만기일 수급 변동성 주의",
                    )
                )

    events.sort(key=lambda e: e.scheduled_utc)
    return tuple(events)


_DEFAULT_EVENTS: tuple[ScheduledMarketEvent, ...] = build_scheduled_events()


def evaluate_event_standby(
    as_of_utc: datetime,
    *,
    events: Sequence[ScheduledMarketEvent] | None = None,
    window_hours: float = 48.0,
) -> EventStandbyReport:
    """Detect whether any high-impact event is within `window_hours` (or just released within 6h)."""
    ref = as_of_utc.astimezone(UTC) if as_of_utc.tzinfo else as_of_utc.replace(tzinfo=UTC)
    pool = tuple(events) if events is not None else _DEFAULT_EVENTS

    standby: list[ScheduledMarketEvent] = []
    next_ev: ScheduledMarketEvent | None = None

    for ev in pool:
        delta_h = (ev.scheduled_utc - ref).total_seconds() / 3600.0
        if -6.0 <= delta_h <= window_hours:
            standby.append(ev)
        if delta_h >= 0.0 and next_ev is None:
            next_ev = ev

    if standby:
        lead = standby[0]
        rem_h = round((lead.scheduled_utc - ref).total_seconds() / 3600.0, 1)
        if rem_h >= 0:
            label = f"이벤트 대기 · {lead.title_ko} ({rem_h:.0f}시간 전)"
        else:
            label = f"이벤트 직후 경계 · {lead.title_ko}"
        return EventStandbyReport(
            is_standby=True,
            standby_label=label,
            standby_events=tuple(standby),
            next_event=next_ev or lead,
            widen_scenario_dispersion=True,
        )

    if next_ev is not None:
        days_left = max(1, int((next_ev.scheduled_utc - ref).total_seconds() // 86400))
        label = f"다음 주요 일정 · {next_ev.title_ko} ({days_left}일 후)"
    else:
        label = "48시간 내 주요 거시 이벤트 없음"

    return EventStandbyReport(
        is_standby=False,
        standby_label=label,
        standby_events=(),
        next_event=next_ev,
        widen_scenario_dispersion=False,
    )
