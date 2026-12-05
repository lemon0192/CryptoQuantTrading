"""Phase 13 tests: US/Macro sources, event calendar 48h standby, Desk 2 equity gaps &
same-session volume, cross-market checks (#11, #13, Kimchi Premium), and VM/API integration.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.us_macro_sources import (
    MacroSeriesUnifiedSource,
    UsEquityUnifiedSource,
    fetch_upbit_btc_krw_price,
    fetch_yahoo_daily_equity,
    parse_fred_csv,
    parse_stooq_daily_csv,
    parse_yahoo_chart_json,
)
from cryptoquanttrading.core.markets.events import (
    EventCategory,
    EventImpact,
    ScheduledMarketEvent,
    evaluate_event_standby,
)
from cryptoquanttrading.core.research.cross_market import (
    analyze_btc_nasdaq_coupling,
    analyze_rate_dollar_headwind,
    build_cross_market_report,
    compute_kimchi_premium,
)
from cryptoquanttrading.core.research.situation_room import (
    analyze_desk2_anomalies,
    compile_president_daily_brief,
)
from cryptoquanttrading.domain.instruments import MarketTheater
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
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
) -> Candle:
    return Candle(
        market=Market(Exchange.BYBIT, MarketKind.SPOT, sym),
        timeframe=tf,
        open_time=open_dt,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(lo),
        close=Decimal(c),
        volume=Decimal(v),
        available_at=open_dt + tf.duration,
    )


def test_event_calendar_48h_standby_and_scenario_dispersion() -> None:
    fomc_ev = ScheduledMarketEvent(
        event_id="fomc_test",
        category=EventCategory.FOMC,
        title_ko="미 연준 FOMC 금리 결정",
        impact=EventImpact.CRITICAL,
        scheduled_utc=datetime(2026, 6, 17, 18, 0, tzinfo=UTC),
        description_ko="기준금리 결정",
    )
    # 24h before -> standby active + dispersion widened
    standby = evaluate_event_standby(
        datetime(2026, 6, 16, 18, 0, tzinfo=UTC),
        events=[fomc_ev],
    )
    assert standby.is_standby is True
    assert standby.widen_scenario_dispersion is True
    assert "FOMC" in standby.standby_label

    # 72h before -> standby inactive
    calm = evaluate_event_standby(
        datetime(2026, 6, 14, 18, 0, tzinfo=UTC),
        events=[fomc_ev],
    )
    assert calm.is_standby is False
    assert calm.widen_scenario_dispersion is False

    # Scenario dispersion widening reduces extreme directional dominance
    bull_bars = [
        _bar(
            "BTCUSDT",
            datetime(2026, 6, 1, 0, 0, tzinfo=UTC) + timedelta(hours=i),
            tf=Timeframe.HOUR_1,
            o=str(80000 + i * 250),
            h=str(80300 + i * 250),
            lo=str(79900 + i * 250),
            c=str(80250 + i * 250),
            v="300",
        )
        for i in range(40)
    ]
    normal_pdb = compile_president_daily_brief(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=bull_bars,
        items=(),
        widen_scenario_dispersion=False,
    )
    widened_pdb = compile_president_daily_brief(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=bull_bars,
        items=(),
        widen_scenario_dispersion=True,
    )
    assert widened_pdb.up_prob_pct <= 48
    assert widened_pdb.down_prob_pct >= normal_pdb.down_prob_pct


def test_cross_market_coupling_headwind_and_kimchi_premium() -> None:
    base = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    btc_bars = []
    qqq_bars = []
    for i in range(12):
        dt = base + timedelta(days=i)
        btc_px = Decimal("80000") + Decimal(i * 400)
        qqq_px = Decimal("500") + Decimal(i * 2)
        if i == 11:
            # Sharp divergence on last bar: BTC +3%, QQQ -2% -> Cross-Check #13 breakdown!
            btc_px = btc_bars[-1].close * Decimal("1.03")
            qqq_px = qqq_bars[-1].close * Decimal("0.98")
        btc_bars.append(_bar("BTCUSDT", dt, o=str(btc_px), h=str(btc_px), lo=str(btc_px), c=str(btc_px)))
        qqq_bars.append(_bar("QQQ", dt, o=str(qqq_px), h=str(qqq_px), lo=str(qqq_px), c=str(qqq_px)))

    coupling = analyze_btc_nasdaq_coupling(btc_bars, qqq_bars, as_of_utc=base + timedelta(days=15))
    assert coupling.breakdown_detected is True
    assert "동조 붕괴" in coupling.regime_label

    # Cross-Check #11: US10Y +10bp and DXY +0.5% simultaneously -> headwind
    y_bars = [
        _bar("US10Y", base, o="4.20", h="4.20", lo="4.20", c="4.20"),
        _bar("US10Y", base + timedelta(days=1), o="4.30", h="4.30", lo="4.30", c="4.30"),
    ]
    d_bars = [
        _bar("DXY", base, o="105.0", h="105.0", lo="105.0", c="105.0"),
        _bar("DXY", base + timedelta(days=1), o="105.6", h="105.6", lo="105.6", c="105.6"),
    ]
    hw = analyze_rate_dollar_headwind(y_bars, d_bars, as_of_utc=base + timedelta(days=3))
    assert hw.headwind_active is True
    assert "역풍" in hw.status_label

    # Kimchi Premium
    kp_hot = compute_kimchi_premium(Decimal("128000000"), Decimal("88000"), Decimal("1400"))
    assert kp_hot.premium_pct is not None and kp_hot.premium_pct > Decimal("3.0")
    assert kp_hot.tone == "warn"

    report = build_cross_market_report(
        btc_candles=btc_bars,
        qqq_candles=qqq_bars,
        us10y_candles=y_bars,
        dxy_candles=d_bars,
        btc_krw_price=Decimal("123200000"),
        btc_usd_price=Decimal("88000"),
        usdkrw_rate=Decimal("1400"),
        as_of_utc=base + timedelta(days=15),
    )
    assert len(report.vip_agendas) == 3


def test_desk2_equity_gap_fill_and_same_session_volume() -> None:
    base = datetime(2026, 4, 6, 0, 0, tzinfo=UTC)
    bars = [
        _bar("SPY", base + timedelta(days=i), o="500", h="502", lo="499", c="500", v="1000")
        for i in range(6)
    ]
    # Gap down -2% (open 490 vs prev close 500), then rally to fill gap (high 501 >= 500, close 498 > 490)
    bars.append(
        _bar("SPY", base + timedelta(days=6), o="490", h="501", lo="489", c="498", v="1000")
    )
    rep_fill = analyze_desk2_anomalies(bars, theater=MarketTheater.US_EQUITY)
    assert any(ev.kind == "equity_gap_fill_success" for ev in rep_fill.events)

    # Intraday same-session comparison: pre-market has 100 vol, regular open has 500 vol consistently
    # Comparing latest regular bar (500 vol) against prior regular bars (500 vol) -> vol_mult == 1.0 (no false spike!)
    intraday: list[Candle] = []
    for day in range(4):
        d_utc = datetime(2026, 4, 6 + day, 0, 0, tzinfo=UTC)
        # Pre-market 12:00 UTC (08:00 EDT): low volume
        intraday.append(_bar("SPY", d_utc + timedelta(hours=12), tf=Timeframe.MINUTE_15, v="100"))
        intraday.append(_bar("SPY", d_utc + timedelta(hours=12, minutes=15), tf=Timeframe.MINUTE_15, v="100"))
        # Regular session 14:00 UTC (10:00 EDT): normal high regular volume
        intraday.append(_bar("SPY", d_utc + timedelta(hours=14), tf=Timeframe.MINUTE_15, v="500"))
        intraday.append(_bar("SPY", d_utc + timedelta(hours=14, minutes=15), tf=Timeframe.MINUTE_15, v="500"))
    rep_intra = analyze_desk2_anomalies(intraday, theater=MarketTheater.US_EQUITY)
    assert rep_intra.latest_volume_multiple == Decimal("1")


def test_us_macro_sources_stooq_yahoo_fred_and_independent_fallback() -> None:
    stooq_csv = "Date,Open,High,Low,Close,Volume\n" + "\n".join(
        f"2026-05-{i + 1:02d},500,505,498,503,1000000" for i in range(12)
    )
    parsed_stooq = parse_stooq_daily_csv(stooq_csv, "SPY")
    assert len(parsed_stooq) == 12

    # Yahoo fallback when Stooq fails
    yahoo_json = (
        '{"chart":{"result":[{"timestamp":['
        + ",".join(str(int(datetime(2026, 5, i + 1, 14, 0, tzinfo=UTC).timestamp())) for i in range(12))
        + '],"indicators":{"quote":[{"open":['
        + ",".join(["500"] * 12)
        + '],"high":['
        + ",".join(["505"] * 12)
        + '],"low":['
        + ",".join(["498"] * 12)
        + '],"close":['
        + ",".join(["503"] * 12)
        + '],"volume":['
        + ",".join(["1000000"] * 12)
        + "]}]}}]}}"
    )
    assert len(parse_yahoo_chart_json(yahoo_json, "SPY")) == 12

    def _http_stooq_down(url: str, _t: float) -> str:
        if "stooq" in url:
            raise ConnectionError("stooq blocked")
        return yahoo_json

    us_src = UsEquityUnifiedSource(http_get=_http_stooq_down)
    res_us = us_src.collect(symbol="SPY")
    assert res_us.status == "delayed"
    assert len(res_us.records) == 12

    # FRED CSV
    fred_csv = "DATE,DGS10\n" + "\n".join(f"2026-05-{i + 1:02d},4.25" for i in range(8))
    assert len(parse_fred_csv(fred_csv, "US10Y")) == 8
    macro_src = MacroSeriesUnifiedSource(http_get=lambda u, t: fred_csv)
    res_macro = macro_src.collect(symbol="US10Y")
    assert res_macro.status == "ok"
    assert len(res_macro.records) == 8

    # Upbit BTC/KRW
    px = fetch_upbit_btc_krw_price(http_get=lambda u, t: '[{"trade_price": 125000000}]')
    assert px == Decimal("125000000")
    assert fetch_upbit_btc_krw_price(http_get=lambda u, t: (_ for _ in ()).throw(RuntimeError("down"))) is None


def test_vm_supports_us_and_macro_symbols_with_cross_market_payload(tmp_path: Path) -> None:
    vm = SituationRoomViewModel(tmp_path / "p13_vm", allow_live_market=False)
    payload = vm.set_context("QQQ", "1d")
    assert payload["symbol"] == "QQQ"
    assert payload["theater"] == "us_equity"
    assert {row["theater"] for row in payload["theater_sessions"]} == {"crypto", "us_equity", "kr_equity", "macro"}
    assert "event_standby" in payload
    assert len(payload["cross_market"]["vip_agendas"]) == 3
    assert payload["live_trading_enabled"] is False


def test_yahoo_daily_index_requires_exact_ticker_and_excludes_open_bar() -> None:
    base = datetime(2026, 6, 1, tzinfo=UTC)
    ts = [int((base + timedelta(days=i, hours=13)).timestamp()) for i in range(11)]
    quote = {name: [500 + i for i in range(11)] for name in ("open", "high", "low", "close")}
    urls = []

    def get(url: str, _timeout: float) -> str:
        urls.append(url)
        ticker = "QQQ" if len(urls) == 1 else "^NDX"
        return json.dumps({"chart": {"result": [{"meta": {"symbol": ticker}, "timestamp": ts, "indicators": {"quote": [quote]}}]}})

    bars = fetch_yahoo_daily_equity("NDX", as_of=base + timedelta(days=10, hours=18), http_get=get)
    assert len(urls) == 2 and all(url.endswith("/%5ENDX?range=6mo&interval=1d") for url in urls)
    assert len(bars) == 10
    assert all(bar.market.symbol == "NDX" for bar in bars)
    assert bars[-1].open_time == base + timedelta(days=9)
    assert bars[-1].close == Decimal("509")
    assert bars[-1].volume == 0
