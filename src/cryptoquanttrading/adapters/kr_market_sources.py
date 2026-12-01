"""Phase 15 Korea equity read-only market & investor-flow adapter.

Uses public Yahoo Finance KRX tickers (`005930.KS`, `000660.KS`, `069500.KS`) or
KRX/public data JSON payloads, strictly adhering to `UnifiedDataSource` contract.
Zero order/account execution paths.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

from cryptoquanttrading.adapters.us_macro_sources import parse_yahoo_chart_json
from cryptoquanttrading.core.markets.feed_contract import (
    DataSourceKind,
    NormalizedSourceRecord,
    UnifiedSourceResult,
)
from cryptoquanttrading.core.research.disclosures import KrInvestorFlowSnapshot
from cryptoquanttrading.domain.instruments import MarketTheater

_KR_YAHOO_TICKERS: dict[str, str] = {
    "005930": "005930.KS",
    "000660": "000660.KS",
    "069500": "069500.KS",
}


def _default_get(url: str, timeout: float = 6.0) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 CryptoQuantTrading/1.6", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_kr_investor_flow_json(
    raw_json: str,
    *,
    symbol: str,
    usdkrw_change_pct: Decimal = Decimal("0"),
) -> KrInvestorFlowSnapshot:
    """Parse KRX/public JSON investor-flow summary into `KrInvestorFlowSnapshot`."""
    data = json.loads(raw_json)
    as_of_raw = str(data.get("as_of_utc", "")).strip()
    if as_of_raw:
        as_of = datetime.fromisoformat(as_of_raw.replace("Z", "+00:00")).astimezone(UTC)
    else:
        as_of = datetime.now(tz=UTC)
    return KrInvestorFlowSnapshot(
        symbol=symbol.strip().upper(),
        as_of_utc=as_of,
        foreign_net_krw_100m=Decimal(str(data.get("foreign_net_krw_100m", "0"))),
        institution_net_krw_100m=Decimal(str(data.get("institution_net_krw_100m", "0"))),
        retail_net_krw_100m=Decimal(str(data.get("retail_net_krw_100m", "0"))),
        short_ratio_pct=Decimal(str(data.get("short_ratio_pct", "0"))),
        credit_balance_change_pct=Decimal(str(data.get("credit_balance_change_pct", "0"))),
        usdkrw_change_pct=usdkrw_change_pct,
        is_example=bool(data.get("is_example", False)),
    )


def build_seed_kr_investor_flow(
    symbol: str,
    *,
    usdkrw_change_pct: Decimal = Decimal("0"),
    as_of_utc: datetime | None = None,
) -> KrInvestorFlowSnapshot:
    """Deterministic read-only KR supply snapshot when external KRX API is unavailable."""
    ref = as_of_utc.astimezone(UTC) if as_of_utc and as_of_utc.tzinfo else (as_of_utc or datetime.now(tz=UTC))
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    return KrInvestorFlowSnapshot(
        symbol=symbol.strip().upper(),
        as_of_utc=ref,
        foreign_net_krw_100m=Decimal("180"),
        institution_net_krw_100m=Decimal("120"),
        retail_net_krw_100m=Decimal("-240"),
        short_ratio_pct=Decimal("3.2"),
        credit_balance_change_pct=Decimal("0.3"),
        usdkrw_change_pct=usdkrw_change_pct,
        is_example=True,
    )


class KrEquityUnifiedSource:
    """Read-only Korea equity OHLCV source implementing `UnifiedDataSource`."""

    source_name = "KRX 무료 일봉(지연)"
    kind = DataSourceKind.MARKET_BARS
    theater = MarketTheater.KR_EQUITY

    def __init__(self, http_get: Callable[[str, float], str] | None = None, *, timeout: float = 6.0) -> None:
        self._http_get = http_get or _default_get
        self._timeout = timeout

    def collect(
        self, *, symbol: str = "005930", as_of: datetime | None = None, limit: int = 90
    ) -> UnifiedSourceResult:
        clean = symbol.strip().upper()
        now_utc = (
            as_of.astimezone(UTC)
            if as_of is not None and as_of.tzinfo
            else (as_of.replace(tzinfo=UTC) if as_of is not None else datetime.now(tz=UTC))
        )
        ticker = _KR_YAHOO_TICKERS.get(clean)
        if not ticker:
            return UnifiedSourceResult(
                source_name=self.source_name,
                kind=self.kind,
                theater=self.theater,
                status="error",
                records=(),
                fetched_at_utc=now_utc,
                warning=f"지원하지 않는 한국 종목 코드: {clean}",
            )
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=6mo&interval=1d"
        try:
            raw = self._http_get(url, self._timeout)
            candles = parse_yahoo_chart_json(raw, clean, limit=limit)
            if candles:
                records = tuple(
                    NormalizedSourceRecord(
                        record_id=f"kr-{clean}-{int(c.open_time.timestamp())}",
                        kind=self.kind,
                        theater=self.theater,
                        symbol_or_topic=clean,
                        source_name=self.source_name,
                        observed_at=c.open_time.astimezone(UTC),
                        available_at=c.available_at.astimezone(UTC),
                        payload=c,
                    )
                    for c in candles
                )
                return UnifiedSourceResult(
                    source_name=self.source_name,
                    kind=self.kind,
                    theater=self.theater,
                    status="delayed",
                    records=records,
                    fetched_at_utc=now_utc,
                    warning=f"{ticker} 일봉 {len(candles)}건 수집 완료 (지연 시세)",
                )
        except (OSError, urllib.error.URLError, ValueError, json.JSONDecodeError) as exc:
            return UnifiedSourceResult(
                source_name=self.source_name,
                kind=self.kind,
                theater=self.theater,
                status="fallback",
                records=(),
                fetched_at_utc=now_utc,
                warning=f"KRX 외부 시세 지연으로 폴백 전환: {type(exc).__name__}",
            )
        return UnifiedSourceResult(
            source_name=self.source_name,
            kind=self.kind,
            theater=self.theater,
            status="fallback",
            records=(),
            fetched_at_utc=now_utc,
            warning="KRX 시세 응답이 비어 있어 내장 폴백을 사용합니다.",
        )
