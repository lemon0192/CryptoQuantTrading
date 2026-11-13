"""Read-only Bybit V5 klines with bounded retries and deterministic time windows.

Only public GET /v5/market/kline is used. No order endpoint or API keys.
"""

from __future__ import annotations

import json
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError, ValidationError

_BYBIT_URL = "https://api.bybit.com/v5/market/kline"
_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})
_RESTRICTED_HTTP = frozenset({403, 451})
_RETRYABLE_RET_CODES = frozenset({10006, 10016})
_TIMEFRAMES = {"1m": "1", "5m": "5", "15m": "15", "1h": "60", "4h": "240", "1d": "D"}


@dataclass(frozen=True, slots=True)
class RawPage:
    """Public response envelope and request details for forensic provenance."""

    start: datetime
    end: datetime
    observed_at: datetime
    request_url: str
    payload: dict[str, object]


@dataclass(frozen=True, slots=True)
class KlineBatch:
    candles: tuple[Candle, ...]
    pages: tuple[RawPage, ...]


def _milliseconds(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _utc(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValidationError(f"{label} must be timezone-aware UTC")


def _parse_candle(
    row: object, market: Market, timeframe: Timeframe, *, observed_at: datetime
) -> Candle:
    _utc(observed_at, "observed_at")
    if not isinstance(row, list) or len(row) < 6:
        raise DataSourceError("Bybit returned malformed kline row")
    try:
        # The endpoint documents millisecond UTC start time and decimal strings.
        stamp = int(row[0])
        if str(row[0]) != str(stamp):
            raise ValueError("not a millisecond timestamp")
        opened = datetime.fromtimestamp(stamp / 1000, tz=UTC)
        prices = tuple(Decimal(x) for x in row[1:6])
        if any(not isinstance(x, str) for x in row[1:6]):
            raise ValueError("expected decimal strings")
        return Candle(
            market=market,
            timeframe=timeframe,
            open_time=opened,
            open=prices[0],
            high=prices[1],
            low=prices[2],
            close=prices[3],
            volume=prices[4],
            # Historical candles can only be consumed once fetched in live systems;
            # for historical research use the conservative theoretical close time.
            available_at=opened + timeframe.duration,
        )
    except (ValueError, TypeError, OverflowError, OSError, InvalidOperation, ValidationError) as exc:
        raise DataSourceError("Bybit returned invalid OHLCV candle") from exc


class BybitKlineSource:
    """Fetch closed spot candles on the half-open interval [start, end).

    A callable opener is injectable to test transport without using the internet.
    No hidden fallback to synthetic candles is permitted.
    """

    def __init__(
        self,
        *,
        opener: Callable[..., object] = urlopen,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleeper: Callable[[float], None] = time.sleep,
        timeout: float = 15.0,
        max_retries: int = 3,
        page_limit: int = 1000,
    ) -> None:
        if timeout <= 0 or not 1 <= page_limit <= 1000 or not 0 <= max_retries <= 8:
            raise ValidationError("invalid Bybit transport settings")
        self.opener = opener
        self.clock = clock
        self.sleeper = sleeper
        self.timeout = timeout
        self.max_retries = max_retries
        self.page_limit = page_limit

    def _get(self, url: str) -> dict[str, object]:
        request = Request(url, headers={"Accept": "application/json", "User-Agent": "CryptoQuantTrading/0.2"})
        for attempt in range(self.max_retries + 1):
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    # Bound response size to avoid unexpected memory consumption.
                    raw = response.read(4_000_001)
                if len(raw) > 4_000_000:
                    raise DataSourceError("Bybit response exceeded size limit")
                result = json.loads(raw)
                if not isinstance(result, dict):
                    raise DataSourceError("Bybit response is not an object")
                code = result.get("retCode")
                if type(code) is not int:
                    raise DataSourceError("Bybit response missing integer retCode")
                if code in _RETRYABLE_RET_CODES and attempt < self.max_retries:
                    self.sleeper(min(2**attempt, 8))
                    continue
                if code != 0:
                    raise DataSourceError(f"Bybit returned retCode={code}")
                return result
            except HTTPError as exc:
                if exc.code in _RETRYABLE_HTTP and attempt < self.max_retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    wait = min(2**attempt, 8)
                    if retry_after and retry_after.isdecimal():
                        wait = min(max(int(retry_after), wait), 30)
                    self.sleeper(wait)
                    continue
                if exc.code in _RESTRICTED_HTTP:
                    raise DataSourceError(
                        f"Bybit HTTP error {exc.code}: access denied or regionally restricted"
                    ) from exc
                raise DataSourceError(f"Bybit HTTP error {exc.code}") from exc
            except (URLError, HTTPException, ssl.SSLError, TimeoutError, ConnectionError) as exc:
                if attempt < self.max_retries:
                    self.sleeper(min(2**attempt, 8))
                    continue
                raise DataSourceError("Bybit request failed after retries") from exc
            except (ValueError, UnicodeDecodeError) as exc:
                raise DataSourceError("Bybit returned invalid JSON") from exc
        raise DataSourceError("Bybit retry budget exhausted")

    def fetch_batch(
        self, market: Market, timeframe: Timeframe, start: datetime, end: datetime
    ) -> KlineBatch:
        if market.exchange is not Exchange.BYBIT or market.kind is not MarketKind.SPOT:
            raise ValidationError("Phase 1 supports Bybit spot markets only")
        if timeframe.value not in _TIMEFRAMES:
            raise ValidationError("unsupported Bybit timeframe")
        _utc(start, "start")
        _utc(end, "end")
        if start >= end:
            raise ValidationError("start must precede end")
        seconds = timeframe.duration.total_seconds()
        if start.timestamp() % seconds or end.timestamp() % seconds:
            raise ValidationError("range must align to candle boundaries")
        clock_time = self.clock()
        _utc(clock_time, "clock")
        if end > clock_time:
            raise ValidationError("end must not be later than current UTC time (exclude open candles)")

        # Bybit returns up to 1000 rows in newest-first order. Use non-overlapping
        # windows, end_ms-1 to obtain a strict [start,end) regardless of API end bound.
        cursor = start
        pages: list[RawPage] = []
        candles: dict[datetime, Candle] = {}
        while cursor < end:
            window_end = min(cursor + timeframe.duration * self.page_limit, end)
            query = {
                "category": "spot",
                "symbol": market.symbol,
                "interval": _TIMEFRAMES[timeframe.value],
                "start": _milliseconds(cursor),
                "end": _milliseconds(window_end) - 1,
                "limit": self.page_limit,
            }
            url = f"{_BYBIT_URL}?{urlencode(query)}"
            data = self._get(url)
            response = data.get("result")
            if not isinstance(response, dict) or not isinstance(response.get("list"), list):
                raise DataSourceError("Bybit response missing result.list")
            if response.get("symbol") != market.symbol or response.get("category") != "spot":
                raise DataSourceError("Bybit response market mismatch")
            observed = self.clock()
            _utc(observed, "clock")
            for row in response["list"]:
                candle = _parse_candle(row, market, timeframe, observed_at=observed)
                if not cursor <= candle.open_time < window_end:
                    continue
                if candle.close_time > observed:
                    continue  # In-progress candle: never treat as complete.
                previous = candles.get(candle.open_time)
                if previous is not None and previous != candle:
                    raise DataSourceError("conflicting duplicate candles in Bybit response")
                candles[candle.open_time] = candle
            pages.append(RawPage(cursor, window_end, observed, url, data))
            cursor = window_end
        return KlineBatch(tuple(candles[t] for t in sorted(candles)), tuple(pages))

    def fetch_candles(
        self, market: Market, timeframe: Timeframe, start: datetime, end: datetime
    ) -> tuple[Candle, ...]:
        return self.fetch_batch(market, timeframe, start, end).candles
