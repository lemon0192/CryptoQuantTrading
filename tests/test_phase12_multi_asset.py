"""Phase 12 multi-asset foundation tests: instruments, DST/holiday sessions, time sync,
split/dividend adjustments, theater rules, closure-gap zero false-positive, and unified sources.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.adapters.macro.feeds import MacroFeedCollector
from cryptoquanttrading.adapters.sources import MacroFeedUnifiedSource, PublicKlinesUnifiedSource
from cryptoquanttrading.core.markets import (
    CalendarOverride,
    CorporateAction,
    CorporateActionType,
    DataSourceKind,
    MarketSessionState,
    align_cross_market_series,
    apply_corporate_actions,
    bar_turnover,
    common_session_close_anchors,
    ensure_utc,
    evaluate_market_session,
    format_kst,
    get_theater_profile,
    is_closure_gap,
    run_unified_sources,
    session_open_close_utc,
    to_kst,
)
from cryptoquanttrading.core.research.situation_room import (
    analyze_desk2_anomalies,
    compile_president_daily_brief,
    evaluate_data_freshness,
)
from cryptoquanttrading.domain.instruments import (
    AssetClass,
    CalendarCode,
    Currency,
    InstrumentSpec,
    MarketTheater,
    Venue,
    get_instrument_spec,
    list_instruments,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.ui.situation_vm import SituationRoomViewModel


def _bar(
    sym: str,
    open_dt: datetime,
    *,
    tf: Timeframe = Timeframe.DAY_1,
    o: str = "100",
    h: str = "102",
    lo: str = "99",
    c: str = "101",
    v: str = "1000",
    available_dt: datetime | None = None,
    ex: Exchange = Exchange.BYBIT,
) -> Candle:
    avail = available_dt if available_dt is not None else (open_dt + tf.duration)
    return Candle(
        market=Market(ex, MarketKind.SPOT, sym),
        timeframe=tf,
        open_time=open_dt,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(lo),
        close=Decimal(c),
        volume=Decimal(v),
        available_at=avail,
    )


def test_instrument_spec_catalog_and_legacy_market_compatibility() -> None:
    btc = get_instrument_spec("BTCUSDT")
    assert btc.asset_class is AssetClass.CRYPTO
    assert btc.theater is MarketTheater.CRYPTO
    assert btc.currency is Currency.USDT
    assert btc.to_legacy_market() == Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")

    spy = get_instrument_spec("SPY")
    assert spy.asset_class is AssetClass.ETF
    assert spy.theater is MarketTheater.US_EQUITY
    assert spy.venue is Venue.NYSE
    assert spy.calendar_code is CalendarCode.US_EQUITY

    samsung = get_instrument_spec("005930")
    assert samsung.asset_class is AssetClass.EQUITY
    assert samsung.theater is MarketTheater.KR_EQUITY
    assert samsung.currency is Currency.KRW

    assert len(list_instruments(theater=MarketTheater.MACRO)) >= 4
    wrapped = InstrumentSpec.from_legacy_market(Market(Exchange.BINANCE, MarketKind.PERPETUAL, "XRPUSDT"))
    assert wrapped.theater is MarketTheater.CRYPTO
    assert wrapped.venue is Venue.BINANCE

    with pytest.raises(ValidationError):
        get_instrument_spec("INVALID!SYMBOL")


def test_dst_transition_week_open_times_and_early_closes() -> None:
    # 2026 US Spring Forward: Sunday 2026-03-08
    # Friday 2026-03-06 (EST = UTC-5): 09:30 ET == 14:30 UTC
    fri_open, fri_close = session_open_close_utc(CalendarCode.US_EQUITY, date(2026, 3, 6)) or (None, None)
    assert fri_open == datetime(2026, 3, 6, 14, 30, tzinfo=UTC)
    assert fri_close == datetime(2026, 3, 6, 21, 0, tzinfo=UTC)

    # Monday 2026-03-09 (EDT = UTC-4): 09:30 ET == 13:30 UTC
    mon_open, mon_close = session_open_close_utc(CalendarCode.US_EQUITY, date(2026, 3, 9)) or (None, None)
    assert mon_open == datetime(2026, 3, 9, 13, 30, tzinfo=UTC)
    assert mon_close == datetime(2026, 3, 9, 20, 0, tzinfo=UTC)

    # 2026 US Fall Back: Sunday 2026-11-01
    oct30_open, _ = session_open_close_utc(CalendarCode.US_EQUITY, date(2026, 10, 30)) or (None, None)
    nov02_open, _ = session_open_close_utc(CalendarCode.US_EQUITY, date(2026, 11, 2)) or (None, None)
    assert oct30_open == datetime(2026, 10, 30, 13, 30, tzinfo=UTC)
    assert nov02_open == datetime(2026, 11, 2, 14, 30, tzinfo=UTC)

    # Session evaluation across US pre-market, regular, early close (Black Friday 2026-11-27 13:00 ET = 18:00 UTC)
    bf_regular = evaluate_market_session(CalendarCode.US_EQUITY, datetime(2026, 11, 27, 17, 30, tzinfo=UTC))
    bf_after = evaluate_market_session(CalendarCode.US_EQUITY, datetime(2026, 11, 27, 18, 30, tzinfo=UTC))
    assert bf_regular.state is MarketSessionState.REGULAR
    assert bf_after.state is MarketSessionState.AFTER_HOURS
    assert "Thanksgiving" in bf_after.early_close_reason


def test_kr_holidays_and_manual_temporary_holiday_overrides() -> None:
    # 2026-09-25 is Chuseok -> holiday
    chuseok = evaluate_market_session(CalendarCode.KR_EQUITY, datetime(2026, 9, 25, 2, 0, tzinfo=UTC))
    assert chuseok.state is MarketSessionState.HOLIDAY
    assert not chuseok.is_trading_active

    # Manual temporary holiday + CSAT delayed open (10:00 KST = 01:00 UTC)
    temp_day = date(2026, 11, 19)
    override = CalendarOverride(
        extra_holidays={date(2026, 10, 2): "임시공휴일"},
        delayed_opens={temp_day: time(10, 0)},
        early_closes={date(2026, 12, 30): time(14, 30)},
    )
    snap_temp = evaluate_market_session(
        CalendarCode.KR_EQUITY, datetime(2026, 10, 2, 2, 0, tzinfo=UTC), overrides=override
    )
    assert snap_temp.state is MarketSessionState.HOLIDAY
    assert snap_temp.holiday_name == "임시공휴일"

    # At 09:30 KST (00:30 UTC) on delayed open day, market is still PRE_MARKET instead of REGULAR
    snap_csat = evaluate_market_session(
        CalendarCode.KR_EQUITY, datetime(2026, 11, 19, 0, 30, tzinfo=UTC), overrides=override
    )
    assert snap_csat.state is MarketSessionState.PRE_MARKET

    # Manual early close at 14:30 KST (05:30 UTC) -> 15:00 KST (06:00 UTC) is CLOSED (no normal after-hours)
    snap_early = evaluate_market_session(
        CalendarCode.KR_EQUITY, datetime(2026, 12, 30, 6, 0, tzinfo=UTC), overrides=override
    )
    assert snap_early.state is MarketSessionState.CLOSED
    assert "수동 조기 폐장" in snap_early.early_close_reason


def test_time_sync_utc_kst_and_zero_future_leakage() -> None:
    dt_utc = ensure_utc(datetime(2026, 7, 15, 20, 0, tzinfo=UTC))
    assert to_kst(dt_utc).hour == 5
    assert format_kst(dt_utc) == "2026-07-16 05:00 KST"

    anchors = common_session_close_anchors(
        CalendarCode.US_EQUITY,
        [date(2026, 7, 2), date(2026, 7, 3), date(2026, 7, 6)],  # July 3, 2026 is observed holiday!
    )
    assert len(anchors) == 2  # July 3 excluded automatically

    btc_bars = [
        _bar(
            "BTCUSDT",
            datetime(2026, 7, 2, 19, 0, tzinfo=UTC),
            tf=Timeframe.HOUR_1,
            o="89900",
            h="90100",
            lo="89800",
            c="90000",
        ),
        _bar(
            "BTCUSDT",
            datetime(2026, 7, 2, 20, 0, tzinfo=UTC),
            tf=Timeframe.HOUR_1,
            o="90000",
            h="100000",
            lo="89900",
            c="99999",
        ),  # known at 21:00 UTC!
    ]
    spy_bars = [
        _bar(
            "SPY",
            datetime(2026, 7, 2, 19, 45, tzinfo=UTC),
            tf=Timeframe.MINUTE_15,
            o="548",
            h="552",
            lo="547",
            c="550",
            available_dt=datetime(2026, 7, 2, 20, 0, tzinfo=UTC),
        ),
    ]
    aligned = align_cross_market_series(
        {"BTCUSDT": btc_bars, "SPY": spy_bars},
        [datetime(2026, 7, 2, 20, 0, tzinfo=UTC)],
    )
    assert len(aligned) == 1
    # At 20:00 UTC anchor, the 20:00-21:00 BTC bar (known_at 21:00 UTC) MUST NOT leak!
    assert aligned[0].candles_by_symbol["BTCUSDT"].close == Decimal("90000")
    assert aligned[0].candles_by_symbol["SPY"].close == Decimal("550")


def test_corporate_actions_split_dividend_and_as_of_no_lookahead() -> None:
    bars = [
        _bar("SPY", datetime(2026, 6, 1, 0, 0, tzinfo=UTC), o="1000", h="1020", lo="990", c="1000", v="100"),
        _bar("SPY", datetime(2026, 6, 2, 0, 0, tzinfo=UTC), o="100", h="104", lo="99", c="102", v="1000"),
    ]
    split = CorporateAction(
        ex_date=date(2026, 6, 2),
        action_type=CorporateActionType.SPLIT,
        value=Decimal("10"),
        calendar_code=CalendarCode.US_EQUITY,
    )
    # Historical replay as of 2026-06-01 must NOT know about the future 2026-06-02 split
    unadjusted = apply_corporate_actions(bars, [split], as_of=datetime(2026, 6, 1, 20, 0, tzinfo=UTC))
    assert unadjusted[0].close == Decimal("1000")

    # Post-split view adjusts pre-split price /10 and volume *10, preserving turnover!
    adjusted = apply_corporate_actions(bars, [split], as_of=datetime(2026, 6, 3, 20, 0, tzinfo=UTC))
    assert adjusted[0].close == Decimal("100")
    assert adjusted[0].volume == Decimal("1000")
    assert bar_turnover(adjusted[0]) == bar_turnover(bars[0])

    # Cash dividend backward adjustment
    div = CorporateAction(
        ex_date=date(2026, 6, 2),
        action_type=CorporateActionType.DIVIDEND,
        value=Decimal("2"),
        calendar_code=CalendarCode.US_EQUITY,
    )
    div_adj = apply_corporate_actions(adjusted, [div])
    assert div_adj[0].close == Decimal("98")
    assert div_adj[1].close == Decimal("102")


def test_desk2_closure_gap_zero_false_positive_and_crypto_regression_parity() -> None:
    # Build daily bars Mon-Fri + Mon reopen with wide range (price_shock candidate)
    base_dates = [
        datetime(2026, 1, 5, 0, 0, tzinfo=UTC),  # Mon
        datetime(2026, 1, 6, 0, 0, tzinfo=UTC),  # Tue
        datetime(2026, 1, 7, 0, 0, tzinfo=UTC),  # Wed
        datetime(2026, 1, 8, 0, 0, tzinfo=UTC),  # Thu
        datetime(2026, 1, 9, 0, 0, tzinfo=UTC),  # Fri
        datetime(2026, 1, 12, 0, 0, tzinfo=UTC),  # Mon after weekend closure!
    ]
    bars = [
        _bar("SPY", dt, tf=Timeframe.DAY_1, o="500", h="502", lo="499", c="501", v="1000")
        for dt in base_dates[:-1]
    ]
    # Weekend gap bar: normal volume (1.0x), wide range (4.0x average -> normally price_shock!)
    bars.append(
        _bar("SPY", base_dates[-1], tf=Timeframe.DAY_1, o="512", h="520", lo="508", c="518", v="1000")
    )

    assert is_closure_gap(CalendarCode.US_EQUITY, base_dates[-2], base_dates[-1], Timeframe.DAY_1.duration)

    # US equity theater suppresses reopen gap price_shock -> zero false-positive shock alerts
    us_report = analyze_desk2_anomalies(bars, theater=MarketTheater.US_EQUITY)
    assert not any(ev.kind == "price_shock" for ev in us_report.events)

    # Crypto theater (24/7) does NOT suppress price_shock -> parity with Phase 11 behavior
    crypto_report = analyze_desk2_anomalies(bars, theater=MarketTheater.CRYPTO)
    assert any(ev.kind == "price_shock" for ev in crypto_report.events)

    # Freshness closed-session grace for US equity during weekend
    fresh_weekend = evaluate_data_freshness(
        bars,
        timeframe="1d",
        data_origin="LIVE",
        as_of=datetime(2026, 1, 11, 12, 0, tzinfo=UTC),  # Sunday
        theater=MarketTheater.US_EQUITY,
        session_snapshot=evaluate_market_session(
            CalendarCode.US_EQUITY, datetime(2026, 1, 11, 12, 0, tzinfo=UTC)
        ),
    )
    assert fresh_weekend.level == "fresh"
    assert not fresh_weekend.extremes_suppressed

    # Crypto PDB baseline regression check
    crypto_bars = [
        _bar("BTCUSDT", datetime(2026, 1, 1, 0, 0, tzinfo=UTC) + timedelta(hours=i), tf=Timeframe.HOUR_1)
        for i in range(35)
    ]
    pdb = compile_president_daily_brief(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=crypto_bars,
        items=(),
        data_origin="LIVE",
        as_of=datetime(2026, 1, 2, 12, 0, tzinfo=UTC),
        theater=MarketTheater.CRYPTO,
    )
    assert pdb.posture_level in {1, 2, 3, 4, 5}
    assert get_theater_profile(MarketTheater.US_EQUITY).use_turnover_for_flow is True


def test_unified_source_contract_and_vm_theater_payload(tmp_path: Path) -> None:
    sample_bar = _bar("BTCUSDT", datetime(2026, 7, 1, 0, 0, tzinfo=UTC), tf=Timeframe.HOUR_1)

    klines_src = PublicKlinesUnifiedSource(
        fetcher=lambda sym, tf: (_ for _ in ()).throw(RuntimeError("upstream down")),
        fallback_provider=lambda sym, tf: [sample_bar],
    )
    res_bars = klines_src.collect(symbol="BTCUSDT", as_of=datetime(2026, 7, 1, 2, 0, tzinfo=UTC))
    assert res_bars.status == "fallback"
    assert len(res_bars.records) == 1
    assert res_bars.records[0].available_at == sample_bar.known_at

    collector = MacroFeedCollector(http_get=lambda url, t: "<rss><channel></channel></rss>")
    macro_src = MacroFeedUnifiedSource(collector)

    class _ExplodingSource:
        source_name = "broken"
        kind = DataSourceKind.DISCLOSURE
        theater = MarketTheater.KR_EQUITY

        def collect(self, *, symbol: str = "", as_of: datetime | None = None):
            raise ConnectionError("timeout")

    results = run_unified_sources([klines_src, macro_src, _ExplodingSource()])
    assert len(results) == 3
    assert results[2].status == "error"

    vm = SituationRoomViewModel(tmp_path / "p12_vm", allow_live_market=False)
    payload = vm.payload()
    assert payload["live_trading_enabled"] is False
    assert payload["theater"] == "crypto"
    assert payload["session_status"]["state"] == "continuous_24_7"
    assert {t["theater"] for t in payload["theater_sessions"]} == {
        "crypto",
        "us_equity",
        "kr_equity",
        "macro",
    }
