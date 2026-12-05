"""Read-only multi-venue public spot klines fetcher (Bybit -> Binance Vision mirror).

Strictly read-only market data (`GET` only, zero credentials, zero order endpoints).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError

_BINANCE_VISION_URL = "https://data-api.binance.vision/api/v3/klines"
_BINANCE_INTERVALS: dict[Timeframe, str] = {
    Timeframe.MINUTE_1: "1m",
    Timeframe.MINUTE_5: "5m",
    Timeframe.MINUTE_15: "15m",
    Timeframe.HOUR_1: "1h",
    Timeframe.HOUR_4: "4h",
    Timeframe.DAY_1: "1d",
}


def fetch_binance_vision_klines(
    symbol: str,
    timeframe: Timeframe,
    *,
    limit: int = 96,
    timeout: float = 5.0,
    end: datetime | None = None,
) -> list[Candle]:
    """Fetch closed public spot klines from Binance's global market-data mirror."""
    interval = _BINANCE_INTERVALS.get(timeframe, "1h")
    params: dict[str, str | int] = {"symbol": symbol.upper(), "interval": interval, "limit": min(max(limit, 10), 200)}
    if end is not None:
        params["endTime"] = int(end.timestamp() * 1000) - 1
    query = urllib.parse.urlencode(params)
    url = f"{_BINANCE_VISION_URL}?{query}"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "CryptoQuantTrading/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(4_000_000)
    except (TimeoutError, urllib.error.URLError, OSError) as exc:
        raise DataSourceError(f"공개 시세 서버 연결 지연: {exc}") from exc

    try:
        rows = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataSourceError("공개 시세 응답 형식을 해석할 수 없어요.") from exc

    if not isinstance(rows, list) or not rows:
        raise DataSourceError("공개 시세 데이터가 비어 있어요.")

    market = Market(Exchange.BINANCE, MarketKind.SPOT, symbol.upper())
    tf_sec = int(timeframe.duration.total_seconds())
    candles: list[Candle] = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 6:
            continue
        try:
            open_ms = int(row[0])
            open_sec = (open_ms // 1000 // tf_sec) * tf_sec
            open_dt = datetime.fromtimestamp(open_sec, tz=UTC)
            open_p = Decimal(str(row[1]))
            high_p = Decimal(str(row[2]))
            low_p = Decimal(str(row[3]))
            close_p = Decimal(str(row[4]))
            vol = Decimal(str(row[5]))
            candles.append(
                Candle(
                    market=market,
                    timeframe=timeframe,
                    open_time=open_dt,
                    open=open_p,
                    high=high_p,
                    low=low_p,
                    close=close_p,
                    volume=vol,
                    available_at=open_dt + timeframe.duration,
                )
            )
        except (ValueError, InvalidOperation, Exception):
            continue

    if not candles:
        raise DataSourceError("유효한 공개 캔들을 구성하지 못했어요.")
    # Deduplicate by open_time in ascending order
    by_time = {c.open_time: c for c in candles}
    return [by_time[t] for t in sorted(by_time)]


def fetch_public_spot_candles_with_status(
    symbol: str,
    timeframe: Timeframe,
    *,
    bars: int = 96,
    timeout: float = 4.0,
) -> tuple[list[Candle], str, datetime]:
    """Fetch public read-only spot candles and report which venue responded."""
    now = datetime.now(tz=UTC)
    tf_sec = int(timeframe.duration.total_seconds())
    aligned_end = datetime.fromtimestamp((int(now.timestamp()) // tf_sec) * tf_sec, tz=UTC)
    start = aligned_end - timeframe.duration * bars

    try:
        bybit_market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol.upper())
        batch = BybitKlineSource(timeout=min(timeout, 3.0), max_retries=0).fetch_batch(
            bybit_market, timeframe, start, aligned_end
        )
        if len(batch.candles) >= 15:
            return list(batch.candles), "bybit", datetime.now(tz=UTC)
    except Exception:
        pass

    candles = fetch_binance_vision_klines(symbol, timeframe, limit=bars, timeout=timeout)
    return candles, "binance_vision", datetime.now(tz=UTC)


def fetch_public_spot_candles(
    symbol: str,
    timeframe: Timeframe,
    *,
    bars: int = 96,
    timeout: float = 4.0,
) -> list[Candle]:
    """Fetch public read-only spot candles trying Bybit first, then Binance Vision."""
    candles, _venue, _fetched_at = fetch_public_spot_candles_with_status(
        symbol,
        timeframe,
        bars=bars,
        timeout=timeout,
    )
    return candles


def fetch_spot_maturity_candles(symbol: str, timeframe: Timeframe, expiry: datetime) -> list[Candle]:
    """Fetch a narrow historical window when the regular feed no longer covers expiry."""
    interval = int(timeframe.duration.total_seconds())
    end = datetime.fromtimestamp(int(expiry.timestamp()) // interval * interval, tz=UTC)
    try:
        market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol)
        batch = BybitKlineSource(timeout=2.5, max_retries=0).fetch_batch(
            market, timeframe, end - timeframe.duration * 2, end,
        )
        if any(bar.close_time == end and bar.known_at <= expiry for bar in batch.candles):
            return list(batch.candles)
    except DataSourceError:
        pass
    return fetch_binance_vision_klines(symbol, timeframe, limit=10, timeout=2.5, end=end)
