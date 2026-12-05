"""Local, independent refresh lanes for the Korean opening desk."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import cast

from cryptoquanttrading.adapters.korea_disclosures import DART_COMPANIES, fetch_company_disclosures
from cryptoquanttrading.adapters.us_macro_sources import (
    MacroSeriesUnifiedSource,
    fetch_equity_session_bars,
)
from cryptoquanttrading.core.markets.korea_opening import (
    MACRO_MAX_AGE,
    opening_checkpoints,
    opening_quote,
    opening_reference,
    prior_us_closes,
)
from cryptoquanttrading.core.markets.sessions import CalendarOverride
from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import DataSourceError, ValidationError
from cryptoquanttrading.storage.situation_store import SituationRoomStore

_MARKETS = ("SPX", "IXIC", "USDKRW", "US10Y")
_AUTO_TTL = timedelta(minutes=10)
_MIN_INTERVAL = timedelta(seconds=15)


def _read_quotes(symbol: str, cutoff: datetime) -> tuple[Sequence[Candle], str]:
    if symbol in ("SPX", "IXIC"):
        latest, prior = prior_us_closes(cutoff)
        return fetch_equity_session_bars(symbol, prior, latest), "Yahoo Finance"
    result = MacroSeriesUnifiedSource(timeout=5).collect(symbol=symbol, as_of=cutoff, lookback_days=30)
    bars = [row.payload for row in result.records if isinstance(row.payload, Candle) and row.source_name != "seed_fallback"]
    source = result.records[0].source_name if result.records else "fred"
    return bars, "한국은행 ECOS" if source == "bok_ecos" else "FRED"


class KoreaOpeningDesk:
    def __init__(
        self, store: SituationRoomStore, *,
        filings: Callable[[str, datetime], list[dict[str, object]]] = fetch_company_disclosures,
        quotes: Callable[[str, datetime], tuple[Sequence[Candle], str]] = _read_quotes,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        overrides: CalendarOverride | None = None,
    ) -> None:
        self._store, self._filings, self._quotes, self._clock, self._overrides = store, filings, quotes, clock, overrides
        self._locks = {key: Lock() for key in ("opening", *DART_COMPANIES, *_MARKETS)}

    def _cached(
        self, key: str, load: Callable[[], object], *, force: bool, match: Callable[[object], bool] | None = None,
    ) -> dict[str, object]:
        with self._locks[key]:
            existing = self._store.load_korea_desk(key)
            now = self._clock()
            if existing:
                elapsed = now - datetime.fromisoformat(str(existing["attempted_at"]))
                matches = match is None or match(existing["payload"])
                ttl = timedelta(minutes=1) if existing["failed"] else _AUTO_TTL
                if elapsed < _MIN_INTERVAL or (not force and (matches or existing["failed"]) and elapsed < ttl):
                    return existing
            try:
                data = load()
            except (DataSourceError, OSError, TimeoutError):
                data = None
            self._store.save_korea_desk(key, self._clock(), data)
            return self._store.load_korea_desk(key) or {}

    def disclosures(self, symbol: str, *, force: bool = False) -> dict[str, object]:
        if symbol not in DART_COMPANIES:
            raise ValidationError("국내 개별 관제 종목만 공시를 조회할 수 있어요.")
        state = self._cached(symbol, lambda: self._filings(symbol, self._clock()), force=force)
        rows = state.get("payload")
        return {
            "symbol": symbol, "company": DART_COMPANIES[symbol][1], "items": rows or [],
            "status": ("saved" if rows is not None else "error") if state.get("failed") else ("ready" if rows else "empty"),
            "received_at": state.get("succeeded_at"),
        }

    def opening(self, *, force: bool = False) -> dict[str, object]:
        with self._locks["opening"], ThreadPoolExecutor(max_workers=6) as pool:
            day, cutoff, market = opening_reference(self._clock(), overrides=self._overrides)
            expected_us = prior_us_closes(cutoff)[0].isoformat()

            def lane(symbol: str) -> dict[str, object]:
                equity = symbol in ("SPX", "IXIC")

                def load() -> object:
                    bars, source = self._quotes(symbol, cutoff)
                    row = opening_quote(symbol, bars, cutoff, equity=equity)
                    return {**row, "source": source} if row is not None else None

                def matches(payload: object) -> bool:
                    if not isinstance(payload, dict):
                        return True  # Throttle repeated misses, too.
                    if equity:
                        return payload["observation_date"] == expected_us
                    observed = datetime.fromisoformat(str(payload["observation_date"])).replace(tzinfo=UTC)
                    return timedelta(days=1) <= cutoff - observed <= MACRO_MAX_AGE

                state = self._cached(symbol, load, force=force, match=matches)
                payload = state.get("payload")
                if not isinstance(payload, dict) or not matches(payload):
                    return {"symbol": symbol, "status": "missing"}
                return {**payload, "status": "saved" if state["failed"] else "delayed", "received_at": state["succeeded_at"]}

            quote_jobs = [pool.submit(lane, symbol) for symbol in _MARKETS]
            filing_jobs = [pool.submit(self.disclosures, symbol, force=force) for symbol in DART_COMPANIES]
            quotes = [job.result() for job in quote_jobs]
            filings = [job.result() for job in filing_jobs]
            items = [row for result in filings for row in cast(list[dict[str, object]], result["items"])
                     if cutoff - timedelta(days=7) <= datetime.fromisoformat(str(row["published_at"])) <= cutoff]
            items.sort(key=lambda row: str(row["published_at"]), reverse=True)
            available = [quote for quote in quotes if quote["status"] != "missing"]
            successful = [row for row in (*available, *filings) if row["status"] in ("delayed", "ready", "empty")]
            received = max((str(row["received_at"]) for row in successful if row.get("received_at")), default=None)
            report = {
                "date": day.isoformat(), "cutoff": cutoff.isoformat(), "market": market, "quotes": quotes,
                "received_at": received,
                "disclosures": items[:4], "filing_statuses": [{k: f[k] for k in ("company", "status", "received_at")} for f in filings],
                "checks": opening_checkpoints(available, len(items), any(bool(row["dilution_risk"]) for row in items)),
            }
            previous = self._store.load_korea_desk("opening")
            previous_report = cast(dict[str, object], previous["payload"]) if previous else None
            if previous_report and "received_at" not in previous_report and previous is not None:
                previous_report = {**previous_report, "received_at": previous["succeeded_at"]}
            if not successful:
                return {**report, "status": "saved" if previous_report else "error", "saved_report": previous_report}

            # A partial refresh must not overwrite a report with data this refresh could not read.
            previous_quotes = cast(list[dict[str, object]], previous_report["quotes"]) if previous_report else []
            previous_filings = cast(list[dict[str, object]], previous_report["filing_statuses"]) if previous_report else []
            missing_quotes = {q["symbol"] for q in quotes if q["status"] == "missing"}
            missing_filings = {f["company"] for f in filings if f["status"] == "error"}
            has_archive = any(q["symbol"] in missing_quotes and q["status"] != "missing" for q in previous_quotes) or any(
                f["company"] in missing_filings and f["status"] != "error" for f in previous_filings
            )
            if not has_archive and previous_report != report:
                self._store.save_korea_desk("opening", self._clock(), report)
            return {**report, "status": "ready", "saved_report": previous_report if has_archive else None}
