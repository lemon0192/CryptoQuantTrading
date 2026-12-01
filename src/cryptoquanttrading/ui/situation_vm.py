"""ViewModel orchestrating the 6-Desk White House Situation Room & VIP Briefings."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.adapters.disclosures import (
    build_seed_disclosures,
    fetch_dart_disclosures,
)
from cryptoquanttrading.adapters.kr_market_sources import (
    KrEquityUnifiedSource,
    build_seed_kr_investor_flow,
)
from cryptoquanttrading.adapters.macro.feeds import HttpTextGetter, MacroFeedCollector
from cryptoquanttrading.adapters.sources import PublicKlinesUnifiedSource
from cryptoquanttrading.adapters.us_macro_sources import (
    MacroSeriesUnifiedSource,
    UsEquityUnifiedSource,
    fetch_upbit_btc_krw_price,
)
from cryptoquanttrading.core.markets.events import evaluate_event_standby
from cryptoquanttrading.core.markets.sessions import evaluate_market_session
from cryptoquanttrading.core.research.command_ops import (
    HoldingPosition,
    StaffDebateTranscript,
    WarGameResult,
    build_periodic_report,
    due_periodic_slots,
    evaluate_holdings_exposure,
    simulate_war_game,
)
from cryptoquanttrading.core.research.cross_market import build_cross_market_report
from cryptoquanttrading.core.research.disclosures import (
    DisclosureRecord,
    KrInvestorFlowSnapshot,
    analyze_kr_supply_demand,
    build_us_to_kr_preopen_brief,
    disclosure_to_intel_item,
    evaluate_cross_checks_7_to_12,
)
from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.inspectorate import (
    VipApprovalEntry,
    build_immutable_forecast_record,
    build_monthly_inspectorate_report,
    grade_due_forecast,
)
from cryptoquanttrading.core.research.macro import MacroDirection, MacroDomain, MacroIntelItem
from cryptoquanttrading.core.research.situation_room import (
    BriefingWeights,
    ImpactDirection,
    IntelDomain,
    IntelType,
    PresidentDailyBrief,
    SituationIntelItem,
    TrustTier,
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
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.situation_store import SituationRoomStore
from cryptoquanttrading.storage.snapshots import load_snapshot_candles

SUPPORTED_SYMBOLS: tuple[dict[str, str], ...] = (
    {"value": "BTCUSDT", "label": "BTCUSDT · 비트코인"},
    {"value": "ETHUSDT", "label": "ETHUSDT · 이더리움"},
    {"value": "SOLUSDT", "label": "SOLUSDT · 솔라나"},
    {"value": "SPY", "label": "[미국] SPY · S&P 500 ETF"},
    {"value": "QQQ", "label": "[미국] QQQ · 나스닥 100 ETF"},
    {"value": "SOXX", "label": "[미국] SOXX · 반도체 ETF"},
    {"value": "IBIT", "label": "[미국] IBIT · BTC 현물 ETF"},
    {"value": "DXY", "label": "[거시] DXY · 달러 인덱스"},
    {"value": "US10Y", "label": "[거시] US10Y · 미 10년물 금리"},
    {"value": "US2Y", "label": "[거시] US2Y · 미 2년물 금리"},
    {"value": "VIX", "label": "[거시] VIX · 변동성 지수"},
    {"value": "USDKRW", "label": "[거시] USDKRW · 원/달러 환율"},
    {"value": "005930", "label": "[한국] 005930 · 삼성전자"},
    {"value": "000660", "label": "[한국] 000660 · SK하이닉스"},
    {"value": "069500", "label": "[한국] 069500 · KODEX 200"},
)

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
    "005930": Decimal("58400"),
    "000660": Decimal("189500"),
    "069500": Decimal("34200"),
}

_ORIGIN_LABELS: dict[str, str] = {
    "LIVE": "실시간 공개 거래소 시세",
    "DELAYED": "무료 일봉 · 지연 시세",
    "SNAPSHOT": "저장된 시세 스냅샷",
    "SEED": "내장 기준 시세 (예시 · 일제 갱신 전)",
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
        self._ai = ai if ai is not None else SituationGatewayAI()
        self._collector = MacroFeedCollector(http_get=http_get, timeout_seconds=5.0)
        self._candle_fetcher = candle_fetcher
        self._allow_live_market = allow_live_market

        saved = self._store.load_state()
        raw_sym = str(saved["symbol"]).upper()
        self._symbol = (
            raw_sym if raw_sym in {s["value"] for s in SUPPORTED_SYMBOLS} else "BTCUSDT"
        )
        raw_tf = str(saved["timeframe"])
        self._timeframe = (
            Timeframe(raw_tf)
            if raw_tf in {t["value"] for t in SUPPORTED_TIMEFRAMES}
            else Timeframe.HOUR_1
        )
        self._weights: BriefingWeights = saved["weights"]  # type: ignore[assignment]
        self._executive_memo: str = str(saved["executive_memo"])
        self._last_refreshed_at: str = str(saved["last_refreshed_at"])
        self._feed_warnings: list[str] = []
        self._candle_cache: dict[tuple[str, str], tuple[list[Candle], str, str]] = {}
        self._btc_krw_price: Decimal | None = None
        self._disclosures: list[DisclosureRecord] = build_seed_disclosures()
        self._kr_flow_by_symbol: dict[str, KrInvestorFlowSnapshot] = {}
        self._last_war_game: WarGameResult | None = None
        self._last_debate: StaffDebateTranscript | None = None
        self._market_venue: str = str(saved.get("market_venue") or "seed")
        self._market_fetched_at: str = self._last_refreshed_at
        raw_statuses = saved.get("source_statuses")
        self._feed_source_statuses: list[dict[str, object]] = (
            list(raw_statuses) if isinstance(raw_statuses, list) else []
        )

        self._candles, self._data_origin, self._market_venue = self._resolve_candles(
            self._symbol, self._timeframe, try_live=self._allow_live_market
        )
        # Auto-grade any forecasts that matured while the app was closed
        self.grade_due_forecasts()
        self.catch_up_periodic_reports(is_catchup=True)

    @property
    def symbol(self) -> str:
        return self._symbol

    @property
    def timeframe(self) -> Timeframe:
        return self._timeframe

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
                    self._candle_cache[cache_key] = (fetched, "LIVE", "custom")
                    return fetched, "LIVE", "custom"
            except Exception:
                pass
        elif try_live:
            try:
                _tf_key, live, venue, fetched_at, origin = self._fetch_tf_candles(symbol, timeframe)
                if len(live) >= 10:
                    self._market_fetched_at = fetched_at.strftime("%H:%M UTC")
                    self._candle_cache[cache_key] = (live, origin, venue)
                    return live, origin, venue
            except Exception:
                pass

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

        seeded = build_fallback_situation_candles(symbol, timeframe)
        self._candle_cache[cache_key] = (seeded, "SEED", "seed")
        return seeded, "SEED", "seed"

    def set_context(self, symbol: str, timeframe_str: str) -> dict[str, object]:
        sym = symbol.strip().upper()
        if sym not in {s["value"] for s in SUPPORTED_SYMBOLS}:
            raise ValidationError(f"지원하지 않는 관제 종목이에요: {symbol}")
        tf_clean = timeframe_str.strip()
        if tf_clean not in {t["value"] for t in SUPPORTED_TIMEFRAMES}:
            raise ValidationError(f"지원하지 않는 시간 단위예요: {timeframe_str}")

        self._symbol = sym
        self._timeframe = Timeframe(tf_clean)
        self._store.save_context(self._symbol, self._timeframe.value)
        self._candles, self._data_origin, self._market_venue = self._resolve_candles(
            self._symbol, self._timeframe, try_live=self._allow_live_market
        )
        return self.payload()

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
        inst = get_instrument_spec(symbol)
        if inst.theater is MarketTheater.US_EQUITY:
            source = UsEquityUnifiedSource()
            result = source.collect(symbol=symbol)
            candles = [rec.payload for rec in result.records if isinstance(rec.payload, Candle)]
            if not candles:
                raise RuntimeError(result.warning or "미국 시세 수신 실패")
            venue = result.records[0].source_name
            origin = "DELAYED" if result.status == "delayed" else "LIVE"
            return tf.value, candles, venue, result.fetched_at_utc, origin
        if inst.theater is MarketTheater.MACRO:
            source_m = MacroSeriesUnifiedSource()
            result = source_m.collect(symbol=symbol)
            candles = [rec.payload for rec in result.records if isinstance(rec.payload, Candle)]
            if not candles:
                raise RuntimeError(result.warning or "거시 지표 수신 실패")
            venue = result.records[0].source_name
            return tf.value, candles, venue, result.fetched_at_utc, "DELAYED"
        if inst.theater is MarketTheater.KR_EQUITY:
            kr_res = KrEquityUnifiedSource().collect(symbol=symbol)
            candles = [rec.payload for rec in kr_res.records if isinstance(rec.payload, Candle)]
            if not candles:
                raise RuntimeError(kr_res.warning or "한국 시세 수신 실패")
            return tf.value, candles, kr_res.source_name, kr_res.fetched_at_utc, "DELAYED"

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
        inst = get_instrument_spec(self._symbol)
        if inst.theater is MarketTheater.CRYPTO:
            all_tfs = [Timeframe(t["value"]) for t in SUPPORTED_TIMEFRAMES]
        else:
            all_tfs = [self._timeframe]
        live_ok = False

        with ThreadPoolExecutor(max_workers=len(all_tfs)) as pool:
            futures = {pool.submit(self._fetch_tf_candles, self._symbol, tf): tf for tf in all_tfs}
            for fut, tf in futures.items():
                try:
                    tf_key, live_candles, venue, fetched_at, origin = fut.result()
                    if len(live_candles) >= 10:
                        self._candle_cache[(self._symbol, tf_key)] = (live_candles, origin, venue)
                        if tf == self._timeframe:
                            self._candles = live_candles
                            self._data_origin = origin
                            self._market_venue = venue
                            self._market_fetched_at = fetched_at.strftime("%H:%M UTC")
                            live_ok = True
                except Exception:
                    if tf == self._timeframe:
                        warnings.append("실시간 시세 연결이 지연되어 직전 정상 기준 시세를 유지했어요.")

        if not live_ok and self._data_origin == "SEED" and not warnings:
            warnings.append("실시간 시세 연결이 지연되어 직전 기준 시세를 유지했어요.")

        # Independent cross-market reference refresh (never blocks primary symbol)
        if self._candle_fetcher is None:
            for ref_sym, ref_tf in (
                ("BTCUSDT", Timeframe.DAY_1),
                ("SPY", Timeframe.DAY_1),
                ("QQQ", Timeframe.DAY_1),
                ("069500", Timeframe.DAY_1),
                ("US10Y", Timeframe.DAY_1),
                ("DXY", Timeframe.DAY_1),
                ("USDKRW", Timeframe.DAY_1),
            ):
                if ref_sym == self._symbol and live_ok:
                    continue
                try:
                    _, ref_bars, ref_venue, _, ref_origin = self._fetch_tf_candles(ref_sym, ref_tf)
                    if len(ref_bars) >= 5:
                        self._candle_cache[(ref_sym, ref_tf.value)] = (ref_bars, ref_origin, ref_venue)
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

        try:
            dart_rows, _dart_status = fetch_dart_disclosures(limit=6)
            if dart_rows:
                self._disclosures = dart_rows
                self._store.upsert_many_intel([disclosure_to_intel_item(r) for r in dart_rows])
        except Exception:
            pass

        now_utc = datetime.now(tz=UTC)
        now_label = now_utc.strftime("%Y-%m-%d %H:%M UTC")
        self._last_refreshed_at = now_label
        self._feed_warnings = warnings
        self._store.touch_refreshed_at(now_label)
        self._store.save_source_telemetry(self._market_venue, self._feed_source_statuses)

        brief, _items = self.current_brief()
        self._store.record_brief_snapshot(brief)
        self.grade_due_forecasts(as_of_utc=now_utc)
        self.lock_current_forecast(brief=brief, issued_at_utc=now_utc)
        self.catch_up_periodic_reports(as_of_utc=now_utc, is_catchup=False)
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
        items = self._store.list_intel()
        brief = compile_president_daily_brief(
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            candles=self._candles,
            items=items,
            weights=self._weights,
            data_origin=self._data_origin,
            as_of=datetime.now(tz=UTC),
        )
        memo, _mode = self._ai.generate_executive_memo(brief=brief, items=items)
        self._executive_memo = memo
        self._store.save_executive_memo(memo)
        return self.payload()

    def _is_low_liquidity_tape(self) -> bool:
        ordered = sorted(self._candles, key=lambda c: c.open_time)
        if len(ordered) < 10:
            return False
        baseline = ordered[-10:-1]
        avg_vol = sum((c.volume for c in baseline), Decimal("0")) / Decimal(len(baseline))
        return avg_vol > 0 and ordered[-1].volume < avg_vol * Decimal("0.40")

    def current_brief(self) -> tuple[PresidentDailyBrief, list[SituationIntelItem]]:
        now_utc = datetime.now(tz=UTC)
        items = self._store.list_intel()
        instrument = get_instrument_spec(self._symbol)
        session_snapshot = evaluate_market_session(instrument.calendar_code, now_utc)
        event_standby = evaluate_event_standby(now_utc)
        brief = compile_president_daily_brief(
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            candles=self._candles,
            items=items,
            weights=self._weights,
            data_origin=self._data_origin,
            as_of=now_utc,
            theater=instrument.theater,
            calendar_code=instrument.calendar_code,
            session_snapshot=session_snapshot,
            widen_scenario_dispersion=event_standby.widen_scenario_dispersion,
            pattern_sample_lookup=self._store.pattern_graded_counts(),
            is_low_liquidity=self._is_low_liquidity_tape(),
        )
        return brief, items

    def lock_current_forecast(
        self,
        *,
        brief: PresidentDailyBrief | None = None,
        vip_stance: str = "none",
        issued_at_utc: datetime | None = None,
        horizon_bars: int = 24,
    ) -> dict[str, object]:
        """Persist the 3-scenario brief into the immutable append-only Inspectorate ledger."""
        stance = vip_stance.strip().lower()
        if stance not in {"none", "up", "flat", "down"}:
            raise ValidationError("VIP 판단 방향은 none, up, flat, down 중 하나여야 합니다.")
        eff_brief = brief if brief is not None else self.current_brief()[0]
        now_utc = (
            issued_at_utc.astimezone(UTC)
            if issued_at_utc is not None and issued_at_utc.tzinfo
            else (issued_at_utc.replace(tzinfo=UTC) if issued_at_utc is not None else datetime.now(tz=UTC))
        )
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
        if stance in {"up", "flat", "down"}:
            self._store.append_inspectorate_approval(
                VipApprovalEntry(
                    approval_id=f"vip_{uuid.uuid4().hex[:10]}",
                    target_type="forecast_call",
                    target_id=fid,
                    decision="approved",
                    vip_stance=stance,
                    memo="시나리오 발행 시점 VIP 판단 등록",
                    created_at_utc=now_utc,
                )
            )
        return self.payload()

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
        for rec in due:
            if candles_override is not None:
                bars = list(candles_override)
            elif rec.symbol == self._symbol and rec.timeframe == self._timeframe.value:
                bars = list(self._candles)
            else:
                bars, _orig, _ven = self._resolve_candles(
                    rec.symbol, Timeframe(rec.timeframe), try_live=self._allow_live_market
                )
            grading = grade_due_forecast(rec, bars, as_of_utc=now_utc)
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
        if t_type == "weight_proposal" and dec == "approved":
            report = self.inspectorate_report(as_of_utc=now_utc)
            prop = report["weight_proposal"]
            sug = prop["suggested_weights"]  # type: ignore[index]
            self._weights = BriefingWeights(
                chart=int(sug["chart"]),
                anomaly=int(sug["anomaly"]),
                official=int(sug["official"]),
                intel=int(sug["intel"]),
            )
            self._store.save_weights(self._weights)

        self._store.append_inspectorate_approval(
            VipApprovalEntry(
                approval_id=f"apr_{uuid.uuid4().hex[:10]}",
                target_type=t_type,
                target_id=clean_id,
                decision=dec,
                vip_stance=stance,
                memo=memo.strip(),
                created_at_utc=now_utc,
            )
        )
        return self.payload()

    def catch_up_periodic_reports(
        self,
        *,
        as_of_utc: datetime | None = None,
        since_utc: datetime | None = None,
        is_catchup: bool = True,
    ) -> int:
        """Generate any due 24-hour periodic reports (tagging offline gaps as 부재중 보고)."""
        now_utc = (
            as_of_utc.astimezone(UTC)
            if as_of_utc is not None and as_of_utc.tzinfo
            else (as_of_utc.replace(tzinfo=UTC) if as_of_utc is not None else datetime.now(tz=UTC))
        )
        start_utc = since_utc or (now_utc - timedelta(hours=24))
        existing = self._store.existing_periodic_keys()
        slots = due_periodic_slots(since_utc=start_utc, now_utc=now_utc, existing_keys=existing)
        if not slots:
            return 0
        brief, _items = self.current_brief()
        saved = 0
        for slot in slots:
            rec = build_periodic_report(
                slot,
                brief,
                generated_at_utc=now_utc,
                is_missed_catchup=is_catchup,
            )
            if self._store.save_periodic_report(rec):
                saved += 1
        return saved

    def run_war_game(self, scenario_prompt: str) -> dict[str, object]:
        """Run isolated What-If simulation without mutating live brief or inspectorate."""
        brief, _items = self.current_brief()
        self._last_war_game = simulate_war_game(scenario_prompt, brief)
        return self.payload()

    def run_staff_debate(self) -> dict[str, object]:
        """On-demand 2-round Bull vs. Red Team debate + Chief of Staff verdict."""
        brief, items = self.current_brief()
        self._last_debate = self._ai.generate_staff_debate(brief=brief, items=items)
        return self.payload()

    def upsert_holding(
        self,
        *,
        symbol: str,
        weight_pct: float,
        display_name: str = "",
        avg_price: str = "",
        memo: str = "",
    ) -> dict[str, object]:
        sym = symbol.strip().upper()
        if not sym:
            raise ValidationError("보유 종목 코드를 입력해 주세요.")
        if weight_pct <= 0 or weight_pct > 100:
            raise ValidationError("보유 비중(%)은 0 초과 100 이하로 입력해 주세요.")
        parsed_avg: Decimal | None = None
        if avg_price.strip():
            try:
                parsed_avg = Decimal(avg_price.strip().replace(",", ""))
            except InvalidOperation as exc:
                raise ValidationError("평균 매입가는 숫자로 입력해 주세요.") from exc
        pos = HoldingPosition(
            holding_id=f"hold-{sym.lower()}",
            symbol=sym,
            display_name=display_name.strip() or sym,
            weight_pct=Decimal(str(weight_pct)),
            avg_price=parsed_avg,
            memo=memo.strip(),
            updated_at_utc=datetime.now(tz=UTC),
        )
        self._store.upsert_holding(pos)
        return self.payload()

    def remove_holding(self, holding_id: str) -> dict[str, object]:
        self._store.delete_holding(holding_id.strip())
        return self.payload()

    def inspectorate_report(self, *, as_of_utc: datetime | None = None) -> dict[str, object]:
        records = self._store.list_inspectorate_forecasts()
        gradings = self._store.list_inspectorate_gradings()
        approvals = self._store.list_inspectorate_approvals()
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
            as_of_utc=as_of_utc,
        )
        prop_id = str(base_report["weight_proposal"]["proposal_id"])  # type: ignore[index]
        latest_dec = next(
            (a.decision for a in reversed(approvals) if a.target_type == "weight_proposal" and a.target_id == prop_id),
            None,
        )
        if latest_dec is not None:
            base_report["weight_proposal"]["status"] = latest_dec  # type: ignore[index]
        return base_report

    def _market_source_status(self) -> dict[str, object]:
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
            venue_name = f"{self._market_venue.upper()} 무료 일봉 (지연)"
            status = "delayed"
            msg = f"무료 일봉·지연 시세 기준 ({len(self._candles)}봉)"
        elif self._data_origin == "SNAPSHOT":
            venue_name = "로컬 시세 스냅샷"
            status = "cached"
            msg = f"저장된 시세 스냅샷 사용 ({len(self._candles)}봉)"
        else:
            venue_name = "내장 예시 시세"
            status = "seed"
            msg = "일제 갱신 전 내장 예시 시세 (극단 경보 제한)"
        return {
            "name": venue_name,
            "kind": "market",
            "status": status,
            "item_count": len(self._candles),
            "last_ok_at": self._market_fetched_at or self._last_refreshed_at or "-",
            "message": msg,
        }

    def payload(self) -> dict[str, object]:
        now_utc = datetime.now(tz=UTC)
        brief, items = self.current_brief()
        if self._store.snapshot_count(self._symbol, self._timeframe.value) == 0:
            self._store.record_brief_snapshot(brief)
        prev_snapshot = self._store.get_comparison_snapshot(brief)
        brief_delta = compute_brief_delta(brief, prev_snapshot)

        series_by_tf: dict[str, list[Candle]] = {self._timeframe.value: self._candles}
        for tf_meta in SUPPORTED_TIMEFRAMES:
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

        ordered_candles = sorted(self._candles, key=lambda c: c.open_time)
        spike_timestamps = {
            e.timestamp_ms for e in brief.desk2.events if e.volume_multiple >= Decimal("1.8")
        }
        candle_rows = [
            {
                "timestamp_ms": int(c.open_time.timestamp() * 1000),
                "open": float(c.open),
                "high": float(c.high),
                "low": float(c.low),
                "close": float(c.close),
                "volume": float(c.volume),
                "bullish": c.close >= c.open,
                "is_volume_spike": int(c.open_time.timestamp() * 1000) in spike_timestamps,
            }
            for c in ordered_candles
        ]
        sym_label = next(
            (s["label"] for s in SUPPORTED_SYMBOLS if s["value"] == self._symbol),
            self._symbol,
        )
        tf_label = next(
            (t["label"] for t in SUPPORTED_TIMEFRAMES if t["value"] == self._timeframe.value),
            self._timeframe.value,
        )
        instrument = get_instrument_spec(self._symbol)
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
                "is_delayed": th in {MarketTheater.US_EQUITY, MarketTheater.KR_EQUITY, MarketTheater.MACRO}
                and (
                    self._data_origin == "DELAYED"
                    or (self._candle_cache.get((ref_sym, Timeframe.DAY_1.value), (None, "SEED", ""))[1] == "DELAYED")
                ),
                **evaluate_market_session(cal, now_utc).as_dict(),
            }
            for th, cal, ref_sym in (
                (MarketTheater.CRYPTO, CalendarCode.CRYPTO_24_7, "BTCUSDT"),
                (MarketTheater.US_EQUITY, CalendarCode.US_EQUITY, "QQQ"),
                (MarketTheater.KR_EQUITY, CalendarCode.KR_EQUITY, "005930"),
                (MarketTheater.MACRO, CalendarCode.MACRO_DAILY, "US10Y"),
            )
        ]

        usdkrw_sorted = sorted(usdkrw_ref, key=lambda c: c.open_time)
        usdkrw_chg = Decimal("0")
        if len(usdkrw_sorted) >= 2 and usdkrw_sorted[-2].close > 0:
            usdkrw_chg = ((usdkrw_sorted[-1].close - usdkrw_sorted[-2].close) / usdkrw_sorted[-2].close) * Decimal("100")

        kr_sym = self._symbol if instrument.theater is MarketTheater.KR_EQUITY else "005930"
        kr_flow = self._kr_flow_by_symbol.get(kr_sym) or build_seed_kr_investor_flow(
            kr_sym, usdkrw_change_pct=usdkrw_chg, as_of_utc=now_utc
        )
        kr_supply = analyze_kr_supply_demand(kr_flow)

        idx_ref = _ref_series("069500" if instrument.theater is MarketTheater.KR_EQUITY else "QQQ", Timeframe.DAY_1)
        idx_sorted = sorted(idx_ref, key=lambda c: c.open_time)
        idx_ret = None
        if len(idx_sorted) >= 2 and idx_sorted[-2].close > 0:
            idx_ret = ((idx_sorted[-1].close - idx_sorted[-2].close) / idx_sorted[-2].close) * Decimal("100")

        cross_checks_7_12 = evaluate_cross_checks_7_to_12(
            desk1=brief.desk1,
            desk2=brief.desk2,
            intel_items=items,
            disclosures=self._disclosures,
            candles=ordered_candles,
            rate_dollar_headwind=cross_market.headwind.headwind_active,
            index_return_pct=idx_ret,
            kr_supply=kr_supply,
        )
        kr_preopen_brief = build_us_to_kr_preopen_brief(
            qqq_candles=qqq_ref,
            usdkrw_candles=usdkrw_ref,
            rate_dollar_headwind=cross_market.headwind.headwind_active,
            kr_supply=kr_supply,
            disclosures=self._disclosures,
            as_of_utc=now_utc,
        )
        periodic_rows = self._store.list_periodic_reports(limit=12)
        holdings_rows = self._store.list_holdings()
        holdings_alerts = evaluate_holdings_exposure(
            holdings_rows,
            brief=brief,
            disclosures=self._disclosures,
            cross_checks_7_12=cross_checks_7_12,
            rate_dollar_headwind=cross_market.headwind.headwind_active,
        )
        news_clusters = self._ai.cluster_news_for_ai(items)

        def _sym_quote(sym: str) -> dict[str, object]:
            spec = get_instrument_spec(sym)
            bars = _ref_series(sym, Timeframe.DAY_1)
            ordered = sorted(bars, key=lambda c: c.open_time)
            px = float(ordered[-1].close) if ordered else float(_SYMBOL_ANCHORS.get(sym, Decimal("0")))
            chg = 0.0
            if len(ordered) >= 2 and ordered[-2].close > 0:
                chg = float(round(((ordered[-1].close - ordered[-2].close) / ordered[-2].close) * Decimal("100"), 2))
            return {
                "symbol": sym,
                "label": spec.display_name_ko,
                "price": px,
                "currency": spec.currency.value,
                "change_pct": chg,
                "active": sym == self._symbol,
            }

        session_by_th = {str(ts["theater"]): ts for ts in theater_sessions}
        market_defs: tuple[tuple[str, str, str, tuple[str, ...], str], ...] = (
            (
                MarketTheater.KR_EQUITY.value,
                "한국 증시 (코스피)",
                "069500",
                ("069500", "005930", "000660"),
                f"{kr_supply.regime_label} · {kr_preopen_brief.headline}",
            ),
            (
                MarketTheater.US_EQUITY.value,
                "미국 증시",
                "SPY",
                ("SPY", "QQQ", "SOXX", "IBIT"),
                f"{cross_market.headwind.status_label} · {cross_market.coupling.regime_label}",
            ),
            (
                MarketTheater.CRYPTO.value,
                "코인 시장",
                "BTCUSDT",
                ("BTCUSDT", "ETHUSDT", "SOLUSDT"),
                f"{cross_market.kimchi_premium.status_label} · 24시간 실시간 감시",
            ),
            (
                MarketTheater.MACRO.value,
                "거시 · 환율",
                "USDKRW",
                ("USDKRW", "US10Y", "US2Y", "DXY", "VIX"),
                cross_market.headwind.summary_line,
            ),
        )
        market_overviews: list[dict[str, object]] = []
        for th_key, title, bench_sym, members, summary in market_defs:
            member_rows = [_sym_quote(m) for m in members]
            bench = next((r for r in member_rows if r["symbol"] == bench_sym), member_rows[0])
            chg_val = float(bench["change_pct"])
            sess_info = session_by_th.get(th_key, {})
            market_overviews.append(
                {
                    "theater": th_key,
                    "title": title,
                    "benchmark_symbol": bench_sym,
                    "benchmark_label": bench["label"],
                    "benchmark_price": bench["price"],
                    "benchmark_currency": bench["currency"],
                    "benchmark_change_pct": chg_val,
                    "tone": "bull" if chg_val >= 0.3 else ("bear" if chg_val <= -0.3 else "neutral"),
                    "session_label": str(sess_info.get("state_label", "")),
                    "is_trading_active": bool(sess_info.get("is_trading_active", False)),
                    "active": th_key == instrument.theater.value,
                    "summary_line": summary,
                    "symbols": member_rows,
                }
            )
        return {
            "live_trading_enabled": False,
            "simulation_only": True,
            "symbol": self._symbol,
            "symbol_label": sym_label,
            "supported_symbols": list(SUPPORTED_SYMBOLS),
            "timeframe": self._timeframe.value,
            "timeframe_label": tf_label,
            "supported_timeframes": list(SUPPORTED_TIMEFRAMES),
            "theater": instrument.theater.value,
            "theater_label": instrument.theater_label,
            "instrument": instrument.as_dict(),
            "session_status": session_snapshot.as_dict(),
            "theater_sessions": theater_sessions,
            "market_overviews": market_overviews,
            "is_delayed": self._data_origin == "DELAYED",
            "event_standby": event_standby.as_dict(as_of_utc=now_utc),
            "cross_market": cross_market.as_dict(),
            "disclosures": [d.as_dict() for d in self._disclosures],
            "kr_supply": kr_supply.as_dict(),
            "cross_checks_7_12": [c.as_dict() for c in cross_checks_7_12],
            "kr_preopen_brief": kr_preopen_brief.as_dict(),
            "periodic_reports": [r.as_dict() for r in periodic_rows],
            "missed_report_count": sum(1 for r in periodic_rows if r.is_missed_catchup),
            "holdings_exposure": [a.as_dict() for a in holdings_alerts],
            "last_war_game": self._last_war_game.as_dict() if self._last_war_game else None,
            "last_debate": self._last_debate.as_dict() if self._last_debate else None,
            "news_clusters": [c.as_dict() for c in news_clusters],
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
            "executive_memo": self._executive_memo,
            "qa_messages": self._store.list_qa(limit=30),
        }
