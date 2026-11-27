"""ViewModel orchestrating the 6-Desk White House Situation Room & VIP Briefings."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.adapters.exchanges.public_klines import fetch_public_spot_candles
from cryptoquanttrading.adapters.macro.feeds import HttpTextGetter, MacroFeedCollector
from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.macro import MacroDirection, MacroDomain, MacroIntelItem
from cryptoquanttrading.core.research.situation_room import (
    BriefingWeights,
    ImpactDirection,
    IntelDomain,
    IntelType,
    PresidentDailyBrief,
    SituationIntelItem,
    TrustTier,
    compile_president_daily_brief,
    decode_intel_heuristically,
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
}

_ORIGIN_LABELS: dict[str, str] = {
    "LIVE": "실시간 공개 거래소 시세",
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
        self._candle_cache: dict[tuple[str, str], tuple[list[Candle], str]] = {}

        self._candles, self._data_origin = self._resolve_candles(
            self._symbol, self._timeframe, try_live=self._allow_live_market
        )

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
    ) -> tuple[list[Candle], str]:
        cache_key = (symbol, timeframe.value)
        if not try_live and cache_key in self._candle_cache:
            return self._candle_cache[cache_key]

        if self._candle_fetcher is not None:
            try:
                fetched = self._candle_fetcher(symbol, timeframe)
                if fetched:
                    self._candle_cache[cache_key] = (fetched, "LIVE")
                    return fetched, "LIVE"
            except Exception:
                pass
        elif try_live:
            try:
                live = fetch_public_spot_candles(symbol, timeframe, bars=96, timeout=3.5)
                if len(live) >= 15:
                    self._candle_cache[cache_key] = (live, "LIVE")
                    return live, "LIVE"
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
                            self._candle_cache[cache_key] = (loaded[-96:], "SNAPSHOT")
                            return loaded[-96:], "SNAPSHOT"
        except Exception:
            pass

        seeded = build_fallback_situation_candles(symbol, timeframe)
        self._candle_cache[cache_key] = (seeded, "SEED")
        return seeded, "SEED"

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
        self._candles, self._data_origin = self._resolve_candles(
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

    def refresh_all(self) -> dict[str, object]:
        """Fetch latest live public candles + Federal Reserve/global RSS/FRED feeds & re-compile PDB."""
        warnings: list[str] = []
        try:
            if self._candle_fetcher is not None:
                live_candles = self._candle_fetcher(self._symbol, self._timeframe)
            else:
                live_candles = fetch_public_spot_candles(
                    self._symbol, self._timeframe, bars=96, timeout=5.0
                )
            if len(live_candles) >= 10:
                self._candles = live_candles
                self._data_origin = "LIVE"
                self._candle_cache[(self._symbol, self._timeframe.value)] = (live_candles, "LIVE")
        except Exception:
            warnings.append("실시간 시세 연결이 지연되어 직전 정상 기준 시세를 유지했어요.")

        try:
            snap = self._collector.collect_all()
            converted = [
                _convert_macro_feed_item(it)
                for it in snap.items
                if not it.source_name.startswith("샘플")
            ]
            if converted:
                self._store.upsert_many_intel(converted)
            if snap.warnings and not converted:
                warnings.append("일부 해외 정책·뉴스 피드 응답이 지연되어 저장된 첩보망을 유지했어요.")
        except Exception:
            warnings.append("해외 뉴스 피드 연결이 지연되어 저장된 보고 항목으로 정제했어요.")

        now_label = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M UTC")
        self._last_refreshed_at = now_label
        self._feed_warnings = warnings
        self._store.touch_refreshed_at(now_label)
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

        items = self._store.list_intel()
        brief = compile_president_daily_brief(
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            candles=self._candles,
            items=items,
            weights=self._weights,
        )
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
        )
        memo, _mode = self._ai.generate_executive_memo(brief=brief, items=items)
        self._executive_memo = memo
        self._store.save_executive_memo(memo)
        return self.payload()

    def current_brief(self) -> tuple[PresidentDailyBrief, list[SituationIntelItem]]:
        items = self._store.list_intel()
        brief = compile_president_daily_brief(
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            candles=self._candles,
            items=items,
            weights=self._weights,
        )
        return brief, items

    def payload(self) -> dict[str, object]:
        brief, items = self.current_brief()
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
        return {
            "live_trading_enabled": False,
            "simulation_only": True,
            "symbol": self._symbol,
            "symbol_label": sym_label,
            "supported_symbols": list(SUPPORTED_SYMBOLS),
            "timeframe": self._timeframe.value,
            "timeframe_label": tf_label,
            "supported_timeframes": list(SUPPORTED_TIMEFRAMES),
            "data_origin": self._data_origin,
            "data_origin_label": _ORIGIN_LABELS.get(self._data_origin, self._data_origin),
            "last_refreshed_at": self._last_refreshed_at,
            "ai_enabled": self._ai.is_configured,
            "feed_warnings": list(self._feed_warnings),
            "brief": brief.as_dict(items),
            "chart_series": {
                "candles": candle_rows,
            },
            "executive_memo": self._executive_memo,
            "qa_messages": self._store.list_qa(limit=30),
        }
