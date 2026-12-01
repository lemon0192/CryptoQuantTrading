"""Phase 12 Theater rule profiles separating asset-specific heuristics while sharing 6 Desks.

Pure domain module (`core/`): zero network, DB, or UI imports.
"""

from __future__ import annotations

from dataclasses import dataclass

from cryptoquanttrading.domain.instruments import Currency, MarketTheater


@dataclass(frozen=True, slots=True)
class TheaterRuleProfile:
    """Rule parameterization per market theater (Crypto, US Equity, KR Equity, Macro)."""

    theater: MarketTheater
    label_ko: str
    default_currency: Currency
    use_turnover_for_flow: bool
    ignore_closure_reopen_shock: bool
    allow_closed_session_grace: bool
    fresh_cutoff_minutes: dict[str, int]
    aging_cutoff_minutes: dict[str, int]


THEATER_PROFILES: dict[MarketTheater, TheaterRuleProfile] = {
    MarketTheater.CRYPTO: TheaterRuleProfile(
        theater=MarketTheater.CRYPTO,
        label_ko="코인 전구",
        default_currency=Currency.USDT,
        use_turnover_for_flow=False,
        ignore_closure_reopen_shock=False,
        allow_closed_session_grace=False,
        fresh_cutoff_minutes={"15m": 95, "1h": 95, "4h": 300, "1d": 1560},
        aging_cutoff_minutes={"15m": 360, "1h": 360, "4h": 720, "1d": 2880},
    ),
    MarketTheater.US_EQUITY: TheaterRuleProfile(
        theater=MarketTheater.US_EQUITY,
        label_ko="미국 주식·ETF 전구",
        default_currency=Currency.USD,
        use_turnover_for_flow=True,
        ignore_closure_reopen_shock=True,
        allow_closed_session_grace=True,
        fresh_cutoff_minutes={"15m": 95, "1h": 120, "4h": 420, "1d": 2880},
        aging_cutoff_minutes={"15m": 720, "1h": 1440, "4h": 2880, "1d": 5760},
    ),
    MarketTheater.KR_EQUITY: TheaterRuleProfile(
        theater=MarketTheater.KR_EQUITY,
        label_ko="한국 주식 전구",
        default_currency=Currency.KRW,
        use_turnover_for_flow=True,
        ignore_closure_reopen_shock=True,
        allow_closed_session_grace=True,
        fresh_cutoff_minutes={"15m": 95, "1h": 120, "4h": 420, "1d": 2880},
        aging_cutoff_minutes={"15m": 720, "1h": 1440, "4h": 2880, "1d": 5760},
    ),
    MarketTheater.MACRO: TheaterRuleProfile(
        theater=MarketTheater.MACRO,
        label_ko="거시 지표 전구",
        default_currency=Currency.PTS,
        use_turnover_for_flow=False,
        ignore_closure_reopen_shock=True,
        allow_closed_session_grace=True,
        fresh_cutoff_minutes={"15m": 360, "1h": 720, "4h": 1440, "1d": 4320},
        aging_cutoff_minutes={"15m": 1440, "1h": 2880, "4h": 4320, "1d": 10080},
    ),
}


def get_theater_profile(theater: MarketTheater) -> TheaterRuleProfile:
    return THEATER_PROFILES[theater]
