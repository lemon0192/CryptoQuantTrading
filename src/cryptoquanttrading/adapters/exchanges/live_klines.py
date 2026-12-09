"""Read-only live spot bars (including the bar still forming) for the situation chart.

Only public GET kline endpoints are called. There is no account or order API here.
Second bars come from Binance's public market-data mirror (Bybit has no second klines);
minute bars try Bybit first and fall back to the same mirror.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from cryptoquanttrading.errors import DataSourceError

_BYBIT_KLINE_URL = "https://api.bybit.com/v5/market/kline"
_BINANCE_KLINE_URL = "https://data-api.binance.vision/api/v3/klines"

#: Supported chart intervals and their length in seconds.
LIVE_INTERVALS: dict[str, int] = {"1s": 1, "10s": 10, "1m": 60, "5m": 300, "15m": 900}
_BYBIT_INTERVALS = {"1m": "1", "5m": "5", "15m": "15"}
_VENUE_LABELS = {"bybit": "Bybit 현물 공개 봉", "binance_vision": "Binance 공개 봉"}
_MAX_BYTES = 2_000_000


@dataclass(frozen=True, slots=True)
class LiveBar:
    open_time_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    closed: bool
    #: True for a bar taken from a delayed source to fill a span the live source did not cover.
    delayed: bool = False


@dataclass(frozen=True, slots=True)
class LiveBars:
    bars: tuple[LiveBar, ...]
    venue: str
    received_at: datetime
    #: Open time of the newest delayed bar, when delayed bars were mixed in.
    delayed_until_ms: int | None = None

    @property
    def venue_label(self) -> str:
        return _VENUE_LABELS.get(self.venue, self.venue)


def _read_json(url: str, *, opener: Callable[..., object], timeout: float) -> object:
    request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with opener(request, timeout=timeout) as response:  # type: ignore[attr-defined]
            raw = response.read(_MAX_BYTES + 1)
    except (TimeoutError, urllib.error.URLError, OSError) as exc:
        raise DataSourceError("실시간 봉 서버에 연결하지 못했어요.") from exc
    if len(raw) > _MAX_BYTES:
        raise DataSourceError("실시간 봉 응답 크기가 허용 범위를 넘었어요.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataSourceError("실시간 봉 응답 형식이 올바르지 않아요.") from exc


_YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
#: Domestic stocks whose delayed (about 20 minutes) minute bars can fill spans before live accumulation.
KR_YAHOO_MINUTE_TICKERS = {"005930": "005930.KS", "000660": "000660.KS"}


def fetch_yahoo_minute_bars(
    symbol: str, *, opener: Callable[..., object] = urllib.request.urlopen, timeout: float = 4.0,
) -> list[LiveBar]:
    """Today's delayed 1-minute bars. Bars without a volume and the still-forming last bar are left out."""
    ticker = KR_YAHOO_MINUTE_TICKERS.get(symbol.strip().upper())
    if ticker is None:
        raise DataSourceError("지연 분봉 조회 대상이 아니에요.")
    request = urllib.request.Request(
        f"{_YAHOO_CHART_URL}/{urllib.parse.quote(ticker, safe='')}?interval=1m&range=1d",
        headers={"Accept": "application/json", "User-Agent": "CryptoQuantTrading-SituationRoom/1.6 (read-only)"},
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:  # type: ignore[attr-defined]
            body = json.loads(response.read(_MAX_BYTES).decode("utf-8"))
        result = body["chart"]["result"][0]
        stamps = result["timestamp"]
        quote = result["indicators"]["quote"][0]
        columns = [quote[name] for name in ("open", "high", "low", "close", "volume")]
    except (TimeoutError, urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise DataSourceError("지연 분봉을 받지 못했어요.") from exc
    bars: list[LiveBar] = []
    for index, stamp in enumerate(stamps[:-1]):
        try:
            values = [Decimal(str(column[index])) for column in columns]
            open_ms = int(stamp) * 1000
        except (InvalidOperation, ValueError, TypeError, IndexError):
            continue
        o, h, low, c, v = values
        if not all(value.is_finite() for value in values) or min(o, h, low, c) <= 0 or v <= 0 or open_ms % 60_000:
            continue
        bars.append(LiveBar(open_ms, o, h, low, c, v, closed=True, delayed=True))
    return bars


def _bar(row: object, *, seconds: int, now_ms: int) -> LiveBar | None:
    """Parse one [open_time, open, high, low, close, volume, ...] row; drop malformed rows."""
    if not isinstance(row, list) or len(row) < 6:
        return None
    try:
        open_ms = int(str(row[0]))
        o, h, low, c, v = (Decimal(str(value)) for value in row[1:6])
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not all(value.is_finite() for value in (o, h, low, c, v)):
        return None
    if min(o, h, low, c) <= 0 or v < 0 or h < max(o, c, low) or low > min(o, c):
        return None
    return LiveBar(open_ms, o, h, low, c, v, closed=open_ms + seconds * 1000 <= now_ms)


def _ordered(rows: Sequence[object], *, seconds: int, now_ms: int) -> tuple[LiveBar, ...]:
    by_time = {bar.open_time_ms: bar for row in rows if (bar := _bar(row, seconds=seconds, now_ms=now_ms))}
    return tuple(by_time[stamp] for stamp in sorted(by_time))


def _fetch_bybit(symbol: str, interval: str, limit: int, *, opener: Callable[..., object], timeout: float, now_ms: int) -> tuple[LiveBar, ...]:
    query = urllib.parse.urlencode({
        "category": "spot", "symbol": symbol, "interval": _BYBIT_INTERVALS[interval], "limit": limit,
    })
    body = _read_json(f"{_BYBIT_KLINE_URL}?{query}", opener=opener, timeout=timeout)
    result = body.get("result") if isinstance(body, dict) else None
    rows = result.get("list") if isinstance(result, dict) else None
    if not isinstance(body, dict) or body.get("retCode") != 0 or not isinstance(rows, list):
        raise DataSourceError("Bybit에서 실시간 봉을 받지 못했어요.")
    return _ordered(rows, seconds=LIVE_INTERVALS[interval], now_ms=now_ms)


def _fetch_binance(symbol: str, interval: str, limit: int, *, opener: Callable[..., object], timeout: float, now_ms: int) -> tuple[LiveBar, ...]:
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    rows = _read_json(f"{_BINANCE_KLINE_URL}?{query}", opener=opener, timeout=timeout)
    if not isinstance(rows, list):
        raise DataSourceError("Binance에서 실시간 봉을 받지 못했어요.")
    return _ordered(rows, seconds=LIVE_INTERVALS[interval], now_ms=now_ms)


def aggregate_bars(bars: Sequence[LiveBar], seconds: int, *, source_seconds: int = 1) -> tuple[LiveBar, ...]:
    """Group ascending bars into UTC-aligned buckets of ``seconds``.

    A bucket is closed only when the bar that ends it is present and closed. The first
    bucket is dropped when its opening bars are missing, so no bucket has a false open.
    """
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    span = seconds * 1000
    buckets: dict[int, list[LiveBar]] = {}
    for bar in bars:
        buckets.setdefault(bar.open_time_ms // span * span, []).append(bar)
    result: list[LiveBar] = []
    for index, start in enumerate(sorted(buckets)):
        group = sorted(buckets[start], key=lambda bar: bar.open_time_ms)
        if index == 0 and group[0].open_time_ms != start:
            continue
        result.append(LiveBar(
            open_time_ms=start,
            open=group[0].open,
            high=max(bar.high for bar in group),
            low=min(bar.low for bar in group),
            close=group[-1].close,
            volume=sum((bar.volume for bar in group), start=Decimal(0)),
            closed=group[-1].closed and group[-1].open_time_ms + source_seconds * 1000 >= start + span,
        ))
    return tuple(result)


class LiveKlineService:
    """Fetch live bars with a short cache so several viewers share one upstream call."""

    def __init__(
        self,
        *,
        allow_live_market: bool,
        opener: Callable[..., object] = urllib.request.urlopen,
        monotonic: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(tz=UTC),
    ) -> None:
        self._allow_live_market = allow_live_market
        self._opener = opener
        self._monotonic = monotonic
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str], tuple[float, LiveBars]] = {}

    @property
    def enabled(self) -> bool:
        return self._allow_live_market

    def fetch(self, symbol: str, interval: str) -> LiveBars:
        if interval not in LIVE_INTERVALS:
            raise DataSourceError("지원하지 않는 봉 단위예요.")
        if not self._allow_live_market:
            raise DataSourceError("이 실행 환경에서는 외부 시세 조회가 꺼져 있어요.")
        key = (symbol, interval)
        ttl = 0.8 if LIVE_INTERVALS[interval] < 60 else 2.0
        with self._lock:
            cached = self._cache.get(key)
            if cached and self._monotonic() - cached[0] < ttl:
                return cached[1]
        fresh = self._fetch(symbol, interval)
        with self._lock:
            self._cache[key] = (self._monotonic(), fresh)
        return fresh

    def _fetch(self, symbol: str, interval: str) -> LiveBars:
        now = self._wall_clock()
        now_ms = int(now.timestamp() * 1000)
        if interval == "10s":
            seconds = _fetch_binance(symbol, "1s", 1000, opener=self._opener, timeout=3.0, now_ms=now_ms)
            bars, venue = aggregate_bars(seconds, 10), "binance_vision"
        elif interval == "1s":
            bars, venue = _fetch_binance(symbol, "1s", 300, opener=self._opener, timeout=3.0, now_ms=now_ms), "binance_vision"
        else:
            try:
                bars, venue = _fetch_bybit(symbol, interval, 240, opener=self._opener, timeout=3.0, now_ms=now_ms), "bybit"
                if len(bars) < 15:
                    raise DataSourceError("Bybit 실시간 봉이 부족해요.")
            except DataSourceError:
                bars, venue = _fetch_binance(symbol, interval, 240, opener=self._opener, timeout=3.0, now_ms=now_ms), "binance_vision"
        if not bars:
            raise DataSourceError("유효한 실시간 봉을 받지 못했어요.")
        return LiveBars(bars=bars, venue=venue, received_at=now)
