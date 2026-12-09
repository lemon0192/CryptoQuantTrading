"""ViewModel orchestrating the 6-Desk White House Situation Room & VIP Briefings."""

from __future__ import annotations

import logging
import sqlite3
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.adapters.exchanges.live_klines import (
    LIVE_INTERVALS,
    LiveBar,
    LiveKlineService,
    fetch_yahoo_minute_bars,
)
from cryptoquanttrading.adapters.exchanges.public_klines import (
    fetch_public_spot_candles_with_status,
    fetch_spot_maturity_candles,
)
from cryptoquanttrading.adapters.macro.feeds import HttpTextGetter, MacroFeedCollector
from cryptoquanttrading.adapters.market_quotes import SituationQuoteService
from cryptoquanttrading.adapters.nh_plug import NhLiveBarService, NhPlugReadOnlySource
from cryptoquanttrading.adapters.sources import PublicKlinesUnifiedSource
from cryptoquanttrading.adapters.us_macro_sources import (
    YAHOO_DAILY_EQUITY_SYMBOLS,
    MacroSeriesUnifiedSource,
    UsEquityUnifiedSource,
    fetch_equity_session_bars,
    fetch_upbit_btc_krw_price,
    fetch_yahoo_daily_equity,
)
from cryptoquanttrading.core.markets.events import evaluate_event_standby
from cryptoquanttrading.core.markets.sessions import evaluate_market_session
from cryptoquanttrading.core.research.cross_market import build_cross_market_report
from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.inspectorate import (
    VipApprovalEntry,
    build_immutable_forecast_record,
    build_monthly_inspectorate_report,
    equity_outcome_session,
    grade_due_forecast,
)
from cryptoquanttrading.core.research.macro import MacroDirection, MacroDomain, MacroIntelItem
from cryptoquanttrading.core.research.market_exercises import run_exercise
from cryptoquanttrading.core.research.situation_room import (
    BriefingWeights,
    ImpactDirection,
    IntelDomain,
    IntelType,
    PresidentDailyBrief,
    SituationIntelItem,
    TrustTier,
    analyze_desk2_anomalies,
    build_timeframe_consensus,
    compile_president_daily_brief,
    compute_brief_delta,
    decode_intel_heuristically,
)
from cryptoquanttrading.domain.instruments import (
    THEATER_LABELS_KO,
    CalendarCode,
    MarketTheater,
    get_instrument_spec,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.situation_store import SituationRoomStore
from cryptoquanttrading.storage.snapshots import load_snapshot_candles
from cryptoquanttrading.ui.korea_desk import KoreaOpeningDesk

_LOG = logging.getLogger(__name__)
_EQUITY_THEATERS = {MarketTheater.KR_EQUITY, MarketTheater.US_EQUITY}

_WATCHLIST = (
    "KOSPI", "KOSDAQ", "005930", "000660", "IXIC", "NDX", "SPX", "QQQ", "SPY", "SOXX", "IBIT",
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "DXY", "US10Y", "US2Y", "VIX", "USDKRW",
)
_WATCHLIST_SPECS = {symbol: get_instrument_spec(symbol) for symbol in _WATCHLIST}
SUPPORTED_SYMBOLS = tuple({
    "value": spec.symbol,
    "label": spec.display_name_ko,
    "market": spec.theater.value,
    "asset_class": spec.asset_class.value,
    "daily_only": spec.theater is not MarketTheater.CRYPTO,
} for spec in _WATCHLIST_SPECS.values())

SUPPORTED_TIMEFRAMES: tuple[dict[str, str], ...] = (
    {"value": "15m", "label": "15분 흐름"},
    {"value": "1h", "label": "1시간 흐름"},
    {"value": "4h", "label": "4시간 흐름"},
    {"value": "1d", "label": "일간 흐름"},
)

_SYMBOL_ANCHORS: dict[str, Decimal] = {
    "BTCUSDT": Decimal("88400.00"),
    "ETHUSDT": Decimal("2960.00"),
    "SOLUSDT": Decimal("188.50"),
    "SPY": Decimal("598.00"),
    "QQQ": Decimal("512.00"),
    "SOXX": Decimal("224.00"),
    "IBIT": Decimal("52.40"),
    "DXY": Decimal("106.20"),
    "US10Y": Decimal("4.28"),
    "US2Y": Decimal("4.18"),
    "VIX": Decimal("15.80"),
    "USDKRW": Decimal("1398.00"),
}

_ORIGIN_LABELS: dict[str, str] = {
    "LIVE": "실시간 공개 거래소 시세",
    "DELAYED": "무료 일봉 · 지연 시세",
    "SNAPSHOT": "저장된 시세 스냅샷",
    "SEED": "내장 예시 시세",
    "UNAVAILABLE": "확인 가능한 일간 시세 없음",
}


def build_fallback_situation_candles(
    symbol: str,
    timeframe: Timeframe,
    *,
    now: datetime | None = None,
    count: int = 72,
) -> list[Candle]:
    """Generate a deterministic 72-bar OHLCV series (with realistic volume footprints) when offline."""
    ref_now = (now or datetime.now(tz=UTC)).astimezone(UTC)
    tf_sec = int(timeframe.duration.total_seconds())
    aligned_end_sec = (int(ref_now.timestamp()) // tf_sec) * tf_sec
    aligned_end = datetime.fromtimestamp(aligned_end_sec, tz=UTC)
    start_open = aligned_end - timeframe.duration * count

    anchor = _SYMBOL_ANCHORS.get(symbol.upper(), Decimal("1000.00"))
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol.upper())

    # Deterministic wave pattern producing clean SMA alignment + one recent volume surge
    pct_pattern = (
        Decimal("-0.004"),
        Decimal("0.006"),
        Decimal("0.003"),
        Decimal("-0.005"),
        Decimal("0.007"),
        Decimal("0.005"),
        Decimal("-0.003"),
        Decimal("0.008"),
        Decimal("-0.006"),
        Decimal("0.004"),
        Decimal("0.009"),
        Decimal("-0.002"),
    )

    cur_open = (anchor * Decimal("0.91")).quantize(Decimal("0.01"))
    candles: list[Candle] = []
    for idx in range(count):
        open_t = start_open + timeframe.duration * idx
        pct = pct_pattern[idx % len(pct_pattern)]
        if idx == count - 6:
            # Realistic dip + lower-wick absorption bar
            close_p = (cur_open * Decimal("1.004")).quantize(Decimal("0.01"))
            hi_p = (close_p * Decimal("1.004")).quantize(Decimal("0.01"))
            lo_p = (cur_open * Decimal("0.982")).quantize(Decimal("0.01"))
            vol = Decimal("360.0")
        elif idx == count - 3:
            # Institutional volume breakout bar
            close_p = (cur_open * Decimal("1.016")).quantize(Decimal("0.01"))
            hi_p = (close_p * Decimal("1.003")).quantize(Decimal("0.01"))
            lo_p = (cur_open * Decimal("0.998")).quantize(Decimal("0.01"))
            vol = Decimal("445.0")
        else:
            close_p = (cur_open * (Decimal("1") + pct)).quantize(Decimal("0.01"))
            hi_p = (max(cur_open, close_p) * Decimal("1.0035")).quantize(Decimal("0.01"))
            lo_p = (min(cur_open, close_p) * Decimal("0.9965")).quantize(Decimal("0.01"))
            vol = Decimal("150.0") + Decimal((idx * 13) % 55)

        candles.append(
            Candle(
                market=market,
                timeframe=timeframe,
                open_time=open_t,
                open=cur_open,
                high=hi_p,
                low=lo_p,
                close=close_p,
                volume=vol,
                available_at=open_t + timeframe.duration,
            )
        )
        cur_open = close_p
    return candles


def _convert_macro_feed_item(item: MacroIntelItem) -> SituationIntelItem:
    is_fed_official = "연준" in item.source_name or "FRED" in item.source_name or "Fed" in item.source_name
    if item.category is LedgerClaimCategory.UNCONFIRMED_RUMOR:
        item_type = IntelType.FIELD_INTEL
        tier = TrustTier.TIER3_RUMOR
    elif is_fed_official:
        item_type = IntelType.OFFICIAL_REMARK
        tier = TrustTier.TIER1_OFFICIAL
    else:
        item_type = IntelType.MARKET_NEWS
        tier = (
            TrustTier.TIER1_OFFICIAL
            if item.category is LedgerClaimCategory.VERIFIED_FACT
            else TrustTier.TIER2_CREDIBLE
        )

    if item.domain is MacroDomain.LIQUIDITY:
        domain = IntelDomain.LIQUIDITY
    elif item.domain is MacroDomain.DIPLOMACY:
        domain = IntelDomain.DIPLOMACY
    else:
        domain = IntelDomain.MARKET

    if item.direction is MacroDirection.BULLISH:
        direction = ImpactDirection.BULLISH
    elif item.direction is MacroDirection.BEARISH:
        direction = ImpactDirection.BEARISH
    else:
        direction = ImpactDirection.NEUTRAL

    decoded = decode_intel_heuristically(
        item.summary,
        intel_id=f"feed_{item.intel_id}",
        published_at=item.published_at.strftime("%Y-%m-%d %H:%M UTC"),
        item_type=item_type,
        speaker_name="미 연준 · 통화당국" if is_fed_official else item.source_name,
        speaker_role="공개 발표 · 거시 지표" if is_fed_official else "글로벌 보도 피드",
        source_name=item.source_name,
    )
    return SituationIntelItem(
        intel_id=decoded.intel_id,
        item_type=item_type,
        domain=domain,
        trust_tier=tier,
        direction=direction,
        impact_score=decoded.impact_score,
        speaker_name=decoded.speaker_name,
        speaker_role=decoded.speaker_role,
        source_name=item.source_name,
        published_at=decoded.published_at,
        surface_summary=item.summary,
        hidden_context=decoded.hidden_context,
        is_example=False,
    )


class SituationRoomViewModel:
    """Orchestrates the 6-Desk White House Situation Room state, live refresh, and AI Staff."""

    def __init__(
        self,
        data_dir: Path,
        *,
        ai: SituationGatewayAI | None = None,
        http_get: HttpTextGetter | None = None,
        candle_fetcher: Callable[[str, Timeframe], list[Candle]] | None = None,
        allow_live_market: bool = False,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._store = SituationRoomStore(self._data_dir)
        self.korea_desk = KoreaOpeningDesk(self._store)
        self._ai = ai if ai is not None else SituationGatewayAI()
        self._collector = MacroFeedCollector(http_get=http_get, timeout_seconds=5.0)
        self._candle_fetcher = candle_fetcher
        self._allow_live_market = allow_live_market
        self._nh_plug = NhPlugReadOnlySource(token_dir=self._data_dir)
        self._nh_live = NhLiveBarService(self._nh_plug, backfill=fetch_yahoo_minute_bars if allow_live_market else None)
        self._quote_service = SituationQuoteService(allow_live_market=allow_live_market, nh_source=self._nh_plug)
        self._live_klines = LiveKlineService(allow_live_market=allow_live_market)
        self._chart_annotation_key: tuple[str, str] | None = None
        self._chart_annotation_text: dict[str, tuple[str, str]] = {}

        saved = self._store.load_state()
        raw_sym = str(saved["symbol"]).upper()
        self._symbol = (
            raw_sym if raw_sym in _WATCHLIST_SPECS else "BTCUSDT"
        )
        raw_tf = str(saved["timeframe"])
        self._timeframe = Timeframe(raw_tf) if raw_tf in {t["value"] for t in SUPPORTED_TIMEFRAMES} else Timeframe.HOUR_1
        if _WATCHLIST_SPECS[self._symbol].theater is not MarketTheater.CRYPTO:
            self._timeframe = Timeframe.DAY_1
        self._weights: BriefingWeights = saved["weights"]  # type: ignore[assignment]
        self._executive_memo: str = str(saved["executive_memo"])
        self._last_refreshed_at: str = str(saved["last_refreshed_at"])
        self._feed_warnings: list[str] = []
        self._candle_cache: dict[tuple[str, str], tuple[list[Candle], str, str]] = {}
        self._btc_krw_price: Decimal | None = None
        self._market_venue: str = str(saved.get("market_venue") or "seed")
        self._market_receipts: dict[tuple[str, str], datetime] = {}
        self._market_refresh_failures: set[tuple[str, str]] = set()
        self._market_retry_after: dict[tuple[str, str], datetime] = {}
        self._market_updates: dict[tuple[str, str], Future[None]] = {}
        self._chart_annotation_mode = "analysis"
        raw_statuses = saved.get("source_statuses")
        self._feed_source_statuses: list[dict[str, object]] = (
            list(raw_statuses) if isinstance(raw_statuses, list) else []
        )

        self._candles, self._data_origin, self._market_venue = self._resolve_candles(
            self._symbol, self._timeframe, try_live=self._allow_live_market
        )
        # Auto-grade any forecasts that matured while the app was closed
        self.grade_due_forecasts()

    @property
    def symbol(self) -> str:
        return self._symbol

    @property
    def timeframe(self) -> Timeframe:
        return self._timeframe

    def ai_connection_stats(self) -> dict[str, object]:
        return self._ai.stats()

    def live_quote(self, symbol: str) -> dict[str, object]:
        """Fetch an ephemeral, read-only quote without changing the analytical candle set."""
        clean = symbol.strip().upper()
        return self._quote_service.fetch(clean)

    def live_chart_payload(self, symbol: str, interval: str) -> dict[str, object]:
        """Live second/minute bars plus anomaly detection on closed minute bars.

        Ephemeral and read-only: it never changes the report's candles, brief, or ledgers.
        Seconds are too noisy to judge a single bar, so anomalies always use minute bars.
        """
        clean = symbol.strip().upper()
        base: dict[str, object] = {
            "symbol": clean, "interval": interval, "candles": [], "source": "", "received_at": None, "anomaly": None,
        }
        if interval not in LIVE_INTERVALS:
            return {**base, "status": "unsupported", "message": "지원하지 않는 봉 단위예요."}
        try:
            theater = get_instrument_spec(clean).theater
        except (KeyError, ValueError):
            return {**base, "status": "unsupported", "message": "지원하지 않는 종목이에요."}
        nh_stock = theater is MarketTheater.KR_EQUITY and self._nh_plug.supports(clean)
        if theater is not MarketTheater.CRYPTO and not nh_stock:
            return {**base, "status": "unsupported", "message": "실시간 분봉·초봉은 코인과 국내 개별 주식만 제공해요. 이 종목은 일간 시세만 받아요."}
        if not self._live_klines.enabled:
            return {**base, "status": "unavailable", "message": "이 실행 환경에서는 외부 시세 조회가 꺼져 있어요."}
        if nh_stock and not self._nh_plug.is_configured():
            return {**base, "status": "unsupported", "message": "NHPLUG_APP_KEY와 NHPLUG_APP_SECRET을 설정하면 국내 주식 실시간 봉을 볼 수 있어요."}
        fetch_bars = self._nh_live.fetch if nh_stock else self._live_klines.fetch
        try:
            live = fetch_bars(clean, interval)
        except DataSourceError:
            return {**base, "status": "error", "message": "NH투자증권에서 체결 자료를 받지 못했어요." if nh_stock else "공개 거래소에서 실시간 봉을 받지 못했어요."}

        basis_interval = interval if LIVE_INTERVALS[interval] >= 60 else "1m"
        basis_bars: Sequence[LiveBar] = live.bars
        if basis_interval != interval:
            try:
                basis_bars = fetch_bars(clean, basis_interval).bars
            except DataSourceError:
                basis_bars = ()
        anomaly = self._live_anomaly(clean, basis_interval, basis_bars, theater)
        flagged = {int(e["timestamp_ms"]) for e in anomaly["events"]} if anomaly and basis_interval == interval else set()
        return {
            **base,
            "status": "ok",
            "message": "",
            "source": live.venue_label,
            "received_at": live.received_at.astimezone(UTC).isoformat(),
            "delayed_until_ms": live.delayed_until_ms,
            "candles": [
                {
                    "timestamp_ms": bar.open_time_ms,
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume),
                    "bullish": bar.close >= bar.open,
                    "is_volume_spike": bar.open_time_ms in flagged,
                    "closed": bar.closed,
                    "delayed": bar.delayed,
                }
                for bar in live.bars
            ],
            "anomaly": anomaly,
        }

    @staticmethod
    def _live_anomaly(
        symbol: str, interval: str, bars: Sequence[LiveBar], theater: MarketTheater = MarketTheater.CRYPTO,
    ) -> dict[str, object] | None:
        """Run Desk 2 on closed bars only; the forming bar's volume is not comparable yet."""
        market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol)
        timeframe = Timeframe(interval)
        candles: list[Candle] = []
        for bar in bars:
            if not bar.closed:
                continue
            try:
                candles.append(Candle(
                    market, timeframe, datetime.fromtimestamp(bar.open_time_ms / 1000, tz=UTC),
                    bar.open, bar.high, bar.low, bar.close, bar.volume,
                ))
            except ValidationError:
                continue
        if len(candles) < 21:
            return None
        report = analyze_desk2_anomalies(candles, theater=theater)
        recent_from = int(candles[-min(len(candles), 60)].open_time.timestamp() * 1000)
        events = sorted(
            (e.as_dict() for e in report.events if e.timestamp_ms >= recent_from),
            key=lambda e: int(e["timestamp_ms"]), reverse=True,
        )
        return {
            "basis_interval": interval,
            "basis_bars": len(candles),
            "last_closed_ms": int(candles[-1].open_time.timestamp() * 1000),
            "alert_level": report.alert_level,
            "flow_bias_label": report.flow_bias_label,
            "latest_volume_multiple": float(round(report.latest_volume_multiple, 2)),
            "summary_line": report.summary_line,
            "events": events[:12],
        }

    def generate_chart_annotations(self) -> dict[str, object]:
        """Ask the configured model to explain only verified numeric chart anchors."""
        if self._data_origin in {"SEED", "UNAVAILABLE"} or not self._candles:
            self._chart_annotation_key = None
            self._chart_annotation_text = {}
            return self.payload()

        brief, _items = self.current_brief()
        d1 = brief.desk1
        anchors = [
            {
                "anchor_id": "support",
                "kind": "support",
                "price": float(d1.support_price),
                "label": "지지선",
                "source": "제1본부 기술 분석",
                "detail": d1.summary_line,
            },
            {
                "anchor_id": "resistance",
                "kind": "resistance",
                "price": float(d1.resistance_price),
                "label": "저항선",
                "source": "제1본부 기술 분석",
                "detail": d1.summary_line,
            },
            {
                "anchor_id": "invalidation",
                "kind": "invalidation",
                "price": float(brief.desk6.invalidation_price),
                "label": "판단 폐기 기준",
                "source": "제6본부 레드팀",
                "detail": brief.desk6.invalidation_rule,
            },
        ]
        descriptions, mode = self._ai.generate_chart_annotations(
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            anchors=anchors,
        )
        self._chart_annotation_key = (self._symbol, self._timeframe.value)
        self._chart_annotation_text = {
            row["anchor_id"]: (row["label"], row["detail"])
            for row in descriptions
        }
        self._chart_annotation_mode = mode
        return self.payload()

    def _resolve_candles(
        self,
        symbol: str,
        timeframe: Timeframe,
        *,
        try_live: bool,
    ) -> tuple[list[Candle], str, str]:
        cache_key = (symbol, timeframe.value)
        if not try_live and cache_key in self._candle_cache:
            return self._candle_cache[cache_key]

        if self._candle_fetcher is not None:
            try:
                fetched = self._candle_fetcher(symbol, timeframe)
                if fetched:
                    self._market_receipts[cache_key] = datetime.now(tz=UTC)
                    self._market_refresh_failures.discard(cache_key)
                    self._candle_cache[cache_key] = (fetched, "LIVE", "custom")
                    return fetched, "LIVE", "custom"
            except Exception:
                pass
        elif try_live:
            try:
                if get_instrument_spec(symbol).theater is MarketTheater.CRYPTO:
                    live, venue, fetched_at = fetch_public_spot_candles_with_status(
                        symbol, timeframe, bars=96, timeout=3.5
                    )
                    origin = "LIVE"
                elif timeframe is Timeframe.DAY_1:
                    _, live, venue, fetched_at, origin = self._fetch_tf_candles(symbol, timeframe)
                else:
                    return self._resolve_local_candles(symbol, timeframe)
                if len(live) >= 10:
                    self._cache_market_bars(cache_key, live, venue, fetched_at, origin)
                    return self._candle_cache[cache_key]
            except Exception:
                self._market_refresh_failures.add(cache_key)

        return self._resolve_local_candles(symbol, timeframe)

    def _resolve_local_candles(self, symbol: str, timeframe: Timeframe) -> tuple[list[Candle], str, str]:
        cache_key = (symbol, timeframe.value)
        if cache_key in self._candle_cache:
            return self._candle_cache[cache_key]

        if timeframe is Timeframe.DAY_1 and get_instrument_spec(symbol).theater in _EQUITY_THEATERS:
            try:
                saved = self._store.load_daily_quotes(symbol)
                if saved is not None:
                    bars, venue, received_at = saved
                    self._market_receipts[cache_key] = received_at
                    self._candle_cache[cache_key] = (bars, "SNAPSHOT", venue)
                    return self._candle_cache[cache_key]
            except (sqlite3.Error, ValueError, TypeError, ArithmeticError, ValidationError):
                _LOG.warning("Could not load cached daily quotes for %s", symbol)

        # Check local snapshot catalog if available
        try:
            cat_db = self._data_dir / "catalog.sqlite3"
            if cat_db.exists():
                catalog = SQLiteCatalog(self._data_dir)
                snaps = catalog.list_snapshots()
                for snap in snaps:
                    if str(snap["symbol"]) == symbol and str(snap["timeframe"]) == timeframe.value:
                        loaded = list(load_snapshot_candles(catalog, str(snap["id"])))
                        if len(loaded) >= 10:
                            self._candle_cache[cache_key] = (loaded[-96:], "SNAPSHOT", "snapshot")
                            return loaded[-96:], "SNAPSHOT", "snapshot"
        except Exception:
            pass

        if symbol in YAHOO_DAILY_EQUITY_SYMBOLS:
            self._candle_cache[cache_key] = ([], "UNAVAILABLE", "unavailable")
            return self._candle_cache[cache_key]
        seeded = build_fallback_situation_candles(symbol, timeframe)
        self._candle_cache[cache_key] = (seeded, "SEED", "seed")
        return seeded, "SEED", "seed"

    def set_context(self, symbol: str, timeframe_str: str) -> dict[str, object]:
        sym = symbol.strip().upper()
        if sym not in _WATCHLIST_SPECS:
            raise ValidationError(f"지원하지 않는 관제 종목이에요: {symbol}")
        tf_clean = timeframe_str.strip()
        if tf_clean not in {t["value"] for t in SUPPORTED_TIMEFRAMES}:
            raise ValidationError(f"지원하지 않는 시간 단위예요: {timeframe_str}")
        if _WATCHLIST_SPECS[sym].theater is not MarketTheater.CRYPTO:
            tf_clean = Timeframe.DAY_1.value

        if (sym, tf_clean) != (self._symbol, self._timeframe.value):
            timeframe = Timeframe(tf_clean)
            candles = self._resolve_local_candles(sym, timeframe)
            self._store.save_context(sym, timeframe.value)
            self._symbol, self._timeframe = sym, timeframe
            self._candles, self._data_origin, self._market_venue = candles
        # Don't turn a temporary example into the baseline for incoming market data.
        awaiting_market = self._data_origin == "SEED" and self.context_market_update_needed()
        return self.payload(record_baseline=not awaiting_market)

    def context_market_update_needed(self) -> bool:
        return self._market_update_needed(self._symbol, self._timeframe)

    def _market_update_needed(self, symbol: str, timeframe: Timeframe) -> bool:
        theater = get_instrument_spec(symbol).theater
        if not self._allow_live_market or (
            theater is not MarketTheater.CRYPTO and timeframe is not Timeframe.DAY_1
        ):
            return False  # The public equity/macro feeds only provide daily bars.
        key = (symbol, timeframe.value)
        now = datetime.now(tz=UTC)
        retry_after = self._market_retry_after.get(key)
        if retry_after is not None and now < retry_after:
            return False
        received_at = self._market_receipts.get(key)
        reuse_for = timedelta(seconds=60 if theater is MarketTheater.CRYPTO else 300)
        return received_at is None or now - received_at >= reuse_for

    def refresh_context_market(
        self, symbol: str, timeframe: str, *, lock: AbstractContextManager[object], for_daily_chart: bool = False
    ) -> None:
        """Fetch just the chosen market, without holding the lock during provider I/O."""
        key = (symbol.strip().upper(), timeframe.strip())
        with lock:
            if key != (self._symbol, self._timeframe.value) and not (
                for_daily_chart and key == (self._symbol, Timeframe.DAY_1.value)
                and get_instrument_spec(self._symbol).theater is MarketTheater.CRYPTO
            ):
                return
            if not self._market_update_needed(key[0], Timeframe(key[1])):
                return
            pending = self._market_updates.get(key)
            if pending is None:
                pending = self._market_updates[key] = Future()
                owns_fetch = True
            else:
                owns_fetch = False

        if not owns_fetch:
            pending.result()
            return

        started_at = datetime.now(tz=UTC)
        try:
            try:
                result = self._fetch_tf_candles(key[0], Timeframe(key[1]))
            except Exception:
                result = None
            with lock:
                previous_receipt = self._market_receipts.get(key)
                if previous_receipt is None or previous_receipt < started_at:
                    if result is not None and len(result[1]) >= 10:
                        _, candles, venue, received_at, origin = result
                        self._cache_market_bars(key, candles[-96:], venue, received_at, origin)
                    else:
                        self._market_refresh_failures.add(key)
                        self._market_retry_after[key] = datetime.now(tz=UTC) + timedelta(seconds=30)
        finally:
            with lock:
                self._market_updates.pop(key, None)
                pending.set_result(None)

    def daily_chart_payload(self, symbol: str, *, lock: AbstractContextManager[object]) -> dict[str, object]:
        """Read daily chart data without changing the report's selected timeframe."""
        symbol = symbol.strip().upper()
        with lock:
            if symbol != self._symbol or get_instrument_spec(symbol).theater is not MarketTheater.CRYPTO:
                return {"candles": [], "origin": "UNAVAILABLE"}
        self.refresh_context_market(symbol, Timeframe.DAY_1.value, lock=lock, for_daily_chart=True)
        with lock:
            if symbol != self._symbol:
                return {"candles": [], "origin": "UNAVAILABLE"}
            candles, origin, _ = self._resolve_local_candles(symbol, Timeframe.DAY_1)
            if origin in {"SEED", "UNAVAILABLE"}:
                return {"candles": [], "origin": "UNAVAILABLE"}
            return {"candles": self._chart_rows(candles), "origin": origin}

    @staticmethod
    def _chart_rows(candles: list[Candle], spikes: set[int] | None = None) -> list[dict[str, object]]:
        return [
            {
                "timestamp_ms": int(c.open_time.timestamp() * 1000),
                "open": float(c.open),
                "high": float(c.high),
                "low": float(c.low),
                "close": float(c.close),
                "volume": float(c.volume),
                "bullish": c.close >= c.open,
                "is_volume_spike": spikes is not None and int(c.open_time.timestamp() * 1000) in spikes,
            }
            for c in sorted(candles, key=lambda candle: candle.open_time)
        ]

    def _cache_market_bars(
        self, key: tuple[str, str], candles: list[Candle], venue: str, received_at: datetime, origin: str
    ) -> None:
        entry = (candles, origin, venue)
        self._candle_cache[key] = entry
        self._market_receipts[key] = received_at.astimezone(UTC)
        self._market_refresh_failures.discard(key)
        self._market_retry_after.pop(key, None)
        if key == (self._symbol, self._timeframe.value):
            self._chart_annotation_key = None
            self._chart_annotation_text = {}
            self._chart_annotation_mode = "analysis"
            self._candles, self._data_origin, self._market_venue = entry
        if origin == "DELAYED" and key[1] == Timeframe.DAY_1.value and get_instrument_spec(key[0]).theater in _EQUITY_THEATERS:
            try:
                self._store.save_daily_quotes(key[0], venue, received_at, candles)
            except sqlite3.Error:
                _LOG.warning("Could not store daily quotes for %s", key[0])

    def set_weights(
        self,
        *,
        chart: int,
        anomaly: int,
        official: int,
        intel: int,
    ) -> dict[str, object]:
        weights = BriefingWeights(
            chart=chart,
            anomaly=anomaly,
            official=official,
            intel=intel,
        )
        self._weights = weights
        self._store.save_weights(weights)
        return self.payload()

    def _fetch_tf_candles(self, symbol: str, tf: Timeframe) -> tuple[str, list[Candle], str, datetime, str]:
        if self._candle_fetcher is not None:
            return tf.value, self._candle_fetcher(symbol, tf), "custom", datetime.now(tz=UTC), "LIVE"
        if symbol in YAHOO_DAILY_EQUITY_SYMBOLS:
            if tf is not Timeframe.DAY_1:
                raise ValidationError("이 지수·주식은 일간 시세만 지원해요.")
            candles = fetch_yahoo_daily_equity(symbol, as_of=datetime.now(tz=UTC))
            if not candles:
                raise RuntimeError("공개 일간 시세를 받지 못했어요.")
            return tf.value, candles, "yahoo", datetime.now(tz=UTC), "DELAYED"
        inst = get_instrument_spec(symbol)
        if inst.theater is MarketTheater.US_EQUITY:
            source = UsEquityUnifiedSource()
            result = source.collect(symbol=symbol)
            received_at = datetime.now(tz=UTC)
            candles = [rec.payload for rec in result.records if isinstance(rec.payload, Candle) and rec.available_at <= received_at]
            if not candles:
                raise RuntimeError(result.warning or "미국 시세 수신 실패")
            venue = result.records[0].source_name
            origin = "DELAYED" if result.status == "delayed" else "LIVE"
            return tf.value, candles, venue, received_at, origin
        if inst.theater is MarketTheater.MACRO:
            source_m = MacroSeriesUnifiedSource()
            result = source_m.collect(symbol=symbol)
            received_at = datetime.now(tz=UTC)
            candles = [rec.payload for rec in result.records if isinstance(rec.payload, Candle)]
            if not candles:
                raise RuntimeError(result.warning or "거시 지표 수신 실패")
            venue = result.records[0].source_name
            return tf.value, candles, venue, received_at, "DELAYED"

        source_c = PublicKlinesUnifiedSource(timeframe=tf, bars=96)
        result = source_c.collect(symbol=symbol)
        candles = [rec.payload for rec in result.records if isinstance(rec.payload, Candle)]
        if not candles:
            raise RuntimeError(result.warning or "시세 수신 실패")
        venue = result.records[0].source_name
        return tf.value, candles, venue, result.fetched_at_utc, "LIVE"

    def refresh_all(self) -> dict[str, object]:
        """Fetch latest live public candles (multi-TF) + parallel RSS/FRED feeds & re-compile PDB."""
        warnings: list[str] = []
        symbol, timeframe = self._symbol, self._timeframe
        inst = get_instrument_spec(symbol)
        if inst.theater is MarketTheater.CRYPTO:
            all_tfs = [Timeframe(t["value"]) for t in SUPPORTED_TIMEFRAMES]
        else:
            all_tfs = [timeframe]
        live_ok = False

        with ThreadPoolExecutor(max_workers=len(all_tfs)) as pool:
            futures = {pool.submit(self._fetch_tf_candles, symbol, tf): tf for tf in all_tfs}
            for fut, tf in futures.items():
                try:
                    tf_key, live_candles, venue, fetched_at, origin = fut.result()
                    if len(live_candles) >= 10:
                        self._cache_market_bars((symbol, tf_key), live_candles, venue, fetched_at, origin)
                        if tf == timeframe:
                            live_ok = True
                except Exception:
                    pass

        if not live_ok:
            self._market_refresh_failures.add((symbol, timeframe.value))
            if (symbol, timeframe) == (self._symbol, self._timeframe):
                warnings.append("새 시세를 받지 못해 직전 관제 자료를 유지했어요.")

        # Independent cross-market reference refresh (never blocks primary symbol)
        if self._candle_fetcher is None:
            for ref_sym, ref_tf in (
                ("BTCUSDT", Timeframe.DAY_1),
                ("QQQ", Timeframe.DAY_1),
                ("US10Y", Timeframe.DAY_1),
                ("DXY", Timeframe.DAY_1),
                ("USDKRW", Timeframe.DAY_1),
            ):
                if ref_sym == symbol and ref_tf in all_tfs:
                    continue
                try:
                    _, ref_bars, ref_venue, fetched_at, ref_origin = self._fetch_tf_candles(ref_sym, ref_tf)
                    if len(ref_bars) >= 5 and (ref_sym, ref_tf) != (self._symbol, self._timeframe):
                        self._cache_market_bars((ref_sym, ref_tf.value), ref_bars, ref_venue, fetched_at, ref_origin)
                except Exception:
                    pass
            try:
                krw_px = fetch_upbit_btc_krw_price(timeout=2.5)
                if krw_px is not None:
                    self._btc_krw_price = krw_px
            except Exception:
                pass

        try:
            snap = self._collector.collect_all()
            converted = [
                _convert_macro_feed_item(it)
                for it in snap.items
                if not it.source_name.startswith("샘플")
            ]
            if converted:
                self._store.upsert_many_intel(converted)
            self._feed_source_statuses = [st.as_dict() for st in snap.source_statuses]
            if snap.warnings and not converted:
                warnings.append("일부 해외 정책·뉴스 피드 응답이 지연되어 저장된 첩보망을 유지했어요.")
        except Exception:
            warnings.append("해외 뉴스 피드 연결이 지연되어 저장된 보고 항목으로 정제했어요.")

        now_utc = datetime.now(tz=UTC)
        now_label = now_utc.strftime("%Y-%m-%d %H:%M UTC")
        self._last_refreshed_at = now_label
        self._feed_warnings = warnings
        self._store.touch_refreshed_at(now_label)
        self._store.save_source_telemetry(self._market_venue, self._feed_source_statuses)

        self.grade_due_forecasts(as_of_utc=now_utc)
        if self._candles:
            brief, _items = self.current_brief()
            self._store.record_brief_snapshot(brief)
            if self._data_origin not in {"SEED", "UNAVAILABLE"} and any(c.known_at <= now_utc for c in self._candles):
                self.lock_current_forecast(issued_at_utc=now_utc, return_payload=False)
        return self.payload()

    def submit_intel(
        self,
        *,
        raw_text: str,
        item_type_str: str = "official_remark",
        speaker_name: str = "",
        speaker_role: str = "",
        source_name: str = "",
        use_ai: bool = True,
    ) -> dict[str, object]:
        clean = raw_text.strip()
        if not clean:
            raise ValidationError("상황실에 접수할 발언이나 첩보 문장을 입력해 주세요.")

        type_val = item_type_str.strip().lower()
        item_type = (
            IntelType(type_val)
            if type_val in {t.value for t in IntelType}
            else IntelType.OFFICIAL_REMARK
        )

        intel_id = f"user_{uuid.uuid4().hex[:10]}"
        pub_label = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M UTC")
        decoded_item, _mode = self._ai.decode_intel(
            clean,
            intel_id=intel_id,
            published_at=pub_label,
            item_type=item_type,
            speaker_name=speaker_name,
            speaker_role=speaker_role,
            source_name=source_name,
            use_ai=use_ai,
        )
        self._store.upsert_intel(decoded_item)
        return self.payload()

    def remove_intel(self, intel_id: str) -> dict[str, object]:
        self._store.delete_intel(intel_id.strip())
        return self.payload()

    def ask_staff(self, question: str) -> dict[str, object]:
        clean = question.strip()
        if not clean:
            raise ValidationError("참모단에게 물어볼 질문을 입력해 주세요.")
        if not self._candles:
            raise ValidationError("현재 종목의 시세를 받은 뒤 참모단에 질문해 주세요.")

        brief, items = self.current_brief()
        recent_qa = self._store.list_qa(limit=6)
        answer, mode = self._ai.ask_chief_of_staff(
            clean,
            brief=brief,
            items=items,
            recent_qa=recent_qa,
        )
        self._store.append_qa(
            role="user",
            content=clean,
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            source_mode="vip",
        )
        self._store.append_qa(
            role="assistant",
            content=answer,
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            source_mode=mode,
        )
        return self.payload()

    def generate_memo(self) -> dict[str, object]:
        if not self._candles:
            raise ValidationError("현재 종목의 시세를 받은 뒤 작전평을 요청해 주세요.")
        brief, items = self.current_brief()
        memo, _mode = self._ai.generate_executive_memo(brief=brief, items=items)
        self._executive_memo = memo
        self._store.save_executive_memo(memo)
        return self.payload()

    def current_brief(
        self, *, as_of_utc: datetime | None = None, completed_only: bool = False
    ) -> tuple[PresidentDailyBrief, list[SituationIntelItem]]:
        now_utc = as_of_utc or datetime.now(tz=UTC)
        items = self._store.list_intel()
        instrument = get_instrument_spec(self._symbol)
        session_snapshot = evaluate_market_session(instrument.calendar_code, now_utc)
        event_standby = evaluate_event_standby(now_utc)
        brief = compile_president_daily_brief(
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            candles=[c for c in self._candles if c.known_at <= now_utc] if completed_only else self._candles,
            items=items,
            weights=self._weights,
            data_origin=self._data_origin,
            as_of=now_utc,
            theater=instrument.theater,
            calendar_code=instrument.calendar_code,
            currency=instrument.currency,
            session_snapshot=session_snapshot,
            widen_scenario_dispersion=event_standby.widen_scenario_dispersion,
            pattern_sample_lookup=self._store.pattern_graded_counts(),
        )
        return brief, items

    def run_market_exercise(self, preset: str, *, as_of: datetime) -> dict:
        """No writes to the live briefing, market context, or forecast ledger."""
        return run_exercise(
            preset, instrument=get_instrument_spec(self._symbol), timeframe=self._timeframe.value, origin=self._data_origin,
            at=as_of, candles=self._candles, intel=self._store.list_intel(), weights=self._weights,
        )

    def lock_current_forecast(
        self,
        *,
        vip_stance: str = "none",
        issued_at_utc: datetime | None = None,
        horizon_bars: int = 24,
        return_payload: bool = True,
    ) -> dict[str, object]:
        """Persist the 3-scenario brief into the immutable append-only Inspectorate ledger."""
        stance = vip_stance.strip().lower()
        if stance not in {"none", "up", "flat", "down"}:
            raise ValidationError("VIP 판단 방향은 none, up, flat, down 중 하나여야 합니다.")
        now_utc = (
            issued_at_utc.astimezone(UTC)
            if issued_at_utc is not None and issued_at_utc.tzinfo
            else (issued_at_utc.replace(tzinfo=UTC) if issued_at_utc is not None else datetime.now(tz=UTC))
        )
        if self._data_origin in {"SEED", "UNAVAILABLE"} or not any(c.known_at <= now_utc for c in self._candles):
            raise ValidationError("실제 마감 시세를 받아야 판단을 기록할 수 있어요.")
        if not 2 <= horizon_bars <= 200:
            raise ValidationError("채점 관측 기간은 2~200봉 단위로 선택해 주세요.")
        # Recompute from completed prices only; live bars must not affect the sealed prediction or anchor.
        eff_brief = self.current_brief(as_of_utc=now_utc, completed_only=True)[0]
        instrument = get_instrument_spec(eff_brief.symbol)
        bucket = int(now_utc.timestamp() // max(60, int(Timeframe(eff_brief.timeframe).duration.total_seconds())))
        fid = f"fc_{eff_brief.symbol}_{eff_brief.timeframe}_{bucket}"
        rec = build_immutable_forecast_record(
            forecast_id=fid,
            symbol=eff_brief.symbol,
            timeframe=eff_brief.timeframe,
            theater=instrument.theater.value,
            pattern_code=eff_brief.desk5.pattern_code,
            issued_at_utc=now_utc,
            anchor_close=eff_brief.desk1.latest_close,
            up_prob_pct=eff_brief.up_prob_pct,
            flat_prob_pct=eff_brief.flat_prob_pct,
            down_prob_pct=eff_brief.down_prob_pct,
            desk1_score=eff_brief.desk1.technical_score,
            desk2_score=eff_brief.desk2.flow_score,
            desk3_score=eff_brief.desk5.official_score,
            desk4_score=eff_brief.desk5.intel_score,
            weights_chart=eff_brief.weights.chart,
            weights_anomaly=eff_brief.weights.anomaly,
            weights_official=eff_brief.weights.official,
            weights_intel=eff_brief.weights.intel,
            posture_level=eff_brief.posture_level,
            invalidation_price=eff_brief.desk6.invalidation_price,
            horizon_bars=horizon_bars,
            vip_stance=stance,
        )
        self._store.append_inspectorate_forecast(rec)
        if stance != "none":
            self._record_forecast_call(fid, stance, "VIP 판단 등록", now_utc)
        return self.payload() if return_payload else {}

    def _record_forecast_call(self, forecast_id: str, stance: str, memo: str, now_utc: datetime) -> None:
        record = self._store.get_inspectorate_forecast(forecast_id)
        if record is None or not record.verify_integrity():
            raise ValidationError("봉인된 예측을 찾지 못했어요.")
        if stance == "none" or not record.issued_at_utc <= now_utc < record.issued_at_utc + Timeframe(record.timeframe).duration:
            raise ValidationError("발행 직후 한 봉 단위 안에만 개인 판단을 남길 수 있어요.")
        if record.vip_stance == stance:
            return
        if record.vip_stance != "none":
            raise ValidationError("이미 기록한 개인 판단은 바꿀 수 없어요.")
        self._store.append_inspectorate_approval(
            VipApprovalEntry(f"vip_{uuid.uuid4().hex[:10]}", "forecast_call", forecast_id, "approved", stance, memo, now_utc)
        )

    def grade_due_forecasts(
        self,
        candles_override: Sequence[Candle] | None = None,
        *,
        as_of_utc: datetime | None = None,
    ) -> int:
        """Grade any expired ungraded forecasts strictly from post-issue, pre-expiry candles."""
        now_utc = (
            as_of_utc.astimezone(UTC)
            if as_of_utc is not None and as_of_utc.tzinfo
            else (as_of_utc.replace(tzinfo=UTC) if as_of_utc is not None else datetime.now(tz=UTC))
        )
        due = self._store.list_ungraded_due_forecasts(now_utc)
        graded_count = 0
        sources: dict[tuple[str, str], tuple[list[Candle], str]] = {}
        equity_history: dict[tuple[str, date], list[Candle]] = {}
        for rec in due:
            if not rec.verify_integrity():
                _LOG.warning("Skipping forecast with invalid digest: %s", rec.forecast_id)
                continue
            equity = rec.theater in {theater.value for theater in _EQUITY_THEATERS}
            session_day = equity_outcome_session(rec) if equity else None
            if equity and (session_day is None or now_utc < datetime.combine(session_day + timedelta(days=1), time.min, UTC)):
                continue  # No normalized, completed daily bar is available yet.
            if candles_override is not None:
                bars = list(candles_override)
            elif rec.symbol == self._symbol and rec.timeframe == self._timeframe.value:
                bars = self._candles if self._data_origin not in {"SEED", "UNAVAILABLE"} else []
            else:
                key = (rec.symbol, rec.timeframe)
                if key not in sources:
                    tf = Timeframe(rec.timeframe)
                    if equity:
                        resolved, origin, _ = self._resolve_local_candles(rec.symbol, tf)
                    else:
                        resolved, origin, _ = self._resolve_candles(rec.symbol, tf, try_live=self._allow_live_market)
                    sources[key] = (resolved, origin)
                resolved, origin = sources[key]
                bars = resolved if origin not in {"SEED", "UNAVAILABLE"} else []
            grading = grade_due_forecast(rec, bars, as_of_utc=now_utc) if bars else None
            if grading is None and candles_override is None and self._allow_live_market:
                if rec.theater == "crypto":
                    try:
                        history = fetch_spot_maturity_candles(rec.symbol, Timeframe(rec.timeframe), rec.expires_at_utc)
                        grading = grade_due_forecast(rec, history, as_of_utc=now_utc)
                    except DataSourceError:
                        pass  # Keep it pending rather than substituting example data.
                elif session_day is not None:
                    target = (rec.symbol, session_day)
                    if target not in equity_history:
                        equity_history[target] = fetch_equity_session_bars(rec.symbol, session_day, session_day)
                    grading = grade_due_forecast(rec, equity_history[target], as_of_utc=now_utc)
            if grading is not None and self._store.save_inspectorate_grading(grading):
                graded_count += 1
        return graded_count

    def submit_inspectorate_approval(
        self,
        *,
        target_type: str,
        target_id: str,
        decision: str,
        vip_stance: str = "none",
        memo: str = "",
    ) -> dict[str, object]:
        """Record VIP approval/deferral/rejection. Weight changes apply ONLY upon explicit approval."""
        t_type = target_type.strip().lower()
        dec = decision.strip().lower()
        stance = vip_stance.strip().lower()
        if t_type not in {"weight_proposal", "forecast_call"}:
            raise ValidationError("결재 대상 유형은 weight_proposal 또는 forecast_call 이어야 합니다.")
        if dec not in {"approved", "deferred", "rejected"}:
            raise ValidationError("결재 결정은 approved, deferred, rejected 중 하나여야 합니다.")
        if stance not in {"none", "up", "flat", "down"}:
            raise ValidationError("VIP 판단은 none, up, flat, down 중 하나여야 합니다.")
        clean_id = target_id.strip()
        if not clean_id:
            raise ValidationError("결재 대상 ID가 비어 있습니다.")

        now_utc = datetime.now(tz=UTC)
        if t_type == "forecast_call":
            if dec != "approved":
                raise ValidationError("개인 판단은 방향을 선택해 기록해 주세요.")
            self._record_forecast_call(clean_id, stance, memo.strip(), now_utc)
            return self.payload()
        report = self.inspectorate_report(as_of_utc=now_utc)
        prop = report["weight_proposal"]
        if prop["proposal_id"] != clean_id or not prop["has_changes"] or prop["status"] in {"approved", "rejected"}:  # type: ignore[index]
            raise ValidationError("이미 처리됐거나 바뀐 조정안이에요. 현재 건의를 다시 확인해 주세요.")
        weights = None
        if dec == "approved":
            sug = prop["suggested_weights"]  # type: ignore[index]
            weights = BriefingWeights(
                chart=int(sug["chart"]),
                anomaly=int(sug["anomaly"]),
                official=int(sug["official"]),
                intel=int(sug["intel"]),
            )

        self._store.append_inspectorate_approval(
            VipApprovalEntry(
                approval_id=f"apr_{uuid.uuid4().hex[:10]}",
                target_type=t_type,
                target_id=clean_id,
                decision=dec,
                vip_stance="none",
                memo=memo.strip(),
                created_at_utc=now_utc,
            ),
            weights=weights,
        )
        if weights is not None:
            self._weights = weights
        return self.payload()

    def inspectorate_report(self, *, as_of_utc: datetime | None = None) -> dict[str, object]:
        ref = as_of_utc or datetime.now(tz=UTC)
        ref = ref.astimezone(UTC) if ref.tzinfo else ref.replace(tzinfo=UTC)
        records = self._store.list_inspectorate_forecasts(limit=-1)
        gradings = self._store.list_inspectorate_gradings(limit=-1)
        approvals = self._store.list_inspectorate_approvals(include_weight_since=ref - timedelta(days=30))
        cur_w = {
            "chart": self._weights.chart,
            "anomaly": self._weights.anomaly,
            "official": self._weights.official,
            "intel": self._weights.intel,
        }
        base_report = build_monthly_inspectorate_report(
            records=records,
            gradings=gradings,
            current_weights=cur_w,
            approvals=approvals,
            as_of_utc=ref,
        )
        prop_id = str(base_report["weight_proposal"]["proposal_id"])  # type: ignore[index]
        latest_dec = next(
            (a.decision for a in reversed(approvals) if a.target_type == "weight_proposal" and a.target_id == prop_id
             and a.created_at_utc <= ref),
            None,
        )
        if latest_dec is not None:
            base_report["weight_proposal"]["status"] = latest_dec  # type: ignore[index]
        return base_report

    def _market_source_status(self) -> dict[str, object]:
        provider = {
            "yahoo": "Yahoo Finance", "yahoo_delayed": "Yahoo Finance", "stooq": "Stooq",
        }.get(self._market_venue, self._market_venue.upper())
        if self._data_origin == "LIVE":
            venue_name = (
                "Bybit 현물 시세"
                if self._market_venue == "bybit"
                else "Binance Vision 예비 시세"
                if self._market_venue == "binance_vision"
                else "실시간 공개 시세"
            )
            status = "fallback" if self._market_venue == "binance_vision" else "ok"
            msg = (
                f"{venue_name} 정상 수신 ({len(self._candles)}봉)"
                if status == "ok"
                else f"기본 경로 지연으로 {venue_name} 전환 수신"
            )
        elif self._data_origin == "DELAYED":
            venue_name = f"{provider} 일간 시세 (지연)"
            status = "delayed"
            msg = f"무료 일봉·지연 시세 기준 ({len(self._candles)}봉)"
        elif self._data_origin == "SNAPSHOT":
            venue_name = "로컬 시세 스냅샷" if self._market_venue == "snapshot" else f"{provider} 일간 시세 (저장본)"
            status = "cached"
            msg = f"저장된 시세 스냅샷 사용 ({len(self._candles)}봉)"
        elif self._data_origin == "UNAVAILABLE":
            venue_name = "Yahoo Finance 일간 시세"
            status = "unavailable"
            msg = "확인 가능한 일간 시세가 아직 없어요."
        else:
            venue_name = "내장 예시 시세"
            status = "seed"
            msg = "내장 예시 시세 (극단 경보 제한)"
        key = (self._symbol, self._timeframe.value)
        if key in self._market_refresh_failures:
            status = "refresh_failed"
            msg = "마지막 갱신에서 새 시세를 받지 못했어요."
        cache_entry = self._candle_cache.get(key)
        received_at = (
            self._market_receipts.get(key)
            if cache_entry is not None and cache_entry[0] is self._candles and self._data_origin in {"LIVE", "DELAYED", "SNAPSHOT"}
            else None
        )
        return {
            "name": venue_name,
            "kind": "market",
            "status": status,
            "item_count": len(self._candles),
            "last_ok_at": received_at.strftime("%Y-%m-%d %H:%M UTC") if received_at else "-",
            "received_at_utc": received_at.isoformat() if received_at else None,
            "message": msg,
        }

    def payload(self, *, record_baseline: bool = True) -> dict[str, object]:
        now_utc = datetime.now(tz=UTC)
        instrument = get_instrument_spec(self._symbol)
        brief, items = self.current_brief()
        if self._candles and record_baseline and self._store.snapshot_count(self._symbol, self._timeframe.value) == 0:
            self._store.record_brief_snapshot(brief)
        prev_snapshot = self._store.get_comparison_snapshot(brief)
        brief_delta = compute_brief_delta(brief, prev_snapshot)

        series_by_tf: dict[str, list[Candle]] = {self._timeframe.value: self._candles}
        for tf_meta in SUPPORTED_TIMEFRAMES if instrument.theater is MarketTheater.CRYPTO else ():
            tf_val = tf_meta["value"]
            if tf_val == self._timeframe.value:
                continue
            cached_entry = self._candle_cache.get((self._symbol, tf_val))
            if cached_entry is not None:
                series_by_tf[tf_val] = cached_entry[0]
            elif self._data_origin == "SEED":
                series_by_tf[tf_val] = build_fallback_situation_candles(
                    self._symbol, Timeframe(tf_val), now=now_utc
                )
        timeframe_consensus = build_timeframe_consensus(series_by_tf, as_of=now_utc).as_dict()

        spike_timestamps = {
            e.timestamp_ms for e in brief.desk2.events if e.volume_multiple >= Decimal("1.8")
        }
        candle_rows = self._chart_rows(self._candles, spike_timestamps)
        sym_label = next(
            (s["label"] for s in SUPPORTED_SYMBOLS if s["value"] == self._symbol),
            self._symbol,
        )
        tf_label = next(
            (t["label"] for t in SUPPORTED_TIMEFRAMES if t["value"] == self._timeframe.value),
            self._timeframe.value,
        )
        session_snapshot = evaluate_market_session(instrument.calendar_code, now_utc)
        event_standby = evaluate_event_standby(now_utc)

        def _ref_series(sym: str, tf: Timeframe = Timeframe.DAY_1) -> list[Candle]:
            if sym == self._symbol and self._timeframe == tf:
                return self._candles
            cached = self._candle_cache.get((sym, tf.value))
            if cached is not None:
                return cached[0]
            return build_fallback_situation_candles(sym, tf, now=now_utc, count=30)

        btc_ref = _ref_series("BTCUSDT", Timeframe.DAY_1)
        qqq_ref = _ref_series("QQQ", Timeframe.DAY_1)
        us10y_ref = _ref_series("US10Y", Timeframe.DAY_1)
        dxy_ref = _ref_series("DXY", Timeframe.DAY_1)
        usdkrw_ref = _ref_series("USDKRW", Timeframe.DAY_1)
        btc_usd_px = btc_ref[-1].close if btc_ref else None
        usdkrw_px = usdkrw_ref[-1].close if usdkrw_ref else None
        cross_market = build_cross_market_report(
            btc_candles=btc_ref,
            qqq_candles=qqq_ref,
            us10y_candles=us10y_ref,
            dxy_candles=dxy_ref,
            btc_krw_price=self._btc_krw_price,
            btc_usd_price=btc_usd_px,
            usdkrw_rate=usdkrw_px,
            event_standby_label=event_standby.standby_label,
            event_is_standby=event_standby.is_standby,
            as_of_utc=now_utc,
        )

        theater_sessions = [
            {
                "theater": th.value,
                "theater_label": THEATER_LABELS_KO[th],
                "is_delayed": (
                    (th is instrument.theater and self._data_origin == "DELAYED")
                    or (self._candle_cache.get((ref_sym, Timeframe.DAY_1.value), (None, "SEED", ""))[1] == "DELAYED")
                ),
                **evaluate_market_session(cal, now_utc).as_dict(),
            }
            for th, cal, ref_sym in (
                (MarketTheater.CRYPTO, CalendarCode.CRYPTO_24_7, "BTCUSDT"),
                (MarketTheater.US_EQUITY, CalendarCode.US_EQUITY, "QQQ"),
                (MarketTheater.KR_EQUITY, CalendarCode.KR_EQUITY, "KOSPI"),
                (MarketTheater.MACRO, CalendarCode.MACRO_DAILY, "US10Y"),
            )
        ]
        return {
            "live_trading_enabled": False,
            "simulation_only": True,
            "symbol": self._symbol,
            "symbol_label": sym_label,
            "supported_symbols": list(SUPPORTED_SYMBOLS),
            "timeframe": self._timeframe.value,
            "timeframe_label": tf_label,
            "supported_timeframes": [
                t for t in SUPPORTED_TIMEFRAMES if instrument.theater is MarketTheater.CRYPTO or t["value"] == "1d"
            ],
            "theater": instrument.theater.value,
            "theater_label": instrument.theater_label,
            "instrument": instrument.as_dict(),
            "session_status": session_snapshot.as_dict(),
            "theater_sessions": theater_sessions,
            "is_delayed": self._data_origin == "DELAYED" or (
                self._data_origin == "SNAPSHOT" and self._market_venue != "snapshot"
            ),
            "event_standby": event_standby.as_dict(as_of_utc=now_utc),
            "cross_market": cross_market.as_dict(),
            "inspectorate": self.inspectorate_report(as_of_utc=now_utc),
            "data_origin": self._data_origin,
            "data_origin_label": _ORIGIN_LABELS.get(self._data_origin, self._data_origin),
            "market_venue": self._market_venue,
            "last_refreshed_at": self._last_refreshed_at,
            "ai_enabled": self._ai.is_configured,
            "ai_stats": self._ai.stats(),
            "feed_warnings": list(self._feed_warnings),
            "source_statuses": [self._market_source_status(), *self._feed_source_statuses],
            "brief_delta": brief_delta,
            "timeframe_consensus": timeframe_consensus,
            "brief": brief.as_dict(items),
            "chart_series": {
                "candles": candle_rows,
            },
            "chart_annotations": self._chart_annotations_payload(brief),
            "chart_annotation_mode": (
                self._chart_annotation_mode
                if self._chart_annotation_key == (self._symbol, self._timeframe.value)
                else "analysis"
            ),
            "executive_memo": self._executive_memo,
            "qa_messages": self._store.list_qa(limit=30),
        }

    def _chart_annotations_payload(self, brief: PresidentDailyBrief) -> list[dict[str, object]]:
        if self._data_origin in {"SEED", "UNAVAILABLE"}:
            return []
        d1 = brief.desk1
        key = (self._symbol, self._timeframe.value)
        definitions = (
            ("support", "support", float(d1.support_price), "지지선", "제1본부 기술 분석", d1.summary_line, "#38bdf8"),
            ("resistance", "resistance", float(d1.resistance_price), "저항선", "제1본부 기술 분석", d1.summary_line, "#f59e0b"),
            ("invalidation", "invalidation", float(brief.desk6.invalidation_price), "판단 폐기 기준", "제6본부 레드팀", brief.desk6.invalidation_rule, "#f43f5e"),
        )
        rows: list[dict[str, object]] = []
        for anchor_id, kind, price, label, source, detail, color in definitions:
            if price <= 0:
                continue
            ai_label, ai_detail = self._chart_annotation_text.get(anchor_id, (label, detail)) if self._chart_annotation_key == key else (label, detail)
            rows.append({
                "id": anchor_id,
                "kind": kind,
                "price": price,
                "label": ai_label,
                "detail": ai_detail,
                "source": source,
                "origin": "ai" if self._chart_annotation_key == key and anchor_id in self._chart_annotation_text else "analysis",
                "color": color,
            })
        return rows
