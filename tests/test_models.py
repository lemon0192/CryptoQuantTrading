"""Pure domain models are strictly validated, including point-in-time semantics."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from cryptoquanttrading.domain import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError


@pytest.fixture
def btc() -> Market:
    return Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")


@pytest.fixture
def candle(btc: Market) -> Candle:
    return Candle(
        market=btc,
        timeframe=Timeframe.HOUR_1,
        open_time=datetime(2026, 1, 1, 12, tzinfo=timezone.utc),
        open=Decimal("101"),
        high=Decimal("105"),
        low=Decimal("98"),
        close=Decimal("102"),
        volume=Decimal("0"),
    )


def test_exchange_and_market_kind_are_part_of_identity(btc: Market) -> None:
    future = Market(Exchange.BYBIT, MarketKind.PERPETUAL, "BTCUSDT")
    other_exchange = Market(Exchange.BINANCE, MarketKind.SPOT, "BTCUSDT")
    assert btc != future and btc != other_exchange


@pytest.mark.parametrize("symbol", ["", "btcUSDT", "BTC/USDT", "BTC-USDT", " BTCUSDT"])
def test_invalid_symbol(symbol: str) -> None:
    with pytest.raises(ValidationError, match="symbol"):
        Market(Exchange.BYBIT, MarketKind.SPOT, symbol)


def test_market_enums_are_required() -> None:
    with pytest.raises(ValidationError, match="market.exchange"):
        Market("bybit", MarketKind.SPOT, "BTCUSDT")  # type: ignore[arg-type]


def test_timeframe_duration() -> None:
    assert Timeframe.MINUTE_1.duration == timedelta(minutes=1)
    assert Timeframe.HOUR_4.duration == timedelta(hours=4)
    assert Timeframe.DAY_1.duration == timedelta(days=1)


def test_candle_close_and_known_at(candle: Candle) -> None:
    assert candle.close_time == datetime(2026, 1, 1, 13, tzinfo=timezone.utc)
    assert candle.known_at == candle.close_time


def test_available_at_cannot_be_before_close(candle: Candle, btc: Market) -> None:
    with pytest.raises(ValidationError, match="available_at cannot precede"):
        Candle(btc, Timeframe.HOUR_1, candle.open_time,
               candle.open, candle.high, candle.low, candle.close, candle.volume,
               available_at=candle.open_time)


def test_explicit_delayed_availability(candle: Candle, btc: Market) -> None:
    known = candle.close_time + timedelta(seconds=5)
    delayed = Candle(btc, Timeframe.HOUR_1, candle.open_time,
                     candle.open, candle.high, candle.low, candle.close, candle.volume,
                     available_at=known)
    assert delayed.known_at == known


def test_candle_is_immutable(candle: Candle) -> None:
    with pytest.raises(FrozenInstanceError):
        candle.close = Decimal("999")  # type: ignore[misc]


@pytest.mark.parametrize("field,value", [
    ("open", Decimal("0")), ("open", Decimal("NaN")),
    ("high", Decimal("Infinity")), ("low", Decimal("-1")),
    ("volume", Decimal("-0.1")), ("volume", Decimal("NaN")),
    ("close", 105.5),
])
def test_invalid_price_or_volume(candle: Candle, field: str, value: object) -> None:
    values = {"market": candle.market, "timeframe": candle.timeframe,
              "open_time": candle.open_time, "open": candle.open, "high": candle.high,
              "low": candle.low, "close": candle.close, "volume": candle.volume}
    values[field] = value
    with pytest.raises(ValidationError):
        Candle(**values)  # type: ignore[arg-type]


def test_high_low_consistency(candle: Candle, btc: Market) -> None:
    with pytest.raises(ValidationError, match="high"):
        Candle(btc, Timeframe.HOUR_1, candle.open_time,
               Decimal("100"), Decimal("99"), Decimal("95"), Decimal("100"), Decimal("1"))
    with pytest.raises(ValidationError, match="low"):
        Candle(btc, Timeframe.HOUR_1, candle.open_time,
               Decimal("100"), Decimal("110"), Decimal("102"), Decimal("100"), Decimal("1"))


def test_naive_datetime_rejected(candle: Candle, btc: Market) -> None:
    with pytest.raises(ValidationError, match="UTC"):
        Candle(btc, Timeframe.HOUR_1, datetime(2026, 1, 1, 12),
               candle.open, candle.high, candle.low, candle.close, candle.volume)


def test_non_utc_offset_rejected(candle: Candle, btc: Market) -> None:
    with pytest.raises(ValidationError, match="UTC"):
        Candle(btc, Timeframe.HOUR_1, datetime(2026, 1, 1, 21,
               tzinfo=timezone(timedelta(hours=9))),
               candle.open, candle.high, candle.low, candle.close, candle.volume)


def test_unaligned_open_time_rejected(candle: Candle, btc: Market) -> None:
    with pytest.raises(ValidationError, match="align"):
        Candle(btc, Timeframe.HOUR_1, candle.open_time + timedelta(minutes=30),
               candle.open, candle.high, candle.low, candle.close, candle.volume)
