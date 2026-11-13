"""Deterministic public-market fixtures; never access a live exchange."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe

UTC = timezone.utc
BASE = datetime(2025, 1, 1, tzinfo=UTC)
MARKET = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
TF = Timeframe.HOUR_1


def candle(i: int = 0, *, price: str = "100.00", market=MARKET, timeframe=TF) -> Candle:
    val = Decimal(price)
    return Candle(
        market, timeframe, BASE + timeframe.duration * i,
        val, val + 1, val - 1, val, Decimal("3.000000001"),
    )


def batch(*candles: Candle) -> KlineBatch:
    first = candles[0].open_time if candles else BASE
    end = candles[-1].close_time if candles else BASE + TF.duration
    payload = {"retCode": 0, "result": {"category": "spot", "symbol": "BTCUSDT", "list": []}}
    return KlineBatch(tuple(candles), (
        RawPage(first, end, end + timedelta(minutes=1),
                "https://api.bybit.com/v5/market/kline?category=spot&symbol=BTCUSDT", payload),
    ))


def bybit_response(*indices: int, bad: bool = False):
    rows = []
    for i in reversed(indices):
        stamp = int((BASE + TF.duration * i).timestamp() * 1000)
        rows.append([str(stamp), "100.00", "101.00", "99.00", "100.00", "3.000000001", "300"])
    if bad:
        rows.append(["invalid", "1", "1", "1", "1", "1"])
    return {"retCode": 0, "result": {"category": "spot", "symbol": "BTCUSDT", "list": rows}}
