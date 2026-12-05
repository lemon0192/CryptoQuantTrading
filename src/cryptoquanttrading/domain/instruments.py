"""Phase 12 multi-asset instrument metadata, venues, calendars, and theater taxonomy.

Preserves full compatibility with the legacy `Market(Exchange, MarketKind, symbol)` contract
while providing unified metadata for crypto, US equities/ETFs, Korean equities, and macro indices.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.domain.models import Exchange, Market, MarketKind
from cryptoquanttrading.errors import ValidationError

_INSTRUMENT_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9._-]{2,32}$")


class AssetClass(StrEnum):
    CRYPTO = "crypto"
    EQUITY = "equity"
    ETF = "etf"
    INDEX = "index"
    RATE = "rate"
    FX = "fx"


class Venue(StrEnum):
    BYBIT = "bybit"
    BINANCE = "binance"
    NASDAQ = "nasdaq"
    NYSE = "nyse"
    KRX = "krx"
    CBOE = "cboe"
    ICE = "ice"
    FRED = "fred"
    ECOS = "ecos"


class Currency(StrEnum):
    USDT = "USDT"
    USD = "USD"
    KRW = "KRW"
    PTS = "PTS"
    PCT = "PCT"


class CalendarCode(StrEnum):
    CRYPTO_24_7 = "CRYPTO_24_7"
    US_EQUITY = "US_EQUITY"
    KR_EQUITY = "KR_EQUITY"
    MACRO_DAILY = "MACRO_DAILY"


class MarketTheater(StrEnum):
    CRYPTO = "crypto"
    US_EQUITY = "us_equity"
    KR_EQUITY = "kr_equity"
    MACRO = "macro"


THEATER_LABELS_KO: dict[MarketTheater, str] = {
    MarketTheater.CRYPTO: "코인 전구",
    MarketTheater.US_EQUITY: "미국 주식·ETF 전구",
    MarketTheater.KR_EQUITY: "한국 주식 전구",
    MarketTheater.MACRO: "거시 지표 전구",
}

ASSET_CLASS_LABELS_KO: dict[AssetClass, str] = {
    AssetClass.CRYPTO: "암호화폐",
    AssetClass.EQUITY: "주식",
    AssetClass.ETF: "ETF",
    AssetClass.INDEX: "지수",
    AssetClass.RATE: "금리",
    AssetClass.FX: "환율",
}


@dataclass(frozen=True, slots=True)
class InstrumentSpec:
    """Normalized multi-asset instrument specification (read-only analysis & tick/lot precision)."""

    symbol: str
    display_name_ko: str
    asset_class: AssetClass
    theater: MarketTheater
    venue: Venue
    currency: Currency
    calendar_code: CalendarCode
    tick_size: Decimal
    lot_size: Decimal
    legacy_exchange: Exchange | None = None
    legacy_kind: MarketKind | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not _INSTRUMENT_SYMBOL_PATTERN.fullmatch(self.symbol):
            raise ValidationError(f"invalid instrument symbol: {self.symbol!r}")
        if not isinstance(self.tick_size, Decimal) or not self.tick_size.is_finite() or self.tick_size <= 0:
            raise ValidationError("tick_size must be a positive finite Decimal")
        if not isinstance(self.lot_size, Decimal) or not self.lot_size.is_finite() or self.lot_size <= 0:
            raise ValidationError("lot_size must be a positive finite Decimal")

    @property
    def theater_label(self) -> str:
        return THEATER_LABELS_KO.get(self.theater, self.theater.value)

    @property
    def asset_class_label(self) -> str:
        return ASSET_CLASS_LABELS_KO.get(self.asset_class, self.asset_class.value)

    def to_legacy_market(self) -> Market:
        """Convert to legacy `Market` for Candle storage/query compatibility."""
        ex = self.legacy_exchange if self.legacy_exchange is not None else Exchange.BYBIT
        kind = self.legacy_kind if self.legacy_kind is not None else MarketKind.SPOT
        clean_sym = re.sub(r"[^A-Z0-9]", "", self.symbol.upper())
        return Market(exchange=ex, kind=kind, symbol=clean_sym)

    @classmethod
    def from_legacy_market(
        cls,
        market: Market,
        *,
        display_name_ko: str | None = None,
    ) -> InstrumentSpec:
        """Wrap an existing legacy `Market` into an `InstrumentSpec` without losing metadata."""
        existing = BUILTIN_INSTRUMENTS.get(market.symbol)
        if existing is not None:
            return existing
        venue = Venue.BYBIT if market.exchange is Exchange.BYBIT else Venue.BINANCE
        return cls(
            symbol=market.symbol,
            display_name_ko=display_name_ko or market.symbol,
            asset_class=AssetClass.CRYPTO,
            theater=MarketTheater.CRYPTO,
            venue=venue,
            currency=Currency.USDT,
            calendar_code=CalendarCode.CRYPTO_24_7,
            tick_size=Decimal("0.01"),
            lot_size=Decimal("0.0001"),
            legacy_exchange=market.exchange,
            legacy_kind=market.kind,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "display_name_ko": self.display_name_ko,
            "asset_class": self.asset_class.value,
            "asset_class_label": self.asset_class_label,
            "theater": self.theater.value,
            "theater_label": self.theater_label,
            "venue": self.venue.value,
            "currency": self.currency.value,
            "calendar_code": self.calendar_code.value,
            "tick_size": str(self.tick_size),
            "lot_size": str(self.lot_size),
        }


def _index(symbol: str, label: str, theater: MarketTheater, venue: Venue, calendar: CalendarCode) -> InstrumentSpec:
    return InstrumentSpec(symbol, label, AssetClass.INDEX, theater, venue, Currency.PTS, calendar, Decimal("0.01"), Decimal("1"))


BUILTIN_INSTRUMENTS: dict[str, InstrumentSpec] = {
    # Crypto Theater
    "BTCUSDT": InstrumentSpec(
        symbol="BTCUSDT",
        display_name_ko="비트코인",
        asset_class=AssetClass.CRYPTO,
        theater=MarketTheater.CRYPTO,
        venue=Venue.BYBIT,
        currency=Currency.USDT,
        calendar_code=CalendarCode.CRYPTO_24_7,
        tick_size=Decimal("0.1"),
        lot_size=Decimal("0.00001"),
        legacy_exchange=Exchange.BYBIT,
        legacy_kind=MarketKind.SPOT,
    ),
    "ETHUSDT": InstrumentSpec(
        symbol="ETHUSDT",
        display_name_ko="이더리움",
        asset_class=AssetClass.CRYPTO,
        theater=MarketTheater.CRYPTO,
        venue=Venue.BYBIT,
        currency=Currency.USDT,
        calendar_code=CalendarCode.CRYPTO_24_7,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("0.0001"),
        legacy_exchange=Exchange.BYBIT,
        legacy_kind=MarketKind.SPOT,
    ),
    "SOLUSDT": InstrumentSpec(
        symbol="SOLUSDT",
        display_name_ko="솔라나",
        asset_class=AssetClass.CRYPTO,
        theater=MarketTheater.CRYPTO,
        venue=Venue.BYBIT,
        currency=Currency.USDT,
        calendar_code=CalendarCode.CRYPTO_24_7,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("0.001"),
        legacy_exchange=Exchange.BYBIT,
        legacy_kind=MarketKind.SPOT,
    ),
    # US Equity / ETF Theater (Foundation for Phase 13)
    "IXIC": _index("IXIC", "나스닥 종합지수", MarketTheater.US_EQUITY, Venue.NASDAQ, CalendarCode.US_EQUITY),
    "NDX": _index("NDX", "나스닥 100 지수", MarketTheater.US_EQUITY, Venue.NASDAQ, CalendarCode.US_EQUITY),
    "SPX": _index("SPX", "S&P 500 지수", MarketTheater.US_EQUITY, Venue.NYSE, CalendarCode.US_EQUITY),
    "SPY": InstrumentSpec(
        symbol="SPY",
        display_name_ko="S&P 500 ETF (SPY)",
        asset_class=AssetClass.ETF,
        theater=MarketTheater.US_EQUITY,
        venue=Venue.NYSE,
        currency=Currency.USD,
        calendar_code=CalendarCode.US_EQUITY,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    ),
    "QQQ": InstrumentSpec(
        symbol="QQQ",
        display_name_ko="나스닥 100 ETF (QQQ)",
        asset_class=AssetClass.ETF,
        theater=MarketTheater.US_EQUITY,
        venue=Venue.NASDAQ,
        currency=Currency.USD,
        calendar_code=CalendarCode.US_EQUITY,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    ),
    "SOXX": InstrumentSpec(
        symbol="SOXX",
        display_name_ko="미국 반도체 ETF (SOXX)",
        asset_class=AssetClass.ETF,
        theater=MarketTheater.US_EQUITY,
        venue=Venue.NASDAQ,
        currency=Currency.USD,
        calendar_code=CalendarCode.US_EQUITY,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    ),
    "IBIT": InstrumentSpec(
        symbol="IBIT",
        display_name_ko="블랙록 BTC 현물 ETF (IBIT)",
        asset_class=AssetClass.ETF,
        theater=MarketTheater.US_EQUITY,
        venue=Venue.NASDAQ,
        currency=Currency.USD,
        calendar_code=CalendarCode.US_EQUITY,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    ),
    # Macro Theater (Foundation for Phase 13)
    "DXY": InstrumentSpec(
        symbol="DXY",
        display_name_ko="달러 인덱스 (DXY)",
        asset_class=AssetClass.INDEX,
        theater=MarketTheater.MACRO,
        venue=Venue.ICE,
        currency=Currency.PTS,
        calendar_code=CalendarCode.MACRO_DAILY,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    ),
    "US10Y": InstrumentSpec(
        symbol="US10Y",
        display_name_ko="미국채 10년물 금리",
        asset_class=AssetClass.RATE,
        theater=MarketTheater.MACRO,
        venue=Venue.FRED,
        currency=Currency.PCT,
        calendar_code=CalendarCode.MACRO_DAILY,
        tick_size=Decimal("0.001"),
        lot_size=Decimal("1"),
    ),
    "US2Y": InstrumentSpec(
        symbol="US2Y",
        display_name_ko="미국채 2년물 금리",
        asset_class=AssetClass.RATE,
        theater=MarketTheater.MACRO,
        venue=Venue.FRED,
        currency=Currency.PCT,
        calendar_code=CalendarCode.MACRO_DAILY,
        tick_size=Decimal("0.001"),
        lot_size=Decimal("1"),
    ),
    "VIX": InstrumentSpec(
        symbol="VIX",
        display_name_ko="미국 변동성 지수 (VIX)",
        asset_class=AssetClass.INDEX,
        theater=MarketTheater.MACRO,
        venue=Venue.CBOE,
        currency=Currency.PTS,
        calendar_code=CalendarCode.US_EQUITY,
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    ),
    "USDKRW": InstrumentSpec(
        symbol="USDKRW",
        display_name_ko="원/달러 환율",
        asset_class=AssetClass.FX,
        theater=MarketTheater.MACRO,
        venue=Venue.ECOS,
        currency=Currency.KRW,
        calendar_code=CalendarCode.MACRO_DAILY,
        tick_size=Decimal("0.1"),
        lot_size=Decimal("1"),
    ),
    # Korea Equity Theater
    "KOSPI": _index("KOSPI", "코스피", MarketTheater.KR_EQUITY, Venue.KRX, CalendarCode.KR_EQUITY),
    "KOSDAQ": _index("KOSDAQ", "코스닥", MarketTheater.KR_EQUITY, Venue.KRX, CalendarCode.KR_EQUITY),
    "005930": InstrumentSpec(
        symbol="005930",
        display_name_ko="삼성전자",
        asset_class=AssetClass.EQUITY,
        theater=MarketTheater.KR_EQUITY,
        venue=Venue.KRX,
        currency=Currency.KRW,
        calendar_code=CalendarCode.KR_EQUITY,
        tick_size=Decimal("100"),
        lot_size=Decimal("1"),
    ),
    "000660": InstrumentSpec(
        symbol="000660",
        display_name_ko="SK하이닉스",
        asset_class=AssetClass.EQUITY,
        theater=MarketTheater.KR_EQUITY,
        venue=Venue.KRX,
        currency=Currency.KRW,
        calendar_code=CalendarCode.KR_EQUITY,
        tick_size=Decimal("500"),
        lot_size=Decimal("1"),
    ),
    "069500": InstrumentSpec(
        symbol="069500",
        display_name_ko="KODEX 200",
        asset_class=AssetClass.ETF,
        theater=MarketTheater.KR_EQUITY,
        venue=Venue.KRX,
        currency=Currency.KRW,
        calendar_code=CalendarCode.KR_EQUITY,
        tick_size=Decimal("5"),
        lot_size=Decimal("1"),
    ),
}


def get_instrument_spec(symbol: str) -> InstrumentSpec:
    """Resolve an `InstrumentSpec` by symbol or raise `ValidationError`."""
    clean = symbol.strip().upper()
    if clean in BUILTIN_INSTRUMENTS:
        return BUILTIN_INSTRUMENTS[clean]
    raise ValidationError(f"등록되지 않은 관제 종목이에요: {symbol}")


def list_instruments(*, theater: MarketTheater | None = None) -> tuple[InstrumentSpec, ...]:
    """Return registered instruments, optionally filtered by `MarketTheater`."""
    items = BUILTIN_INSTRUMENTS.values()
    if theater is not None:
        return tuple(it for it in items if it.theater is theater)
    return tuple(items)
