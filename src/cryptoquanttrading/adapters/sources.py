"""Phase 12 unified adapter wrappers conforming to `UnifiedDataSource`."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from cryptoquanttrading.adapters.exchanges.public_klines import (
    fetch_public_spot_candles_with_status,
)
from cryptoquanttrading.adapters.macro.feeds import MacroFeedCollector
from cryptoquanttrading.core.markets.feed_contract import (
    DataSourceKind,
    NormalizedSourceRecord,
    UnifiedSourceResult,
)
from cryptoquanttrading.domain.instruments import MarketTheater
from cryptoquanttrading.domain.models import Candle, Timeframe


class PublicKlinesUnifiedSource:
    """UnifiedDataSource wrapper for public spot OHLCV klines with fallback candles."""

    source_name = "Bybit · Binance Vision 공개 시세"
    kind = DataSourceKind.MARKET_BARS
    theater = MarketTheater.CRYPTO

    def __init__(
        self,
        *,
        timeframe: Timeframe = Timeframe.HOUR_1,
        bars: int = 96,
        fetcher: Callable[[str, Timeframe], tuple[list[Candle], str, datetime]] | None = None,
        fallback_provider: Callable[[str, Timeframe], Sequence[Candle]] | None = None,
    ) -> None:
        self._timeframe = timeframe
        self._bars = bars
        self._fetcher = fetcher
        self._fallback_provider = fallback_provider

    def collect(self, *, symbol: str = "BTCUSDT", as_of: datetime | None = None) -> UnifiedSourceResult:
        now_utc = (
            as_of.astimezone(UTC)
            if as_of is not None and as_of.tzinfo
            else (as_of.replace(tzinfo=UTC) if as_of is not None else datetime.now(tz=UTC))
        )
        sym = symbol.strip().upper() or "BTCUSDT"
        try:
            if self._fetcher is not None:
                candles, venue, fetched_at = self._fetcher(sym, self._timeframe)
            else:
                candles, venue, fetched_at = fetch_public_spot_candles_with_status(
                    sym, self._timeframe, bars=self._bars, timeout=4.0
                )
            records = tuple(
                NormalizedSourceRecord(
                    record_id=f"{sym}:{self._timeframe.value}:{int(c.open_time.timestamp())}",
                    kind=self.kind,
                    theater=self.theater,
                    symbol_or_topic=sym,
                    source_name=venue,
                    observed_at=c.open_time.astimezone(UTC),
                    available_at=c.known_at.astimezone(UTC),
                    payload=c,
                )
                for c in candles
            )
            return UnifiedSourceResult(
                source_name=f"{venue} 현물 시세",
                kind=self.kind,
                theater=self.theater,
                status="fallback" if venue == "binance_vision" else "ok",
                records=records,
                fetched_at_utc=fetched_at.astimezone(UTC),
            )
        except Exception as exc:
            fallback_bars = (
                tuple(self._fallback_provider(sym, self._timeframe))
                if self._fallback_provider is not None
                else ()
            )
            records = tuple(
                NormalizedSourceRecord(
                    record_id=f"{sym}:{self._timeframe.value}:fb:{int(c.open_time.timestamp())}",
                    kind=self.kind,
                    theater=self.theater,
                    symbol_or_topic=sym,
                    source_name="fallback",
                    observed_at=c.open_time.astimezone(UTC),
                    available_at=c.known_at.astimezone(UTC),
                    payload=c,
                )
                for c in fallback_bars
            )
            return UnifiedSourceResult(
                source_name=self.source_name,
                kind=self.kind,
                theater=self.theater,
                status="fallback",
                records=records,
                fetched_at_utc=now_utc,
                warning=f"실시간 시세 조회 지연으로 폴백 시세를 반환했어요 ({type(exc).__name__}).",
            )


class MacroFeedUnifiedSource:
    """UnifiedDataSource wrapper around parallel RSS/Atom/FRED collector."""

    source_name = "해외 정책·거시 피드"
    kind = DataSourceKind.NEWS
    theater = MarketTheater.MACRO

    def __init__(self, collector: MacroFeedCollector | None = None) -> None:
        self._collector = collector or MacroFeedCollector()

    def collect(self, *, symbol: str = "", as_of: datetime | None = None) -> UnifiedSourceResult:
        del symbol
        now_utc = (
            as_of.astimezone(UTC)
            if as_of is not None and as_of.tzinfo
            else (as_of.replace(tzinfo=UTC) if as_of is not None else datetime.now(tz=UTC))
        )
        snap = self._collector.collect_all(now=now_utc)
        records = tuple(
            NormalizedSourceRecord(
                record_id=item.intel_id,
                kind=(
                    DataSourceKind.MACRO_INDICATOR
                    if "FRED" in item.source_name
                    else DataSourceKind.NEWS
                ),
                theater=self.theater,
                symbol_or_topic=item.domain.value,
                source_name=item.source_name,
                observed_at=item.published_at.astimezone(UTC),
                available_at=item.published_at.astimezone(UTC),
                payload=item,
            )
            for item in snap.items
        )
        warn = " · ".join(snap.warnings[:2]) if snap.warnings else ""
        status = "fallback" if snap.warnings and not records else "ok"
        return UnifiedSourceResult(
            source_name=self.source_name,
            kind=self.kind,
            theater=self.theater,
            status=status,
            records=records,
            fetched_at_utc=snap.collected_at.astimezone(UTC),
            warning=warn,
        )
