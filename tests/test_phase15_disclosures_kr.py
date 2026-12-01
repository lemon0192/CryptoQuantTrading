from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.adapters.disclosures import (
    fetch_dart_disclosures,
    fetch_sec_edgar_filings,
    parse_dart_list_json,
    parse_sec_submissions_json,
    validate_sec_user_agent,
)
from cryptoquanttrading.adapters.kr_market_sources import (
    KrEquityUnifiedSource,
    parse_kr_investor_flow_json,
)
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.markets.sessions import (
    CalendarCode,
    CalendarOverride,
    MarketSessionState,
    evaluate_market_session,
)
from cryptoquanttrading.core.research.disclosures import (
    DisclosureCategory,
    DisclosureSource,
    KrInvestorFlowSnapshot,
    analyze_kr_supply_demand,
    build_us_to_kr_preopen_brief,
    classify_disclosure,
    disclosure_to_intel_item,
    evaluate_cross_checks_7_to_12,
)
from cryptoquanttrading.core.research.situation_room import (
    ImpactDirection,
    IntelDomain,
    IntelType,
    SituationIntelItem,
    TrustTier,
    analyze_desk1_technical,
    analyze_desk2_anomalies,
    compile_president_daily_brief,
    run_desk5_cross_refinement,
    run_desk6_red_team,
)
from cryptoquanttrading.domain import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.release import audit_codebase_invariants
from cryptoquanttrading.web.app import create_app


def _make_daily_candles(
    symbol: str,
    closes: list[Decimal],
    *,
    opens: list[Decimal] | None = None,
    volumes: list[Decimal] | None = None,
) -> list[Candle]:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol)
    start = datetime(2026, 10, 1, 0, 0, tzinfo=UTC)
    out: list[Candle] = []
    for idx, close_px in enumerate(closes):
        open_t = start + timedelta(days=idx)
        open_px = opens[idx] if opens is not None else close_px
        vol = volumes[idx] if volumes is not None else Decimal("1000")
        hi = max(open_px, close_px) * Decimal("1.005")
        lo = min(open_px, close_px) * Decimal("0.995")
        out.append(
            Candle(
                market=market,
                timeframe=Timeframe.DAY_1,
                open_time=open_t,
                open=open_px,
                high=hi,
                low=lo,
                close=close_px,
                volume=vol,
                available_at=open_t + timedelta(days=1),
            )
        )
    return out


def test_dilution_disclosure_defaults_to_bearish_and_tier1_official() -> None:
    pub = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)
    rec = classify_disclosure(
        disclosure_id="dart-cb-1",
        symbol="005930",
        company_name="테스트기업",
        source=DisclosureSource.DART,
        form_type="주요사항보고서",
        title="제3자배정 유상증자 및 전환사채 발행 결정",
        published_at_utc=pub,
    )
    assert rec.category is DisclosureCategory.DILUTION
    assert rec.is_dilution is True
    assert rec.direction is ImpactDirection.BEARISH
    intel = disclosure_to_intel_item(rec)
    assert intel.trust_tier is TrustTier.TIER1_OFFICIAL
    assert intel.direction is ImpactDirection.BEARISH


def test_sec_edgar_user_agent_parser_and_dart_offline_fallback() -> None:
    with pytest.raises(ValidationError):
        validate_sec_user_agent("NoContactHeader")

    raw_sec = json.dumps(
        {
            "filings": {
                "recent": {
                    "form": ["8-K", "4", "10-Q"],
                    "filingDate": ["2026-11-18", "2026-11-19", "2026-11-20"],
                    "accessionNumber": ["0001-26-0001", "0001-26-0002", "0001-26-0003"],
                    "primaryDocument": ["f8k.htm", "f4.xml", "f10q.htm"],
                    "primaryDocDescription": [
                        "At-the-market secondary offering",
                        "Insider sale disposition",
                        "Quarterly earnings record revenue beat",
                    ],
                }
            }
        }
    )
    parsed_sec = parse_sec_submissions_json(
        raw_sec, symbol="NVDA", company_name="NVIDIA", cik="0001045810"
    )
    assert len(parsed_sec) == 3
    assert parsed_sec[0].is_dilution is True
    assert parsed_sec[1].is_insider_sell is True
    assert parsed_sec[2].category is DisclosureCategory.EARNINGS
    assert parsed_sec[2].direction is ImpactDirection.BULLISH

    fetched, status = fetch_sec_edgar_filings(
        cik="1045810",
        symbol="NVDA",
        company_name="NVIDIA",
        user_agent="CryptoQuantTrading/1.6 dev@example.com",
        http_get=lambda _u, _h, _t: raw_sec,
    )
    assert status == "ok"
    assert len(fetched) == 3

    dart_empty, msg = fetch_dart_disclosures(api_key="")
    assert dart_empty == []
    assert "DART_API_KEY" in msg

    raw_dart = json.dumps(
        {
            "status": "000",
            "list": [
                {
                    "rcept_no": "20261120000123",
                    "corp_name": "삼성전자",
                    "stock_code": "005930",
                    "report_nm": "자기주식 취득 결정",
                    "rcept_dt": "20261120",
                }
            ],
        }
    )
    dart_rows = parse_dart_list_json(raw_dart)
    assert len(dart_rows) == 1
    assert dart_rows[0].category is DisclosureCategory.INSIDER_BUY
    assert dart_rows[0].direction is ImpactDirection.BULLISH


def test_kr_supply_demand_and_yahoo_krx_adapter() -> None:
    snap = parse_kr_investor_flow_json(
        json.dumps(
            {
                "foreign_net_krw_100m": -820,
                "institution_net_krw_100m": 110,
                "retail_net_krw_100m": 690,
                "short_ratio_pct": 6.4,
                "credit_balance_change_pct": 1.2,
            }
        ),
        symbol="005930",
        usdkrw_change_pct=Decimal("0.75"),
    )
    rep = analyze_kr_supply_demand(snap)
    assert rep.fx_foreign_outflow_alert is True
    assert rep.severity == "경계"

    yahoo_sample = json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "timestamp": [1731888000, 1731974400],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [58000, 58300],
                                    "high": [58500, 58900],
                                    "low": [57800, 58100],
                                    "close": [58300, 58700],
                                    "volume": [12000000, 15000000],
                                }
                            ]
                        },
                    }
                ]
            }
        }
    )
    res = KrEquityUnifiedSource(http_get=lambda _u, _t: yahoo_sample).collect(symbol="005930")
    assert len(res.records) == 2
    assert res.status == "delayed"


def test_cross_checks_7_to_12_and_preopen_brief() -> None:
    closes = [Decimal("100")] * 23 + [Decimal("103"), Decimal("99")]
    opens = [Decimal("100")] * 23 + [Decimal("100"), Decimal("105")]  # last bar gap up +4.8% then closed below prev close
    candles = _make_daily_candles("005930", closes, opens=opens)
    d1 = analyze_desk1_technical(candles)
    d2 = analyze_desk2_anomalies(candles)

    pub = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)
    disc_earn = classify_disclosure(
        disclosure_id="e1",
        symbol="005930",
        company_name="삼성전자",
        source=DisclosureSource.DART,
        form_type="잠정실적",
        title="사상 최대 영업이익 호실적 공시",
        published_at_utc=pub,
    )
    disc_sell = classify_disclosure(
        disclosure_id="s1",
        symbol="005930",
        company_name="삼성전자",
        source=DisclosureSource.DART,
        form_type="임원보고",
        title="임원 지분 장내매도 처분",
        published_at_utc=pub,
    )
    disc_dil = classify_disclosure(
        disclosure_id="d1",
        symbol="005930",
        company_name="삼성전자",
        source=DisclosureSource.DART,
        form_type="주요사항",
        title="전환사채 발행 결정",
        published_at_utc=pub,
    )
    bull_intel = SituationIntelItem(
        intel_id="n1",
        item_type=IntelType.MARKET_NEWS,
        domain=IntelDomain.MARKET,
        trust_tier=TrustTier.TIER2_CREDIBLE,
        direction=ImpactDirection.BULLISH,
        impact_score=70,
        speaker_name="시장 보도",
        speaker_role="주요 매체",
        source_name="매체",
        published_at="2026-11-20 06:00 UTC",
        surface_summary="반도체 업황 개선 보도",
        hidden_context="기대감 유입",
    )
    kr_supply = analyze_kr_supply_demand(
        KrInvestorFlowSnapshot(
            symbol="005930",
            as_of_utc=pub,
            foreign_net_krw_100m=Decimal("-400"),
            institution_net_krw_100m=Decimal("100"),
            retail_net_krw_100m=Decimal("300"),
            short_ratio_pct=Decimal("4.0"),
            credit_balance_change_pct=Decimal("0.5"),
        )
    )
    findings = evaluate_cross_checks_7_to_12(
        desk1=d1,
        desk2=d2,
        intel_items=[bull_intel],
        disclosures=[disc_earn, disc_sell, disc_dil],
        candles=candles,
        rate_dollar_headwind=True,
        index_return_pct=Decimal("1.2"),
        kr_supply=kr_supply,
    )
    by_code = {f.code: f for f in findings}
    assert by_code["⑦"].triggered is True  # 실적 괴리
    assert by_code["⑧"].triggered is True  # 갭 방어 실패
    assert by_code["⑨"].triggered is True  # 내부자 매도 + 호재
    assert by_code["⑩"].triggered is True  # 지수만 강한 장
    assert by_code["⑫"].triggered is True  # 희석 공시 충격

    qqq = _make_daily_candles("QQQ", [Decimal("500"), Decimal("508")])
    usdkrw = _make_daily_candles("USDKRW", [Decimal("1390"), Decimal("1402")])
    preopen = build_us_to_kr_preopen_brief(
        qqq_candles=qqq,
        usdkrw_candles=usdkrw,
        rate_dollar_headwind=True,
        kr_supply=kr_supply,
        disclosures=[disc_dil],
        as_of_utc=pub,
    )
    assert preopen.kr_outlook_tone == "bear"
    assert len(preopen.key_watchpoints) >= 2


def test_red_team_five_rules_and_kr_temp_holiday_and_api(tmp_path: Path) -> None:
    closes = [Decimal("100") + Decimal(i) * Decimal("0.8") for i in range(25)]
    candles = _make_daily_candles("005930", closes)
    d1 = analyze_desk1_technical(candles)
    d2 = analyze_desk2_anomalies(candles)
    d5 = run_desk5_cross_refinement(d1, d2, ())
    red = run_desk6_red_team(
        Decimal("30"),
        d1,
        d2,
        d5,
        candles=candles,
        event_is_standby=True,
        is_low_liquidity=True,
        counter_asset_note="원/달러 환율 급등",
    )
    assert red.confidence_cap_pct == 60
    assert {"event_confidence_cap", "priced_in_check", "counter_asset_exposure", "single_source_warning", "low_liquidity_discount"} <= set(
        red.red_team_rules_triggered
    )

    brief = compile_president_daily_brief(
        symbol="005930",
        timeframe="1d",
        candles=candles,
        items=(),
        widen_scenario_dispersion=True,
        is_low_liquidity=True,
        counter_asset_note="달러 강세",
    )
    max_dir_prob = max(
        c.probability_pct for c in brief.scenarios if c.stance in {"bullish", "bearish"}
    )
    assert max_dir_prob <= 60

    # KR temporary holiday override
    temp_hol = date(2026, 11, 25)  # Wednesday
    sess = evaluate_market_session(
        CalendarCode.KR_EQUITY,
        datetime(2026, 11, 25, 2, 0, tzinfo=UTC),  # 11:00 KST
        overrides=CalendarOverride(extra_holidays={temp_hol: "임시공휴일"}),
    )
    assert sess.state is MarketSessionState.HOLIDAY

    # API & zero order path audit
    inv = audit_codebase_invariants()
    assert inv.passed is True, inv.findings

    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "data")})
    app = create_app(config=cfg, allow_test_host=True)
    with TestClient(app) as client:
        resp = client.get("/api/situation")
        assert resp.status_code == 200
        body = resp.json()
        assert body["live_trading_enabled"] is False
        assert "disclosures" in body
        assert "kr_supply" in body
        assert "cross_checks_7_12" in body
        assert "kr_preopen_brief" in body
        assert any(t["theater"] == "kr_equity" for t in body["theater_sessions"])
        overviews = {m["theater"]: m for m in body["market_overviews"]}
        assert set(overviews) == {"kr_equity", "us_equity", "crypto", "macro"}
        kr_syms = [s["symbol"] for s in overviews["kr_equity"]["symbols"]]
        assert kr_syms == ["069500", "005930", "000660"]


def test_audit_currency_formatting_and_rss_noise_filter() -> None:
    from cryptoquanttrading.adapters.macro.feeds import _is_market_relevant_news
    from cryptoquanttrading.core.research.situation_room import format_asset_price

    assert format_asset_price(Decimal("58400"), "005930") == "58,400원"
    assert format_asset_price(Decimal("4.28"), "US10Y", compact=True) == "4.28%"
    assert format_asset_price(Decimal("106.20"), "DXY") == "106.20pt"
    assert format_asset_price(Decimal("88400"), "BTCUSDT", compact=True) == "$88,400"

    assert _is_market_relevant_news("Fed holds interest rate steady amid inflation risks") is True
    assert _is_market_relevant_news("Los Angeles braces for life-threatening storms") is False
    assert _is_market_relevant_news("US judge pauses planned firing squad execution") is False
