"""Read-only diagnostics for the situation room's known upstreams."""

from __future__ import annotations

import json
import os
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit

from cryptoquanttrading.adapters.exchanges.bybit import _BYBIT_URL
from cryptoquanttrading.adapters.exchanges.public_klines import _BINANCE_VISION_URL
from cryptoquanttrading.adapters.macro.feeds import _DEFAULT_RSS_SOURCES
from cryptoquanttrading.adapters.market_quotes import KisReadOnlyQuoteSource
from cryptoquanttrading.adapters.us_macro_sources import (
    ECOS_URL,
    FRED_URL,
    STOOQ_URL,
    UPBIT_URL,
    YAHOO_CHART_URL,
    ecos_usdkrw_url,
    parse_fred_csv,
    parse_stooq_daily_csv,
    parse_yahoo_chart_json,
)


@dataclass(frozen=True)
class Source:
    name: str
    group: str
    role: str
    module: str
    target: str
    probe: str
    credential: str = ""


_GLOBAL = "adapters/us_macro_sources.py"
_FEEDS = "adapters/macro/feeds.py"
_RSS_IDS = ("fed", "bbc", "coindesk")
SOURCES = {
    "bybit": Source("Bybit", "market", "코인 현물 봉 기본 조회", "adapters/exchanges/bybit.py", _BYBIT_URL, f"{_BYBIT_URL}?category=spot&symbol=BTCUSDT&interval=60&limit=2"),
    "binance": Source("Binance Vision", "market", "Bybit 실패 시 코인 현물 봉 예비 조회", "adapters/exchanges/public_klines.py", _BINANCE_VISION_URL, f"{_BINANCE_VISION_URL}?symbol=BTCUSDT&interval=1h&limit=2"),
    "upbit": Source("Upbit", "market", "김치 프리미엄 비교용 BTC/KRW 가격", _GLOBAL, f"{UPBIT_URL}?markets=KRW-BTC", f"{UPBIT_URL}?markets=KRW-BTC"),
    "stooq": Source("Stooq", "market", "미국 ETF 지연 일봉 기본 조회", _GLOBAL, STOOQ_URL, f"{STOOQ_URL}?s=qqq.us&i=d"),
    "yahoo": Source("Yahoo Finance", "market", "한국 주식·한미 주요 지수 일간 시세 및 미국 ETF 예비 조회", _GLOBAL, f"{YAHOO_CHART_URL}/{{symbol}}", f"{YAHOO_CHART_URL}/QQQ?range=1mo&interval=1d"),
    "kis": Source("한국투자증권", "market", "한국 주식·지수 장중 현재가 조회(읽기 전용)", "adapters/market_quotes.py", "https://openapi.koreainvestment.com:9443/uapi/domestic-stock/v1/quotations/inquire-price", "", "KIS_APP_KEY / KIS_APP_SECRET"),
    "fred": Source("FRED", "intel", "금리·달러·변동성·환율과 통화량·역레포 지표", f"{_GLOBAL} · {_FEEDS}", FRED_URL, f"{FRED_URL}?id=DGS10"),
    "ecos": Source("한국은행 ECOS", "intel", "원/달러 환율 우선 조회 · 미설정 또는 실패 시 FRED", _GLOBAL, f"{ECOS_URL}/{{키 비공개}}/…", "", "ECOS_API_KEY"),
    **{
        sid: Source(name, "intel", "공개 뉴스·정책 피드 수집", _FEEDS, target, target)
        for sid, (name, target, _, _) in zip(_RSS_IDS, _DEFAULT_RSS_SOURCES, strict=True)
    },
    "baze": Source("BAZE AI", "ai", "첩보 해독·상황 분석·참모 문답 · 외부 AI를 못 쓰면 내장 규칙", "adapters/ai/situation_ai.py", "BAZE_API_BASE + /chat/completions", "", "BAZE_API_KEY"),
}


def _baze_base() -> str:
    base = os.getenv("BAZE_API_BASE", "").strip().rstrip("/")
    try:
        uri = urlsplit(base)
        if uri.scheme not in {"http", "https"} or not uri.hostname or uri.username or uri.password or uri.query or uri.fragment:
            return ""
        if uri.port is not None and not 0 < uri.port < 65536:
            return ""
    except ValueError:
        return ""
    return base


def _display_target(sid: str, source: Source) -> str:
    if sid == "baze" and (base := _baze_base()):
        uri = urlsplit(base)
        return f"{uri.scheme}://{uri.netloc}{'/…' if uri.path else ''}/chat/completions"
    return source.target


def list_connections() -> list[dict[str, object]]:
    return [
        {
            "id": sid, "name": source.name, "group": source.group, "role": source.role,
            "target": _display_target(sid, source), "module": source.module,
            "setting": source.credential,
            "configured": (KisReadOnlyQuoteSource.is_configured() if sid == "kis" else (not source.credential or bool(os.getenv(source.credential, "").strip())))
            and (sid != "baze" or bool(_baze_base())),
        }
        for sid, source in SOURCES.items()
    ]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def _get_text(url: str, headers: dict[str, str]) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "CryptoQuantTrading/1.0 (read-only diagnostics)", **headers})
    with urllib.request.build_opener(_NoRedirect()).open(request, timeout=4.0) as response:
        return response.read(2_000_000).decode("utf-8", errors="replace")


def _valid_response(sid: str, raw: str) -> bool:
    if sid in _RSS_IDS:
        return ET.fromstring(raw).tag.rsplit("}", 1)[-1].lower() in {"rss", "feed", "rdf"}
    if sid == "stooq":
        return bool(parse_stooq_daily_csv(raw, "QQQ"))
    if sid == "yahoo":
        return bool(parse_yahoo_chart_json(raw, "QQQ"))
    if sid == "fred":
        return bool(parse_fred_csv(raw, "US10Y"))
    data = json.loads(raw)
    if sid == "binance":
        return isinstance(data, list) and bool(data) and isinstance(data[0], list) and len(data[0]) >= 6
    if sid == "upbit":
        return isinstance(data, list) and bool(data) and isinstance(data[0], dict) and "trade_price" in data[0]
    if not isinstance(data, dict):
        return False
    if sid == "bybit":
        result = data.get("result")
        return data.get("retCode") == 0 and isinstance(result, dict) and bool(result.get("list"))
    if sid == "ecos":
        series = data.get("StatisticSearch")
        return isinstance(series, dict) and bool(series.get("row"))
    return isinstance(data.get("data"), list) or isinstance(data.get("results"), list)


def check_connection(sid: str) -> dict[str, object]:
    source = SOURCES[sid]
    if sid == "kis":
        started = monotonic()
        now = datetime.now(UTC)
        if not KisReadOnlyQuoteSource.is_configured():
            return {
                "status": "unconfigured",
                "message": "KIS_APP_KEY와 KIS_APP_SECRET을 환경 변수로 설정해 주세요.",
                "checked_at": now.isoformat(),
                "elapsed_ms": None,
            }
        try:
            KisReadOnlyQuoteSource().fetch("KOSPI")
            status, message = "ok", "한국투자증권에서 읽기 전용 지수 현재가를 받았어요."
        except Exception:
            status, message = "error", "KIS 지수 현재가 조회에 실패했어요. API 앱과 시세 권한을 확인해 주세요."
        return {
            "status": status,
            "message": message,
            "checked_at": datetime.now(UTC).isoformat(),
            "elapsed_ms": round((monotonic() - started) * 1000),
        }
    key = os.getenv(source.credential, "").strip() if source.credential else ""
    now = datetime.now(UTC)
    started = monotonic()
    status, message = "unconfigured", "필요한 연결 설정이 없어요."
    headers: dict[str, str] = {}
    url = source.probe
    if sid == "fred":
        url += f"&cosd={(now - timedelta(days=30)):%Y-%m-%d}"
    if sid == "baze" and key and (base := _baze_base()):
        url = f"{base}/models/?type=llm"
        headers["Authorization"] = f"Bearer {key}"
    if sid == "ecos" and key:
        url = ecos_usdkrw_url(quote(key, safe=""), now)
    if url:
        try:
            if _valid_response(sid, _get_text(url, headers)):
                status = "ok"
                message = "AI 모델 목록에 접근했어요. 답변 생성은 검사하지 않았어요." if sid == "baze" else "조회 응답을 받았어요. 자료의 최신 여부는 별도예요."
            else:
                status, message = "no_data", "응답은 왔지만 기대한 자료가 없어요."
        except HTTPError as exc:
            if exc.code in {401, 403}:
                status, message = "denied", "조회 요청이 거절됐어요. 연결 설정이나 서비스 접근 권한을 확인해 주세요."
            elif exc.code == 429:
                status, message = "error", "요청 한도에 걸렸어요. 잠시 후 다시 확인해 주세요."
            else:
                status, message = "error", f"상대 서비스에서 조회를 완료하지 못했어요 (HTTP {exc.code})."
            exc.close()
        except (OSError, URLError):
            status, message = "error", "응답을 받지 못했어요. 잠시 후 다시 확인해 주세요."
        except (ValueError, TypeError, ET.ParseError, AttributeError):
            status, message = "no_data", "응답은 왔지만 기대한 형식이 아니에요."
    return {
        "status": status, "message": message, "checked_at": datetime.now(UTC).isoformat(),
        "elapsed_ms": round((monotonic() - started) * 1000) if url else None,
    }
