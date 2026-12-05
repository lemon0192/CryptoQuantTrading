"""Phase 13 US Equity/ETF, Macro (FRED + BOK ECOS), and Kimchi Premium unified sources.

Every source implements `UnifiedDataSource` (fetch -> normalize -> UTC `available_at` -> fallback)
and degrades independently per theater when upstream endpoints are unavailable or delayed.
"""

from __future__ import annotations

import csv
import io
import json
import os
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote as url_quote

from cryptoquanttrading.core.markets.feed_contract import (
    DataSourceKind,
    NormalizedSourceRecord,
    UnifiedSourceResult,
)
from cryptoquanttrading.domain.instruments import MarketTheater
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe

HttpTextGetter = Callable[[str, float], str]

STOOQ_URL = "https://stooq.com/q/d/l/"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
_YAHOO_CHART_BACKUP = "https://query2.finance.yahoo.com/v8/finance/chart"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
ECOS_URL = "https://ecos.bok.or.kr/api/StatisticSearch"
UPBIT_URL = "https://api.upbit.com/v1/ticker"


def ecos_usdkrw_url(key: str, now: datetime) -> str:
    start = (now - timedelta(days=90)).strftime("%Y%m%d")
    end = now.strftime("%Y%m%d")
    return f"{ECOS_URL}/{key}/json/kr/1/90/731Y001/D/{start}/{end}/0000001"


_FRED_SERIES_MAP: dict[str, str] = {
    "US10Y": "DGS10",
    "US2Y": "DGS2",
    "DXY": "DTWEXBGS",
    "VIX": "VIXCLS",
    "USDKRW": "DEXKOUS",
}

_STOOQ_SYMBOL_MAP: dict[str, str] = {
    "SPY": "spy.us",
    "QQQ": "qqq.us",
    "SOXX": "soxx.us",
    "IBIT": "ibit.us",
}

YAHOO_DAILY_EQUITY_SYMBOLS = {
    "KOSPI": "^KS11", "KOSDAQ": "^KQ11", "005930": "005930.KS", "000660": "000660.KS",
    "IXIC": "^IXIC", "NDX": "^NDX", "SPX": "^GSPC",
}


def _default_http_get(url: str, timeout: float) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "CryptoQuantTrading-SituationRoom/1.4 (research; read-only)",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read().decode("utf-8", errors="replace")


def _safe_dec(raw: str | float | int | None) -> Decimal | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s == "." or s.lower() in {"nan", "null", "none"}:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite() or d <= Decimal("0"):
        return None
    return d


def parse_stooq_daily_csv(csv_text: str, symbol: str, *, limit: int = 90) -> list[Candle]:
    """Parse Stooq free daily CSV into UTC-aligned `DAY_1` `Candle` objects."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol.upper())
    candles: list[Candle] = []
    for row in reader:
        date_str = (row.get("Date") or "").strip()
        if not date_str:
            continue
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            continue
        o = _safe_dec(row.get("Open"))
        h = _safe_dec(row.get("High"))
        lo = _safe_dec(row.get("Low"))
        c = _safe_dec(row.get("Close"))
        v = _safe_dec(row.get("Volume")) or Decimal("1")
        if o is None or h is None or lo is None or c is None:
            continue
        hi = max(h, o, c, lo)
        lw = min(lo, o, c)
        candles.append(
            Candle(
                market=market,
                timeframe=Timeframe.DAY_1,
                open_time=d,
                open=o,
                high=hi,
                low=lw,
                close=c,
                volume=v,
                available_at=d + Timeframe.DAY_1.duration,
            )
        )
    candles.sort(key=lambda bar: bar.open_time)
    return candles[-limit:]


def parse_yahoo_chart_json(raw_json: str, symbol: str, *, limit: int = 90) -> list[Candle]:
    """Parse Yahoo Finance public chart JSON as backup daily source."""
    payload = json.loads(raw_json)
    result = ((payload.get("chart") or {}).get("result") or [None])[0]
    if not isinstance(result, dict):
        return []
    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or []

    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol.upper())
    seen_days: dict[datetime, Candle] = {}
    for idx, ts in enumerate(timestamps):
        if idx >= len(closes):
            break
        o = _safe_dec(opens[idx] if idx < len(opens) else None)
        h = _safe_dec(highs[idx] if idx < len(highs) else None)
        lo = _safe_dec(lows[idx] if idx < len(lows) else None)
        c = _safe_dec(closes[idx])
        v = _safe_dec(vols[idx] if idx < len(vols) else None) or Decimal("0")
        if o is None or h is None or lo is None or c is None:
            continue
        dt_raw = datetime.fromtimestamp(int(ts), tz=UTC)
        day_utc = datetime(dt_raw.year, dt_raw.month, dt_raw.day, tzinfo=UTC)
        seen_days[day_utc] = Candle(
            market=market,
            timeframe=Timeframe.DAY_1,
            open_time=day_utc,
            open=o,
            high=max(h, o, c, lo),
            low=min(lo, o, c),
            close=c,
            volume=v,
            available_at=day_utc + Timeframe.DAY_1.duration,
        )
    ordered = sorted(seen_days.values(), key=lambda bar: bar.open_time)
    return ordered[-limit:]


def fetch_yahoo_daily_equity(
    symbol: str, *, as_of: datetime, http_get: HttpTextGetter = _default_http_get
) -> list[Candle]:
    """Return completed daily bars for the exact configured index/stock, never its proxy ETF."""
    ticker = YAHOO_DAILY_EQUITY_SYMBOLS[symbol]
    encoded = url_quote(ticker, safe="")
    for base in (YAHOO_CHART_URL, _YAHOO_CHART_BACKUP):
        try:
            raw = http_get(f"{base}/{encoded}?range=6mo&interval=1d", 3.5)
            result = ((json.loads(raw).get("chart") or {}).get("result") or [None])[0]
            if not isinstance(result, dict) or (result.get("meta") or {}).get("symbol") != ticker:
                continue
            bars = [bar for bar in parse_yahoo_chart_json(raw, symbol) if bar.known_at <= as_of]
            if len(bars) >= 10:
                return bars
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
            continue
    return []


def fetch_equity_session_bars(
    symbol: str, first_day: date, last_day: date, *, http_get: HttpTextGetter = _default_http_get,
) -> list[Candle]:
    """Exact-symbol range for the opening desk and older equity maturity dates."""
    ticker = YAHOO_DAILY_EQUITY_SYMBOLS.get(symbol) or (symbol if symbol in _STOOQ_SYMBOL_MAP else None)
    if ticker is None or first_day > last_day:
        return []
    first = int(datetime.combine(first_day, time.min, tzinfo=UTC).timestamp())
    end = int(datetime.combine(last_day + timedelta(days=1), time.min, tzinfo=UTC).timestamp())
    for base in (YAHOO_CHART_URL, _YAHOO_CHART_BACKUP):
        try:
            raw = http_get(f"{base}/{url_quote(ticker, safe='')}?period1={first}&period2={end}&interval=1d", 3.5)
            result = ((json.loads(raw).get("chart") or {}).get("result") or [None])[0]
            if not isinstance(result, dict) or (result.get("meta") or {}).get("symbol") != ticker:
                continue
            bars = [bar for bar in parse_yahoo_chart_json(raw, symbol) if first_day <= bar.open_time.date() <= last_day]
            if bars:
                return bars
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
            continue
    return []


def parse_fred_csv(csv_text: str, symbol: str, *, limit: int = 90) -> list[Candle]:
    """Parse FRED public graph CSV (`DATE,VALUE`) into `DAY_1` `Candle` observations."""
    lines = [ln.strip() for ln in csv_text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return []
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol.upper())
    candles: list[Candle] = []
    for ln in lines[1:]:
        parts = ln.split(",")
        if len(parts) < 2:
            continue
        try:
            day_utc = datetime.strptime(parts[0].strip(), "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            continue
        val = _safe_dec(parts[1])
        if val is None:
            continue
        candles.append(
            Candle(
                market=market,
                timeframe=Timeframe.DAY_1,
                open_time=day_utc,
                open=val,
                high=val,
                low=val,
                close=val,
                volume=Decimal("1"),
                available_at=day_utc + Timeframe.DAY_1.duration,
            )
        )
    candles.sort(key=lambda bar: bar.open_time)
    return candles[-limit:]


class UsEquityUnifiedSource:
    """US ETF/Equity free daily source (Stooq primary -> Yahoo backup -> independent fallback)."""

    source_name = "미국 지수·ETF 무료 일봉 (Stooq · Yahoo)"
    kind = DataSourceKind.MARKET_BARS
    theater = MarketTheater.US_EQUITY

    def __init__(
        self,
        *,
        http_get: HttpTextGetter | None = None,
        fallback_provider: Callable[[str, Timeframe], Sequence[Candle]] | None = None,
        timeout: float = 4.0,
    ) -> None:
        self._http_get = http_get or _default_http_get
        self._fallback_provider = fallback_provider
        self._timeout = timeout

    def collect(self, *, symbol: str = "SPY", as_of: datetime | None = None) -> UnifiedSourceResult:
        now_utc = (
            as_of.astimezone(UTC)
            if as_of is not None and as_of.tzinfo
            else (as_of.replace(tzinfo=UTC) if as_of is not None else datetime.now(tz=UTC))
        )
        sym = symbol.strip().upper() or "SPY"
        stooq_sym = _STOOQ_SYMBOL_MAP.get(sym, f"{sym.lower()}.us")

        candles: list[Candle] = []
        used_venue = "stooq"
        try:
            csv_text = self._http_get(f"{STOOQ_URL}?s={stooq_sym}&i=d", self._timeout)
            candles = parse_stooq_daily_csv(csv_text, sym)
        except Exception:
            candles = []

        if len(candles) < 10:
            try:
                used_venue = "yahoo_delayed"
                y_json = self._http_get(
                    f"{YAHOO_CHART_URL}/{sym}?range=3mo&interval=1d",
                    self._timeout,
                )
                candles = parse_yahoo_chart_json(y_json, sym)
            except Exception:
                candles = []

        if len(candles) >= 10:
            records = tuple(
                NormalizedSourceRecord(
                    record_id=f"{sym}:1d:{int(c.open_time.timestamp())}",
                    kind=self.kind,
                    theater=self.theater,
                    symbol_or_topic=sym,
                    source_name=used_venue,
                    observed_at=c.open_time.astimezone(UTC),
                    available_at=c.known_at.astimezone(UTC),
                    payload=c,
                )
                for c in candles
            )
            return UnifiedSourceResult(
                source_name=f"미국 ETF 무료 일봉 ({used_venue})",
                kind=self.kind,
                theater=self.theater,
                status="delayed",
                records=records,
                fetched_at_utc=now_utc,
                warning="무료 일봉(지연) 시세 기준입니다.",
            )

        fb_bars = (
            tuple(self._fallback_provider(sym, Timeframe.DAY_1))
            if self._fallback_provider is not None
            else ()
        )
        records = tuple(
            NormalizedSourceRecord(
                record_id=f"{sym}:1d:fb:{int(c.open_time.timestamp())}",
                kind=self.kind,
                theater=self.theater,
                symbol_or_topic=sym,
                source_name="seed_fallback",
                observed_at=c.open_time.astimezone(UTC),
                available_at=c.known_at.astimezone(UTC),
                payload=c,
            )
            for c in fb_bars
        )
        return UnifiedSourceResult(
            source_name=self.source_name,
            kind=self.kind,
            theater=self.theater,
            status="fallback",
            records=records,
            fetched_at_utc=now_utc,
            warning="미국 무료 시세 연결 지연으로 독립 폴백 기준 시세를 유지했어요.",
        )


class MacroSeriesUnifiedSource:
    """Macro indicator series (FRED public CSV + optional BOK ECOS USD/KRW + fallback)."""

    source_name = "거시 지표 피드 (FRED · ECOS)"
    kind = DataSourceKind.MACRO_INDICATOR
    theater = MarketTheater.MACRO

    def __init__(
        self,
        *,
        http_get: HttpTextGetter | None = None,
        fallback_provider: Callable[[str, Timeframe], Sequence[Candle]] | None = None,
        ecos_api_key: str | None = None,
        timeout: float = 4.0,
    ) -> None:
        self._http_get = http_get or _default_http_get
        self._fallback_provider = fallback_provider
        self._ecos_api_key = ecos_api_key if ecos_api_key is not None else os.environ.get("ECOS_API_KEY", "").strip()
        self._timeout = timeout

    def _try_ecos_usdkrw(self, now_utc: datetime) -> list[Candle]:
        if not self._ecos_api_key:
            return []
        url = ecos_usdkrw_url(self._ecos_api_key, now_utc)
        raw = self._http_get(url, self._timeout)
        rows = ((json.loads(raw).get("StatisticSearch") or {}).get("row")) or []
        market = Market(Exchange.BYBIT, MarketKind.SPOT, "USDKRW")
        out: list[Candle] = []
        for row in rows:
            t_str = str(row.get("TIME") or "").strip()
            val = _safe_dec(row.get("DATA_VALUE"))
            if len(t_str) != 8 or val is None:
                continue
            try:
                day_utc = datetime.strptime(t_str, "%Y%m%d").replace(tzinfo=UTC)
            except ValueError:
                continue
            out.append(
                Candle(
                    market=market,
                    timeframe=Timeframe.DAY_1,
                    open_time=day_utc,
                    open=val,
                    high=val,
                    low=val,
                    close=val,
                    volume=Decimal("1"),
                    available_at=day_utc + Timeframe.DAY_1.duration,
                )
            )
        out.sort(key=lambda c: c.open_time)
        return out

    def collect(
        self, *, symbol: str = "US10Y", as_of: datetime | None = None, lookback_days: int | None = None,
    ) -> UnifiedSourceResult:
        now_utc = (
            as_of.astimezone(UTC)
            if as_of is not None and as_of.tzinfo
            else (as_of.replace(tzinfo=UTC) if as_of is not None else datetime.now(tz=UTC))
        )
        sym = symbol.strip().upper() or "US10Y"
        candles: list[Candle] = []
        venue = "fred"

        if sym == "USDKRW" and self._ecos_api_key:
            try:
                candles = self._try_ecos_usdkrw(now_utc)
                if len(candles) >= 5:
                    venue = "bok_ecos"
            except Exception:
                candles = []

        if len(candles) < 5 and sym in _FRED_SERIES_MAP:
            series_id = _FRED_SERIES_MAP[sym]
            query = f"id={series_id}"
            if lookback_days is not None:
                start = now_utc.date() - timedelta(days=lookback_days)
                query += f"&cosd={start.isoformat()}&coed={now_utc.date().isoformat()}"
            try:
                csv_text = self._http_get(
                    f"{FRED_URL}?{query}",
                    self._timeout,
                )
                candles = parse_fred_csv(csv_text, sym)
                venue = "fred"
            except Exception:
                candles = []

        if len(candles) >= 5:
            records = tuple(
                NormalizedSourceRecord(
                    record_id=f"{sym}:1d:{int(c.open_time.timestamp())}",
                    kind=self.kind,
                    theater=self.theater,
                    symbol_or_topic=sym,
                    source_name=venue,
                    observed_at=c.open_time.astimezone(UTC),
                    available_at=c.known_at.astimezone(UTC),
                    payload=c,
                )
                for c in candles
            )
            return UnifiedSourceResult(
                source_name=f"거시 지표 ({venue.upper()})",
                kind=self.kind,
                theater=self.theater,
                status="ok",
                records=records,
                fetched_at_utc=now_utc,
            )

        fb_bars = (
            tuple(self._fallback_provider(sym, Timeframe.DAY_1))
            if self._fallback_provider is not None
            else ()
        )
        records = tuple(
            NormalizedSourceRecord(
                record_id=f"{sym}:1d:fb:{int(c.open_time.timestamp())}",
                kind=self.kind,
                theater=self.theater,
                symbol_or_topic=sym,
                source_name="seed_fallback",
                observed_at=c.open_time.astimezone(UTC),
                available_at=c.known_at.astimezone(UTC),
                payload=c,
            )
            for c in fb_bars
        )
        return UnifiedSourceResult(
            source_name=self.source_name,
            kind=self.kind,
            theater=self.theater,
            status="fallback",
            records=records,
            fetched_at_utc=now_utc,
            warning="거시 지표 연결 지연으로 독립 폴백 기준 값을 유지했어요.",
        )


def fetch_upbit_btc_krw_price(
    *,
    http_get: HttpTextGetter | None = None,
    timeout: float = 3.0,
) -> Decimal | None:
    """Fetch public Upbit KRW-BTC trade price for Kimchi Premium calculation (returns None on failure)."""
    getter = http_get or _default_http_get
    try:
        raw = getter(f"{UPBIT_URL}?markets=KRW-BTC", timeout)
        arr = json.loads(raw)
        if isinstance(arr, list) and arr:
            return _safe_dec(arr[0].get("trade_price"))
    except Exception:
        return None
    return None
