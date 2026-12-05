"""Read-only market report scheduler. Running the app never spends AI credits."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Event, Lock

from cryptoquanttrading.adapters.exchanges.public_klines import fetch_spot_maturity_candles
from cryptoquanttrading.adapters.macro.feeds import MacroFeedCollector, deduplicate_macro_items
from cryptoquanttrading.adapters.us_macro_sources import fetch_equity_session_bars
from cryptoquanttrading.core.markets.report_schedule import (
    REPORT_HISTORY,
REPORT_LABELS,
    ReportSlot,
    report_observation,
    report_slots,
    report_targets,
)
from cryptoquanttrading.core.research.macro import MacroIntelItem
from cryptoquanttrading.domain.models import Candle, Timeframe
from cryptoquanttrading.errors import DataSourceError
from cryptoquanttrading.storage.phase16_store import Phase16Store

ON_TIME_WINDOW = timedelta(minutes=5)
RETRY_AFTER = timedelta(minutes=2)
OLDER_RETRY_AFTER = timedelta(hours=2)


def _scheduled_headlines(items: list[MacroIntelItem], cutoff: datetime) -> list[dict[str, str]]:
    timely = [item for item in items if cutoff - timedelta(days=1) <= item.published_at < cutoff
              and not item.is_rumor and not item.source_name.startswith("샘플") and item.source_url
              and not item.source_url.startswith("https://fred.stlouisfed.org/")]
    representatives = sorted(deduplicate_macro_items(timely), key=lambda item: item.published_at, reverse=True)
    return [{"title": item.summary[:240], "source": item.source_name, "published_at": item.published_at.isoformat()}
            for item in representatives[:4]]


class ScheduledReports:
    def __init__(
        self, store: Phase16Store, *, clock: Callable[[], datetime],
        equities: Callable[[str, date, date], list[Candle]] = fetch_equity_session_bars,
        crypto: Callable[[str, Timeframe, datetime], list[Candle]] = fetch_spot_maturity_candles,
        news: Callable[[], list[MacroIntelItem]] | None = None,
    ) -> None:
        self.store, self.clock, self._equities, self._crypto = store, clock, equities, crypto
        self._news = news
        self.started_at = clock().astimezone(UTC)
        self._lock = Lock()

    def _headlines(self, slot: ReportSlot) -> list[dict[str, str]]:
        if self._news is None:
            return []
        try:
            return _scheduled_headlines(self._news(), slot.scheduled)
        except (DataSourceError, OSError, ValueError):
            return []

    @staticmethod
    def _read(fetch: Callable, *args: object) -> list[Candle]:
        try:
            return fetch(*args)
        except (DataSourceError, OSError):
            return []

    def catch_up(self, stop: Event | None = None) -> int:
        if not self._lock.acquire(blocking=False):
            return 0
        try:
            return self._collect(self.clock().astimezone(UTC), stop)
        finally:
            self._lock.release()

    def _collect(self, now: datetime, stop: Event | None) -> int:
        start = now - REPORT_HISTORY
        attempted = self.store.report_attempts(start)
        due: list[ReportSlot] = []
        for slot in report_slots(start, now):
            prior = attempted.get(slot.key)
            wait = RETRY_AFTER if now - slot.scheduled < ON_TIME_WINDOW else OLDER_RETRY_AFTER
            if prior is None or (prior[0] in {"unavailable", "partial"} and now - prior[1] >= wait):
                due.append(slot)
        if not due or (stop and stop.is_set()):
            return 0
        targets = {slot.key: report_targets(slot) for slot in due}
        concerns: dict[str, set[date]] = {}
        for reports in targets.values():
            for target in reports:
                if target.daily:
                    concerns.setdefault(target.symbol, set()).update((target.previous_at.date(), target.current_at.date()))

        with ThreadPoolExecutor(max_workers=4) as pool:
            equity_jobs = {key: pool.submit(self._read, self._equities, key, min(days), max(days)) for key, days in concerns.items()}
            news_jobs = {slot.key: pool.submit(self._headlines, slot) for slot in due if self._news is not None
                         and slot.kind != "crypto_weekend" and self.started_at <= slot.scheduled <= now
                         and now - slot.scheduled <= ON_TIME_WINDOW}
            crypto_jobs = {(target.symbol, slot.key): pool.submit(self._read, self._crypto, target.symbol, Timeframe.HOUR_1, slot.scheduled)
                           for slot in due for target in targets[slot.key] if not target.daily}
            for slot in reversed(due):
                if stop and stop.is_set():
                    break
                observations = [report_observation(
                    target, equity_jobs[target.symbol].result() if target.daily else crypto_jobs[(target.symbol, slot.key)].result(),
                    slot.scheduled, "Yahoo Finance · 지연 일봉" if target.daily else "공개 거래소 · 확정 1시간봉",
                ) for target in targets[slot.key]]
                headlines = news_jobs[slot.key].result() if slot.key in news_jobs else []
                received = self.clock().astimezone(UTC)
                count = sum(row["close"] is not None for row in observations)
                complete = all(row["change_pct"] is not None for row in observations)
                missed = slot.scheduled < self.started_at or received - slot.scheduled > ON_TIME_WINDOW
                self.store.save_report({
                    "id": slot.key, "kind": slot.kind, "label": REPORT_LABELS[slot.kind],
                    "scheduled_at": slot.scheduled.isoformat(), "created_at": received.isoformat(),
                    "status": "ready" if complete else "partial" if count else "unavailable",
                    "missed": missed, "observations": observations,
                    "headlines": headlines if count and not missed else [],
                })
        return len(due)

    def payload(self) -> dict:
        now = self.clock().astimezone(UTC)
        upcoming = next(iter(report_slots(now + timedelta(microseconds=1), now + REPORT_HISTORY)), None)
        rows = self.store.reports_since(now - REPORT_HISTORY)
        return {"reports": rows, "collecting": self._lock.locked(),
                "next_at": upcoming.scheduled.isoformat() if upcoming else None,
                "next_label": REPORT_LABELS[upcoming.kind] if upcoming else None}


def public_report_news() -> Callable[[], list[MacroIntelItem]]:
    collector = MacroFeedCollector(timeout_seconds=2.5)
    return lambda: list(collector.collect_all().items)
