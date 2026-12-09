"""Read-only, short-interval market quote adapters for the situation room.

This module only calls public quote endpoints. It has no account or order API.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Protocol

from cryptoquanttrading.domain.instruments import MarketTheater, get_instrument_spec
from cryptoquanttrading.errors import DataSourceError

_BYBIT_TICKER_URL = "https://api.bybit.com/v5/market/tickers"
_BINANCE_TICKER_URL = "https://data-api.binance.vision/api/v3/ticker/24hr"
_YAHOO_CHART_URLS = (
    "https://query1.finance.yahoo.com/v8/finance/chart",
    "https://query2.finance.yahoo.com/v8/finance/chart",
)
_US_YAHOO_TICKERS: dict[str, tuple[str, str]] = {
    "IXIC": ("^IXIC", "PTS"),
    "NDX": ("^NDX", "PTS"),
    "SPX": ("^GSPC", "PTS"),
    "SPY": ("SPY", "USD"),
    "QQQ": ("QQQ", "USD"),
    "SOXX": ("SOXX", "USD"),
    "IBIT": ("IBIT", "USD"),
}
_KIS_BASE_URL = "https://openapi.koreainvestment.com:9443"
_KIS_INDEX_CODES = {"KOSPI": "0001", "KOSDAQ": "1001"}
_KIS_STOCKS = frozenset({"005930", "000660"})


@dataclass(frozen=True, slots=True)
class LiveMarketQuote:
    symbol: str
    price: Decimal
    change_pct: Decimal | None
    currency: str
    source: str
    observed_at: datetime
    received_at: datetime
    time_label: str

    def as_dict(self) -> dict[str, object]:
        return {
            "status": "ok",
            "symbol": self.symbol,
            "price": float(self.price),
            "change_pct": float(self.change_pct) if self.change_pct is not None else None,
            "currency": self.currency,
            "source": self.source,
            "observed_at": self.observed_at.astimezone(UTC).isoformat(),
            "received_at": self.received_at.astimezone(UTC).isoformat(),
            "time_label": self.time_label,
            "message": "",
        }


@dataclass(frozen=True, slots=True)
class QuoteUnavailable:
    status: str
    symbol: str
    message: str

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "symbol": self.symbol,
            "price": None,
            "change_pct": None,
            "currency": "",
            "source": "",
            "observed_at": None,
            "received_at": None,
            "time_label": "",
            "message": self.message,
        }


def _json_response(request: urllib.request.Request, *, timeout: float, opener: Callable[..., object]) -> dict[str, object]:
    try:
        with opener(request, timeout=timeout) as response:  # type: ignore[attr-defined]
            raw = response.read(1_000_001)
    except (TimeoutError, urllib.error.URLError, OSError) as exc:
        raise DataSourceError("시세 서버에 연결하지 못했어요.") from exc
    if len(raw) > 1_000_000:
        raise DataSourceError("시세 응답 크기가 허용 범위를 넘었어요.")
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataSourceError("시세 응답 형식이 올바르지 않아요.") from exc
    if not isinstance(body, dict):
        raise DataSourceError("시세 응답 형식이 올바르지 않아요.")
    return body


def _decimal(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise DataSourceError(f"시세 응답의 {field} 값이 올바르지 않아요.") from exc
    if not result.is_finite():
        raise DataSourceError(f"시세 응답의 {field} 값이 올바르지 않아요.")
    return result


def _timestamp_ms(value: object, fallback: datetime) -> datetime:
    try:
        stamp = int(str(value))
        if stamp > 0:
            return datetime.fromtimestamp(stamp / 1000, tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return fallback.astimezone(UTC)


def _fetch_bybit_ticker(symbol: str, *, opener: Callable[..., object], timeout: float) -> LiveMarketQuote:
    url = f"{_BYBIT_TICKER_URL}?{urllib.parse.urlencode({'category': 'spot', 'symbol': symbol})}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    body = _json_response(request, timeout=timeout, opener=opener)
    result = body.get("result")
    rows = result.get("list") if isinstance(result, dict) else None
    row = rows[0] if isinstance(rows, list) and rows else None
    if body.get("retCode") != 0 or not isinstance(row, dict):
        raise DataSourceError("Bybit에서 현재 시세를 받지 못했어요.")
    now = datetime.now(tz=UTC)
    price = _decimal(row.get("lastPrice"), "lastPrice")
    if price <= 0:
        raise DataSourceError("Bybit 현재 시세가 0 이하예요.")
    raw_change = row.get("price24hPcnt")
    change = _decimal(raw_change, "price24hPcnt") * Decimal(100) if raw_change not in (None, "") else None
    return LiveMarketQuote(
        symbol=symbol,
        price=price,
        change_pct=change,
        currency="USDT",
        source="Bybit 현물 공개 시세",
        observed_at=_timestamp_ms(body.get("time"), now),
        received_at=now,
        time_label="거래소 응답 시각",
    )


def _fetch_binance_ticker(symbol: str, *, opener: Callable[..., object], timeout: float) -> LiveMarketQuote:
    url = f"{_BINANCE_TICKER_URL}?{urllib.parse.urlencode({'symbol': symbol})}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    body = _json_response(request, timeout=timeout, opener=opener)
    price = _decimal(body.get("lastPrice"), "lastPrice")
    if price <= 0:
        raise DataSourceError("Binance 현재 시세가 0 이하예요.")
    now = datetime.now(tz=UTC)
    change = _decimal(body.get("priceChangePercent"), "priceChangePercent") if body.get("priceChangePercent") not in (None, "") else None
    return LiveMarketQuote(
        symbol=symbol,
        price=price,
        change_pct=change,
        currency="USDT",
        source="Binance 공개 시세",
        observed_at=_timestamp_ms(body.get("closeTime"), now),
        received_at=now,
        time_label="거래소 응답 시각",
    )


def _fetch_yahoo_us_quote(symbol: str, *, opener: Callable[..., object], timeout: float) -> LiveMarketQuote:
    mapping = _US_YAHOO_TICKERS.get(symbol)
    if mapping is None:
        raise DataSourceError("미국 지연 시세 조회 대상이 아니에요.")
    ticker, currency = mapping
    encoded = urllib.parse.quote(ticker, safe="")
    last_error: Exception | None = None
    for base_url in _YAHOO_CHART_URLS:
        url = f"{base_url}/{encoded}?range=5d&interval=1d"
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "CryptoQuantTrading-SituationRoom/1.6 (read-only)",
            },
            method="GET",
        )
        try:
            body = _json_response(request, timeout=timeout, opener=opener)
            chart = body.get("chart")
            results = chart.get("result") if isinstance(chart, dict) else None
            first = results[0] if isinstance(results, list) and results else None
            meta = first.get("meta") if isinstance(first, dict) else None
            if not isinstance(meta, dict):
                raise DataSourceError("Yahoo Finance 시세 메타 정보가 없어요.")
            raw_price = meta.get("regularMarketPrice")
            if raw_price in (None, ""):
                raise DataSourceError("Yahoo Finance 현재가 값이 없어요.")
            price = _decimal(raw_price, "regularMarketPrice")
            if price <= 0:
                raise DataSourceError("Yahoo Finance 현재가가 0 이하예요.")
            prev_raw = meta.get("chartPreviousClose") or meta.get("previousClose")
            change: Decimal | None = None
            if prev_raw not in (None, ""):
                prev = _decimal(prev_raw, "chartPreviousClose")
                if prev > 0:
                    change = ((price - prev) / prev) * Decimal(100)
            now = datetime.now(tz=UTC)
            market_time = meta.get("regularMarketTime")
            observed = now
            if market_time not in (None, ""):
                try:
                    ts = int(str(market_time))
                    if ts > 0:
                        observed = datetime.fromtimestamp(ts, tz=UTC)
                except (TypeError, ValueError, OverflowError, OSError):
                    observed = now
            return LiveMarketQuote(
                symbol=symbol,
                price=price,
                change_pct=change,
                currency=currency,
                source="Yahoo Finance 공개 시세 (지연)",
                observed_at=observed,
                received_at=now,
                time_label="지연 시세 기준 시각",
            )
        except (DataSourceError, ValueError, TypeError) as exc:
            last_error = exc
    raise DataSourceError("Yahoo Finance에서 미국 지연 시세를 받지 못했어요.") from last_error


class KisReadOnlyQuoteSource:
    """KIS read-only domestic stock/index quote client with an in-memory token."""

    def __init__(
        self,
        *,
        opener: Callable[..., object] = urllib.request.urlopen,
        timeout: float = 4.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._opener = opener
        self._timeout = timeout
        self._clock = clock
        self._lock = threading.Lock()
        self._token = ""
        self._token_expires_at = datetime.min.replace(tzinfo=UTC)

    @staticmethod
    def is_configured() -> bool:
        return bool(os.getenv("KIS_APP_KEY", "").strip() and os.getenv("KIS_APP_SECRET", "").strip())

    def _access_token(self, app_key: str, app_secret: str) -> str:
        now = self._clock().astimezone(UTC)
        with self._lock:
            if self._token and now + timedelta(minutes=5) < self._token_expires_at:
                return self._token
            url = f"{_KIS_BASE_URL}/oauth2/tokenP"
            request = urllib.request.Request(
                url,
                data=json.dumps({"grant_type": "client_credentials", "appkey": app_key, "appsecret": app_secret}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            body = _json_response(request, timeout=self._timeout, opener=self._opener)
            token = body.get("access_token")
            if not isinstance(token, str) or not token:
                raise DataSourceError("KIS 접근 토큰을 받지 못했어요.")
            try:
                expires_in = max(600, int(body.get("expires_in", 86400)))
            except (TypeError, ValueError):
                expires_in = 86400
            self._token = token
            self._token_expires_at = now + timedelta(seconds=expires_in)
            return token

    def fetch(self, symbol: str) -> LiveMarketQuote:
        clean = symbol.strip().upper()
        if clean not in _KIS_STOCKS and clean not in _KIS_INDEX_CODES:
            raise DataSourceError("KIS 현재가 조회 대상이 아니에요.")
        app_key = os.getenv("KIS_APP_KEY", "").strip()
        app_secret = os.getenv("KIS_APP_SECRET", "").strip()
        if not app_key or not app_secret:
            raise DataSourceError("KIS_APP_KEY와 KIS_APP_SECRET을 설정하면 한국 장중 시세를 조회할 수 있어요.")
        token = self._access_token(app_key, app_secret)

        if clean in _KIS_INDEX_CODES:
            path = "/uapi/domestic-stock/v1/quotations/inquire-index-price"
            tr_id = "FHPUP02100000"
            params = {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": _KIS_INDEX_CODES[clean]}
            price_field, change_field, currency = "bstp_nmix_prpr", "bstp_nmix_prdy_ctrt", "PTS"
        else:
            path = "/uapi/domestic-stock/v1/quotations/inquire-price"
            tr_id = "FHKST01010100"
            params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": clean}
            price_field, change_field, currency = "stck_prpr", "prdy_ctrt", "KRW"
        url = f"{_KIS_BASE_URL}{path}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(
            url,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
                "authorization": f"Bearer {token}",
                "appkey": app_key,
                "appsecret": app_secret,
                "tr_id": tr_id,
            },
            method="GET",
        )
        body = _json_response(request, timeout=self._timeout, opener=self._opener)
        if body.get("rt_cd") != "0" or not isinstance(body.get("output"), dict):
            raise DataSourceError("KIS 현재가 조회가 거절되었어요. API 앱과 조회 권한을 확인해 주세요.")
        output = body["output"]
        price = _decimal(output.get(price_field), price_field)
        if price <= 0:
            raise DataSourceError("KIS 현재가 응답이 0 이하예요.")
        raw_change = output.get(change_field)
        change = _decimal(raw_change, change_field) if raw_change not in (None, "") else None
        now = self._clock().astimezone(UTC)
        return LiveMarketQuote(
            symbol=clean,
            price=price,
            change_pct=change,
            currency=currency,
            source="한국투자증권 현재가 조회",
            observed_at=now,
            received_at=now,
            time_label="KIS 조회 응답 시각 · 장중 체결 시각 아님",
        )


class KrQuoteSource(Protocol):
    """A second read-only domestic quote source (NH namuh PLUG), tried before KIS."""

    def is_configured(self) -> bool: ...
    def supports(self, symbol: str) -> bool: ...
    def fetch(self, symbol: str) -> LiveMarketQuote: ...


class SituationQuoteService:
    """Select a read-only quote source for a supported instrument."""

    def __init__(
        self,
        *,
        allow_live_market: bool,
        opener: Callable[..., object] = urllib.request.urlopen,
        kis_source: KisReadOnlyQuoteSource | None = None,
        nh_source: KrQuoteSource | None = None,
    ) -> None:
        self._allow_live_market = allow_live_market
        self._nh = nh_source
        self._opener = opener
        self._kis = kis_source or KisReadOnlyQuoteSource(opener=opener)

    def fetch(self, symbol: str) -> dict[str, object]:
        clean = symbol.strip().upper()
        if not self._allow_live_market:
            return QuoteUnavailable("unavailable", clean, "이 실행 환경에서는 외부 시세 조회가 꺼져 있어요.").as_dict()
        try:
            theater = get_instrument_spec(clean).theater
        except (KeyError, ValueError):
            return QuoteUnavailable("unsupported", clean, "지원하지 않는 종목이에요.").as_dict()

        if theater is MarketTheater.CRYPTO:
            errors: list[Exception] = []
            for fetcher in (_fetch_bybit_ticker, _fetch_binance_ticker):
                try:
                    return fetcher(clean, opener=self._opener, timeout=3.0).as_dict()
                except (DataSourceError, ValueError, TypeError) as exc:
                    errors.append(exc)
            return QuoteUnavailable("error", clean, "공개 거래소에서 현재 시세를 받지 못했어요. 차트 봉과 판단은 유지합니다.").as_dict()
        if theater is MarketTheater.KR_EQUITY:
            if self._nh is not None and self._nh.is_configured() and self._nh.supports(clean):
                try:
                    return self._nh.fetch(clean).as_dict()
                except (DataSourceError, ValueError, TypeError):
                    if not KisReadOnlyQuoteSource.is_configured():
                        return QuoteUnavailable("error", clean, "NH투자증권 현재가 조회에 실패했어요. 기존 일간 자료는 유지합니다.").as_dict()
            if not KisReadOnlyQuoteSource.is_configured():
                return QuoteUnavailable("unconfigured", clean, "KIS_APP_KEY와 KIS_APP_SECRET을 설정하면 한국 장중 시세를 조회할 수 있어요.").as_dict()
            try:
                return self._kis.fetch(clean).as_dict()
            except (DataSourceError, ValueError, TypeError):
                return QuoteUnavailable("error", clean, "한국투자증권 현재가 조회에 실패했어요. 기존 일간 자료는 유지합니다.").as_dict()
        if theater is MarketTheater.US_EQUITY:
            try:
                return _fetch_yahoo_us_quote(clean, opener=self._opener, timeout=4.0).as_dict()
            except (DataSourceError, ValueError, TypeError):
                return QuoteUnavailable("error", clean, "미국 지연 시세를 받지 못했어요. 기존 일간 자료는 유지합니다.").as_dict()
        return QuoteUnavailable("unsupported", clean, "이 종목은 장중 현재가 조회 대상이 아니에요.").as_dict()
