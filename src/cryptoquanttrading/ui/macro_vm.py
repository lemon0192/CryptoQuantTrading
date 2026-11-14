"""ViewModel orchestrating Macro Intelligence Cockpit, LLM providers, and Paper RiskGate (P10-2)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.ai.config_store import (
    LLMConfigStore,
    LLMProviderConfig,
    LLMProviderKind,
)
from cryptoquanttrading.adapters.ai.providers import JsonHttpTransport, MultiProviderMacroLLM
from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
from cryptoquanttrading.adapters.macro.feeds import (
    HttpTextGetter,
    MacroFeedCollector,
    MacroFeedSnapshot,
    default_seed_macro_items,
)
from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.macro import (
    MacroDirection,
    MacroDomain,
    MacroDomainWeights,
    MacroIntelItem,
    MacroVerdict,
    synthesize_macro_verdict,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import load_snapshot_candles
from cryptoquanttrading.ui.chart_viewport import ChartFrame, build_chart_frame
from cryptoquanttrading.ui.paper_vm import PaperRiskViewModel

_DEFAULT_TICKERS: dict[str, tuple[Decimal, str]] = {
    "BTCUSDT": (Decimal("91420.00"), "+1.82%"),
    "ETHUSDT": (Decimal("3185.00"), "+2.45%"),
    "SOLUSDT": (Decimal("214.60"), "+3.10%"),
}
logger = logging.getLogger(__name__)
_DATA_ORIGIN_LABELS: dict[str, str] = {
    "LIVE": "🟢 LIVE",
    "SNAPSHOT": "📦 SNAPSHOT",
    "DEMO": "⚠️ DEMO (가상)",
}


def _generate_seed_candles(symbol: str, timeframe: Timeframe, now: datetime) -> list[Candle]:
    """Build deterministic realistic placeholder OHLCV series when offline/no snapshot exists."""
    base_price, _ = _DEFAULT_TICKERS.get(symbol, (Decimal("100.00"), "+0.00%"))
    step = timeframe.duration
    tf_sec = int(step.total_seconds())
    aligned_end_ts = (int(now.astimezone(UTC).timestamp()) // tf_sec) * tf_sec
    aligned_end = datetime.fromtimestamp(aligned_end_ts, tz=UTC)
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol)
    deltas = (
        Decimal("-0.012"),
        Decimal("0.008"),
        Decimal("-0.004"),
        Decimal("0.011"),
        Decimal("0.009"),
        Decimal("-0.005"),
        Decimal("0.014"),
        Decimal("0.007"),
        Decimal("-0.006"),
        Decimal("-0.011"),
        Decimal("-0.008"),
        Decimal("0.010"),
        Decimal("0.009"),
        Decimal("0.007"),
        Decimal("-0.004"),
        Decimal("0.008"),
        Decimal("0.006"),
        Decimal("0.005"),
    )
    anchor_close = base_price * Decimal("0.97")
    start_open = aligned_end - step * len(deltas)
    candles: list[Candle] = []
    cur_open = anchor_close
    for idx, pct in enumerate(deltas):
        open_t = start_open + step * idx
        close_p = (cur_open * (Decimal("1") + pct)).quantize(Decimal("0.01"))
        hi_p = (max(cur_open, close_p) * Decimal("1.004")).quantize(Decimal("0.01"))
        lo_p = (min(cur_open, close_p) * Decimal("0.996")).quantize(Decimal("0.01"))
        vol = Decimal("145.5") + Decimal(idx * 9)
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
            )
        )
        cur_open = close_p
    return candles


def build_cockpit_chart_frame(candles: list[Candle]) -> ChartFrame:
    """Build GPU-ready ChartFrame from Cockpit candles using shared viewport builder."""
    return build_chart_frame(candles, max_bars=120, _skip_summary_metrics=True)


@dataclass(frozen=True, slots=True)
class CockpitWalletState:
    """Tracked virtual simulation balance synchronized with RiskGate."""

    equity_usd: Decimal = Decimal("10000.00")
    current_weight_pct: int = 0
    last_bar_change_pct: Decimal = Decimal("0.00")

    def as_dict(self) -> dict[str, object]:
        return {
            "equity_usd": f"${self.equity_usd:,.2f}",
            "equity_raw": float(self.equity_usd),
            "current_weight_pct": self.current_weight_pct,
            "last_bar_change_pct": f"{self.last_bar_change_pct:+.2f}%",
        }


class MacroCockpitViewModel:
    """Stateful ViewModel powering the unified Macro Cockpit & AI Copilot."""

    def __init__(
        self,
        data_dir: Path,
        paper_vm: PaperRiskViewModel,
        *,
        http_get: HttpTextGetter | None = None,
        llm_transport: JsonHttpTransport | None = None,
        candle_fetcher: Callable[[Market, Timeframe, datetime, datetime], list[Candle]] | None = None,
        allow_demo_data: bool = False,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._paper_vm = paper_vm
        self._allow_demo_data = bool(allow_demo_data)
        self._data_origin = "DEMO"
        self._data_load_error = ""
        self._llm_store = LLMConfigStore(self._data_dir)
        self._llm_config: LLMProviderConfig = self._llm_store.load_or_default()
        self._llm_transport = llm_transport
        self._collector = MacroFeedCollector(http_get=http_get)
        self._candle_fetcher = candle_fetcher

        self._symbol = "BTCUSDT"
        self._timeframe = Timeframe.HOUR_1
        self._anchor_weights = MacroDomainWeights()
        self._weights = self._anchor_weights
        self._auto_weight_mode = False
        self._weight_reason = ""
        self._items: list[MacroIntelItem] = default_seed_macro_items()
        self._liquidity_headline = "+3.4% YoY (샘플)"
        self._diplomacy_headline = "외교·지정학 1건 경계"
        self._news_headline = "ETF 순유입 흐름 지속"
        self._feed_warnings: list[str] = []
        self._ai_status_note: str | None = None

        self._candles: list[Candle] = self._load_or_seed_candles(self._symbol, self._timeframe)
        self._chart_frame: ChartFrame = build_cockpit_chart_frame(self._candles)
        self._verdict: MacroVerdict = synthesize_macro_verdict(
            self._items,
            self._weights,
            symbol=self._symbol,
            timeframe=self._timeframe.value,
            market_trend_score=self._compute_trend_score(),
            model_label=f"{self._llm_config.provider.value}:{self._llm_config.model_name}",
        )
        self._wallet = CockpitWalletState()
        self._copilot_messages: list[dict[str, str]] = [
            {
                "role": "ai",
                "text": (
                    f"{self._symbol} 초기 상황실 준비 완료. {self._verdict.narrative} "
                    "첩보나 질문을 입력하시면 실시간으로 맥락을 재해석합니다."
                ),
            }
        ]
        self._audit_logs: list[dict[str, str]] = [
            {
                "status": "정상",
                "time": "시작",
                "detail": "초기 모의 계좌 준비 완료 (현금 100% · RiskGate 정상)",
            }
        ]

    def _compute_trend_score(self) -> Decimal:
        if len(self._candles) < 2:
            return Decimal("0.20")
        first = self._candles[0].close
        last = self._candles[-1].close
        if first <= Decimal("0"):
            return Decimal("0")
        pct = (last - first) / first
        return max(Decimal("-1"), min(Decimal("1"), (pct * Decimal("10")).quantize(Decimal("0.01"))))

    def _load_or_seed_candles(self, symbol: str, timeframe: Timeframe) -> list[Candle]:
        """Try loading latest matching local snapshot candles; else explicit DEMO seed."""
        self._data_load_error = ""
        try:
            catalog = SQLiteCatalog(self._data_dir)
            if catalog.db_path.exists():
                for snap in catalog.list_snapshots():
                    if (
                        str(snap.get("symbol", "")).upper() == symbol
                        and str(snap.get("timeframe", "")) == timeframe.value
                    ):
                        _, candles, _ = load_snapshot_candles(catalog, str(snap["id"]))
                        if candles:
                            self._data_origin = "SNAPSHOT"
                            return list(candles[-120:])
        except Exception as exc:
            logger.warning(
                "Macro cockpit snapshot load failed for %s (%s): %s",
                symbol,
                timeframe.value,
                exc,
                exc_info=True,
            )
            self._data_load_error = (
                f"로컬 스냅샷 로드 실패 ({type(exc).__name__}: {exc}) — DEMO(가상) 시세 표시 중"
            )
        self._data_origin = "DEMO"
        return _generate_seed_candles(symbol, timeframe, datetime.now(tz=UTC))

    # ---- Getters ----
    @property
    def symbol(self) -> str:
        return self._symbol

    @property
    def timeframe(self) -> Timeframe:
        return self._timeframe

    @property
    def weights(self) -> MacroDomainWeights:
        return self._weights

    @property
    def verdict(self) -> MacroVerdict:
        return self._verdict

    @property
    def chart_frame(self) -> ChartFrame:
        return self._chart_frame

    @property
    def items(self) -> list[MacroIntelItem]:
        return list(self._items)

    @property
    def llm_config(self) -> LLMProviderConfig:
        return self._llm_config

    def summary_payload(self) -> dict[str, object]:
        latest = self._candles[-1]
        first = self._candles[0]
        chg_pct = (
            ((latest.close - first.close) / first.close * Decimal("100"))
            if first.close > Decimal("0")
            else Decimal("0")
        )
        return {
            "symbol": self._symbol,
            "timeframe": self._timeframe.value,
            "latest_price": f"${latest.close:,.2f}",
            "price_change_pct": f"{chg_pct:+.2f}%",
            "price_positive": chg_pct >= Decimal("0"),
            "data_origin": self._data_origin,
            "data_origin_label": _DATA_ORIGIN_LABELS.get(self._data_origin, self._data_origin),
            "is_demo_data": self._data_origin == "DEMO",
            "data_load_error": self._data_load_error,
            "liquidity_headline": self._liquidity_headline,
            "diplomacy_headline": self._diplomacy_headline,
            "news_headline": self._news_headline,
            "ai_status_note": self._ai_status_note or "",
            "warnings": list(self._feed_warnings),
            "verdict": self._verdict.as_dict(),
            "weights": self._weights.as_dict(),
            "auto_weight_mode": self._auto_weight_mode,
            "weight_reason": self._weight_reason,
            "wallet": self._wallet.as_dict(),
            "emergency_stop_active": self._paper_vm.risk_gate.is_emergency_stop_active,
            "llm": self._llm_config.masked_summary(),
        }

    def feed_rows(self, domain_filter: str = "all") -> list[dict[str, object]]:
        filt = domain_filter.strip().lower()
        rows: list[dict[str, object]] = []
        for item in self._items:
            if filt == "rumor" and not item.is_rumor:
                continue
            if filt in {"liquidity", "diplomacy", "news"} and item.domain.value != filt:
                continue
            rows.append(item.as_dict())
        return rows

    def copilot_history(self) -> list[dict[str, str]]:
        return list(self._copilot_messages)

    def audit_rows(self) -> list[dict[str, str]]:
        return list(self._audit_logs)

    # ---- Mutations ----
    def set_global_context(self, symbol: str, timeframe_text: str) -> None:
        clean_sym = symbol.strip().upper() or "BTCUSDT"
        tf = Timeframe(timeframe_text.strip().lower() or "1h")
        self._symbol = clean_sym
        self._timeframe = tf
        self._candles = self._load_or_seed_candles(clean_sym, tf)
        self._chart_frame = build_cockpit_chart_frame(self._candles)
        self.recompute_verdict(use_llm=False)

    def fetch_live_candles(self, *, days: int = 7) -> int:
        """Fetch latest read-only spot candles from Bybit for active global symbol/timeframe."""
        tf_sec = int(self._timeframe.duration.total_seconds())
        end_ts = (int(datetime.now(tz=UTC).timestamp()) // tf_sec) * tf_sec
        end_dt = datetime.fromtimestamp(end_ts, tz=UTC)
        start_dt = end_dt - timedelta(days=max(1, min(90, days)))
        market = Market(Exchange.BYBIT, MarketKind.SPOT, self._symbol)
        if self._candle_fetcher is not None:
            candles = self._candle_fetcher(market, self._timeframe, start_dt, end_dt)
        else:
            source = BybitKlineSource()
            candles = list(source.fetch_candles(market, self._timeframe, start_dt, end_dt))
        if not candles:
            raise DataSourceError(f"Bybit에서 {self._symbol} 캔들을 가져오지 못했습니다")
        self._data_origin = "LIVE"
        self._data_load_error = ""
        self._ai_status_note = None
        self._candles = list(candles[-120:])
        self._chart_frame = build_cockpit_chart_frame(self._candles)
        self.recompute_verdict(use_llm=False)
        return len(self._candles)

    def macro_pins(self) -> list[dict[str, object]]:
        """Project macro/rumor items onto visible candle positions for chart pin overlay."""
        total = max(1, len(self._candles))
        pins: list[dict[str, object]] = []
        for idx, item in enumerate(self._items[:6]):
            bar_idx = item.bar_offset if item.bar_offset is not None else max(0, total - 2 - idx * 2)
            clamped = max(0, min(total - 1, bar_idx))
            ratio = (clamped + 0.5) / total
            icon = "🕵️" if item.is_rumor else ("💧" if item.domain is MacroDomain.LIQUIDITY else "📰")
            pins.append(
                {
                    "intel_id": item.intel_id,
                    "x_ratio": ratio,
                    "icon": icon,
                    "is_rumor": item.is_rumor,
                    "summary": item.summary,
                    "source_name": item.source_name,
                }
            )
        return pins

    def set_weights(self, liquidity: int, diplomacy: int, news: int, market: int) -> MacroVerdict:
        updated = MacroDomainWeights(
            liquidity=int(liquidity),
            diplomacy=int(diplomacy),
            news=int(news),
            market=int(market),
        )
        self._anchor_weights = updated
        self._weights = updated
        self._auto_weight_mode = False
        self._weight_reason = ""
        return self.recompute_verdict(use_llm=False)

    def set_auto_weight_mode(self, enabled: bool) -> MacroVerdict:
        self._auto_weight_mode = bool(enabled)
        if not self._auto_weight_mode:
            self._weights = self._anchor_weights
            self._weight_reason = ""
            return self.recompute_verdict(use_llm=False)
        return self.recompute_verdict(use_llm=True)

    def collect_macro_feeds(self) -> MacroFeedSnapshot:
        snap = self._collector.collect_all()
        user_items = [it for it in self._items if it.intel_id.startswith("user-")]
        merged = [*user_items, *snap.items]
        self._items = merged[:30]
        self._liquidity_headline = snap.liquidity_headline
        self._diplomacy_headline = snap.diplomacy_headline
        self._news_headline = snap.news_headline
        self._feed_warnings = list(snap.warnings)
        self.recompute_verdict(use_llm=True)
        return snap

    def add_user_intel(
        self,
        *,
        summary: str,
        domain_text: str,
        is_rumor: bool,
        direction_text: str,
        source_name: str = "",
    ) -> MacroIntelItem:
        clean_summary = summary.strip()
        if not clean_summary:
            raise ValidationError("첩보 또는 뉴스 내용을 입력해 주세요")
        domain = MacroDomain(domain_text.strip().lower())
        direction = MacroDirection(direction_text.strip().lower())
        impact = (
            Decimal("0.65")
            if direction is MacroDirection.BULLISH
            else (Decimal("-0.70") if direction is MacroDirection.BEARISH else Decimal("-0.10"))
        )
        now = datetime.now(tz=UTC)
        item = MacroIntelItem(
            intel_id=f"user-{int(now.timestamp() * 1000)}",
            domain=domain,
            category=(
                LedgerClaimCategory.UNCONFIRMED_RUMOR
                if is_rumor
                else LedgerClaimCategory.VERIFIED_FACT
            ),
            direction=direction,
            impact_score=impact,
            source_name=source_name.strip() or ("사용자 첩보 메모" if is_rumor else "사용자 확인 팩트"),
            summary=clean_summary,
            published_at=now,
            bar_offset=max(0, len(self._candles) - 2),
        )
        self._items.insert(0, item)
        self.recompute_verdict(use_llm=True)
        return item

    def recompute_verdict(self, *, use_llm: bool = True) -> MacroVerdict:
        llm = MultiProviderMacroLLM(self._llm_config, transport=self._llm_transport)
        trend = self._compute_trend_score()
        if use_llm and self._data_origin == "DEMO" and not self._allow_demo_data:
            if self._auto_weight_mode:
                from cryptoquanttrading.core.research.macro import suggest_dynamic_regime_weights

                self._weights, self._weight_reason = suggest_dynamic_regime_weights(
                    self._items, self._anchor_weights
                )
            self._verdict = synthesize_macro_verdict(
                self._items,
                self._weights,
                symbol=self._symbol,
                timeframe=self._timeframe.value,
                market_trend_score=trend,
                model_label=f"{self._llm_config.provider.value}:{self._llm_config.model_name}",
            )
            self._ai_status_note = (
                "DEMO(가상) 시세 상태 — Bybit 시세 동기화 또는 스냅샷 로드 후 원격 AI 분석을 호출합니다 (로컬 가중치 미리보기)"
            )
            return self._verdict
        if use_llm:
            verdict, note, eff_weights, weight_reason = llm.synthesize_with_mode(
                self._items,
                self._anchor_weights if self._auto_weight_mode else self._weights,
                auto_weight_mode=self._auto_weight_mode,
                symbol=self._symbol,
                timeframe=self._timeframe.value,
                market_trend_score=trend,
            )
            self._weights = eff_weights
            self._weight_reason = weight_reason
            self._verdict = verdict
            self._ai_status_note = note
        else:
            if self._auto_weight_mode:
                from cryptoquanttrading.core.research.macro import suggest_dynamic_regime_weights

                self._weights, self._weight_reason = suggest_dynamic_regime_weights(
                    self._items, self._anchor_weights
                )
            self._verdict = synthesize_macro_verdict(
                self._items,
                self._weights,
                symbol=self._symbol,
                timeframe=self._timeframe.value,
                market_trend_score=trend,
                model_label=f"{self._llm_config.provider.value}:{self._llm_config.model_name}",
            )
        return self._verdict

    def configure_llm(
        self,
        *,
        provider_text: str,
        model_name: str,
        endpoint_url: str,
        llm_secret: str,
    ) -> dict[str, object]:
        provider = LLMProviderKind(provider_text.strip().lower())
        existing_secret = self._llm_config.llm_secret
        next_secret = llm_secret.strip() if llm_secret.strip() else existing_secret
        cfg = LLMProviderConfig(
            provider=provider,
            model_name=model_name,
            endpoint_url=endpoint_url,
            llm_secret=next_secret,
        )
        self._llm_store.save(cfg)
        self._llm_config = cfg
        self.recompute_verdict(use_llm=True)
        return cfg.masked_summary()

    def ask_copilot(self, question: str) -> str:
        clean_q = question.strip()
        if not clean_q:
            raise ValidationError("질문 내용을 입력해 주세요")
        self._copilot_messages.append({"role": "user", "text": clean_q})
        llm = MultiProviderMacroLLM(self._llm_config, transport=self._llm_transport)
        answer, new_weights = llm.answer_copilot(
            clean_q,
            verdict=self._verdict,
            items=self._items,
            weights=self._weights,
        )
        if new_weights is not None:
            self._anchor_weights = new_weights
            self._weights = new_weights
            self.recompute_verdict(use_llm=False)
        self._copilot_messages.append({"role": "ai", "text": answer})
        return answer

    def apply_recommended_weight(self, *, allow_demo_data: bool = False) -> CockpitWalletState:
        now_label = datetime.now(tz=UTC).strftime("%H:%M:%S")
        if self._data_origin == "DEMO" and not (allow_demo_data or self._allow_demo_data):
            self._audit_logs.insert(
                0,
                {
                    "status": "차단됨",
                    "time": now_label,
                    "detail": (
                        "DEMO(가상) 시세 상태에서는 비중 반영이 차단됩니다 — "
                        "Bybit 시세 동기화 또는 로컬 스냅샷을 먼저 불러오세요."
                    ),
                },
            )
            return self._wallet
        if self._paper_vm.risk_gate.is_emergency_stop_active:
            self._audit_logs.insert(
                0,
                {
                    "status": "차단됨",
                    "time": now_label,
                    "detail": "비상 정지 활성 상태 — RiskGate가 모든 신규 비중 조정을 차단했습니다.",
                },
            )
            return self._wallet

        max_allowed = int(self._paper_vm.risk_gate.policy.max_position_weight * Decimal("100"))
        target = min(self._verdict.target_weight_pct, max_allowed)
        self._wallet = CockpitWalletState(
            equity_usd=self._wallet.equity_usd,
            current_weight_pct=target,
            last_bar_change_pct=self._wallet.last_bar_change_pct,
        )
        self._audit_logs.insert(
            0,
            {
                "status": "승인됨",
                "time": now_label,
                "detail": (
                    f"{self._symbol} AI 권고 비중 {target}% 모의 반영 "
                    f"(RiskGate 한도 {max_allowed}% 내 통과)"
                ),
            },
        )
        return self._wallet

    def step_simulated_bar(self, *, return_pct: Decimal | None = None) -> CockpitWalletState:
        """Advance simulation by 1 bar and apply realistic P&L to current allocation."""
        step_pct = return_pct if return_pct is not None else Decimal("0.65")
        exposure = Decimal(self._wallet.current_weight_pct) / Decimal("100")
        pnl_factor = Decimal("1") + (exposure * step_pct / Decimal("100"))
        next_eq = (self._wallet.equity_usd * pnl_factor).quantize(Decimal("0.01"))
        self._wallet = CockpitWalletState(
            equity_usd=next_eq,
            current_weight_pct=self._wallet.current_weight_pct,
            last_bar_change_pct=step_pct,
        )
        now_label = datetime.now(tz=UTC).strftime("%H:%M:%S")
        self._audit_logs.insert(
            0,
            {
                "status": "시세 진행",
                "time": now_label,
                "detail": f"{self._symbol} 1봉 진행 ({step_pct:+.2f}%) · 모의 자산 ${next_eq:,.2f}",
            },
        )
        return self._wallet
