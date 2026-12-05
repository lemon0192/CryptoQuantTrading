"""Application services for standalone exercises, holdings, and explicit AI requests."""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Lock
from uuid import uuid4

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.adapters.exchanges.public_klines import (
    fetch_public_spot_candles_with_status,
)
from cryptoquanttrading.adapters.us_macro_sources import fetch_equity_session_bars
from cryptoquanttrading.core.markets.report_schedule import REPORT_HISTORY, recent_session_closes
from cryptoquanttrading.core.research.market_exercises import PRESETS, exposure_note, rule_debate
from cryptoquanttrading.domain.instruments import AssetClass, MarketTheater, get_instrument_spec
from cryptoquanttrading.domain.models import Timeframe
from cryptoquanttrading.errors import DataSourceError, ValidationError
from cryptoquanttrading.storage.phase16_store import Phase16Store
from cryptoquanttrading.ui.scheduled_reports import ScheduledReports, public_report_news
from cryptoquanttrading.ui.situation_vm import SUPPORTED_SYMBOLS

_HOLDING_SPECS = {str(row["value"]): get_instrument_spec(str(row["value"])) for row in SUPPORTED_SYMBOLS
                  if row["asset_class"] in {AssetClass.CRYPTO.value, AssetClass.EQUITY.value, AssetClass.ETF.value}}
_REPORT_BENCHMARKS = {MarketTheater.KR_EQUITY: "KOSPI", MarketTheater.US_EQUITY: "SPX", MarketTheater.CRYPTO: "BTCUSDT"}


def _holding_quote(symbol: str, now: datetime) -> dict | None:
    inst = _HOLDING_SPECS[symbol]
    if inst.theater is MarketTheater.CRYPTO:
        bars, venue, received = fetch_public_spot_candles_with_status(symbol, Timeframe.HOUR_1, bars=10, timeout=3.5)
        safe = [b for b in bars if b.market.symbol == symbol and b.known_at <= now]
        if not safe:
            return None
        best = max(safe, key=lambda b: b.open_time)
        return {"price": str(best.close), "observed_at": best.close_time.isoformat(), "received_at": received.isoformat(),
                "source": {"bybit": "Bybit", "binance": "Binance"}.get(venue, "공개 거래소")}
    close, _ = recent_session_closes(inst.calendar_code, now)
    bars = fetch_equity_session_bars(symbol, close.date(), close.date())
    best = next((b for b in bars if b.market.symbol == symbol and b.open_time.date() == close.date()
                 and (b.known_at <= b.close_time or b.known_at <= now)), None)
    return {"price": str(best.close), "observed_at": close.isoformat(), "received_at": datetime.now(UTC).isoformat(),
            "source": "Yahoo Finance · 지연 종가"} if best else None


class Phase16:
    def __init__(self, store: Phase16Store, ai: SituationGatewayAI, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
                 quote: Callable[[str, datetime], dict | None] = _holding_quote, collect_news: bool = False) -> None:
        self.store, self.ai, self.clock = store, ai, clock
        self.reports = ScheduledReports(store, clock=clock, news=public_report_news() if collect_news else None)
        self._quote, self._request_lock, self._price_lock = quote, Lock(), Lock()

    def exercises(self) -> dict:
        return {"presets": [{"id": key, "title": p.title} for key, p in PRESETS.items()], "items": self.store.exercises()}

    def save_exercise(self, result: dict) -> dict:
        payload = {**result, "id": uuid4().hex}
        self.store.save_exercise(payload)
        return {**payload, "debate": None}

    def debate(self, exercise_id: str) -> dict:
        with self._request_lock:
            rows = self.store.exercises(exercise_id=exercise_id)
            if not rows:
                raise ValidationError("저장된 시장 가정 실험을 선택해 주세요.")
            exercise = rows[0]
            if exercise["debate"] and exercise["debate"]["mode"] == "baze_ai":
                return exercise
            facts = {key: exercise[key] for key in ("title", "symbol", "status", "channel", "watch", "reversal",
                                                    "baseline", "hypothesis", "market_note")}
            notes, mode = self.ai.optional_analysis(
                instruction="강세 참모(bull)와 레드팀(red)이 1라운드에 각 근거를 내고 2라운드에 상대 근거에 반박해요. "
                            "verdict는 비서실장의 결론과 판단을 다시 볼 조건이에요. 레드팀은 부정적 근거와 자료의 한계를 짚어요.",
                facts=facts, fallback=rule_debate(exercise),
            )
            debate = {**notes, "mode": mode, "created_at": self.clock().isoformat()}
            self.store.save_debate(exercise_id, debate)
            return {**exercise, "debate": debate}

    def report_analysis(self, slot: str) -> dict:
        with self._request_lock:
            report = self.store.report(slot)
            if (not report or report["status"] == "unavailable"
                    or datetime.fromisoformat(report["scheduled_at"]) < self.clock() - REPORT_HISTORY):
                raise ValidationError("마감 자료가 있는 보고를 골라 주세요.")
            cached = self.store.report_analysis(slot)
            if cached and cached["mode"] == "baze_ai":
                return cached
            observations = list(report["observations"])
            movements = [f"{row['symbol']} {row['change_pct']:+g}%" for row in observations if row["change_pct"] is not None]
            fallback = {
                "summary": ("비교 가능한 마감 등락: " + ", ".join(movements) + ".") if movements else "확정 마감은 있지만 비교할 직전 자료는 없어요.",
                "watch": "다음 마감에서도 방향이 이어지는지 보고, 자료가 없는 항목은 판단에 넣지 마세요.",
            }
            notes, mode = self.ai.optional_analysis(
                instruction="summary에는 관측의 공통점 또는 차이, watch에는 다음에 확인할 조건을 담으세요. "
                            "알림을 보냈거나 놓쳤다고 말하지 마세요. 이 보고에는 알림 기능이 없어요.",
                facts={**{key: report[key] for key in ("label", "scheduled_at", "created_at", "missed", "observations")},
                       "headlines": report.get("headlines", [])}, fallback=fallback,
            )
            out = {**notes, "mode": mode}
            self.store.save_report_analysis(slot, report["created_at"], out)
            return out

    def holdings(self) -> dict:
        now = self.clock().astimezone(UTC)
        latest = self.store.exercises(limit=1)
        selected = latest[0] if latest else None
        reference = self.store.reports_since(now - REPORT_HISTORY)
        rows, totals = [], {}
        for symbol, quantity, quote in self.store.positions():
            inst = _HOLDING_SPECS[symbol]
            currency = inst.currency.value
            status, value = "missing", None
            if quote:
                observed = datetime.fromisoformat(quote["observed_at"])
                if inst.theater is MarketTheater.CRYPTO:
                    last = now - timedelta(hours=2)
                else:
                    last, _ = recent_session_closes(inst.calendar_code, now)
                if last <= observed <= now:
                    status = "delayed"
                    value = Decimal(quantity) * Decimal(quote["price"])
                    totals[currency] = totals.get(currency, Decimal(0)) + value
                else:
                    status = "old"
            benchmark = _REPORT_BENCHMARKS[inst.theater]
            context = next(({
                "label": report["label"], "scheduled_at": report["scheduled_at"], "symbol": item["symbol"], "change_pct": item["change_pct"],
            } for report in reference for item in report["observations"] if item["symbol"] == benchmark and item["change_pct"] is not None), None)
            rows.append({"symbol": symbol, "label": inst.display_name_ko, "currency": currency, "quantity": quantity,
                         "quote": quote, "status": status, "value": float(value) if value is not None else None,
                         "context": context, "effect": exposure_note(selected["preset"], inst.theater) if selected else None})
        return {"items": rows, "totals": [{"currency": k, "value": float(v)} for k, v in sorted(totals.items())],
                "options": [{"symbol": key, "label": val.display_name_ko} for key, val in _HOLDING_SPECS.items()],
                "latest_exercise": selected["title"] if selected else None}

    def set_holding(self, symbol: str, quantity: str) -> dict:
        if symbol not in _HOLDING_SPECS:
            raise ValidationError("보유할 수 있는 관제 종목을 골라 주세요.")
        if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", quantity) or Decimal(quantity) <= 0:
            raise ValidationError("수량은 0보다 크게, 소수점은 최대 8자리까지 입력해 주세요.")
        self.store.set_position(symbol, format(Decimal(quantity).normalize(), "f"))
        return self.holdings()

    def remove_holding(self, symbol: str) -> dict:
        if symbol not in _HOLDING_SPECS:
            raise ValidationError("보유 종목 목록에서 종목을 골라 주세요.")
        self.store.remove_position(symbol)
        return self.holdings()

    def refresh_holdings(self) -> dict:
        with self._price_lock:
            now = self.clock().astimezone(UTC)
            positions = self.store.positions()

            def load(symbol: str) -> dict | None:
                try:
                    return self._quote(symbol, now)
                except (DataSourceError, OSError):
                    return None

            missing: list[str] = []
            with ThreadPoolExecutor(max_workers=4) as executor:
                futures = {symbol: executor.submit(load, symbol) for symbol, _, _ in positions}
                for symbol, fut in futures.items():
                    item = fut.result()
                    if item:
                        self.store.save_price(symbol, item)
                    else:
                        missing.append(symbol)
            return {**self.holdings(), "refresh_failed": missing}
