"""Release checks for the local Phase 16 market desk."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.markets.report_schedule import (
    REPORT_HISTORY,
    ReportSlot,
    report_observation,
    report_slots,
    report_targets,
)
from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.macro import MacroDirection, MacroDomain, MacroIntelItem
from cryptoquanttrading.core.research.market_exercises import run_exercise
from cryptoquanttrading.core.research.situation_room import BriefingWeights
from cryptoquanttrading.domain.instruments import get_instrument_spec
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError, ValidationError
from cryptoquanttrading.storage.phase16_store import Phase16Store
from cryptoquanttrading.ui.phase16 import Phase16
from cryptoquanttrading.ui.scheduled_reports import ScheduledReports, _scheduled_headlines
from cryptoquanttrading.web.app import create_app


def utc(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=UTC)


def bar(symbol, when, price, *, tf=Timeframe.DAY_1, available=None):
    p = Decimal(str(price))
    return Candle(Market(Exchange.BINANCE, MarketKind.SPOT, symbol), tf, when, p, p, p, p,
                  Decimal(10), available_at=available)


def test_reports_use_session_calendar_dst_and_crypto_cutoff():
    shutdown = report_slots(utc("2026-11-26"), utc("2026-11-30"))
    assert [(s.kind, s.scheduled.isoformat()) for s in shutdown] == [
        ("kr_pre", "2026-11-26T23:40:00+00:00"),
        ("us_pre", "2026-11-27T14:00:00+00:00"),
        ("us_post", "2026-11-27T18:45:00+00:00"),
        ("crypto_weekend", "2026-11-28T00:15:00+00:00"),
        ("crypto_weekend", "2026-11-29T00:15:00+00:00"),
        ("kr_pre", "2026-11-29T23:40:00+00:00"),
    ]
    assert report_targets(shutdown[2])[0].current_at == utc("2026-11-27T18:00")
    assert report_targets(shutdown[2])[0].previous_at == utc("2026-11-25T21:00")
    assert report_targets(shutdown[1])[0].current_at == utc("2026-11-25T21:00")
    assert report_targets(shutdown[3])[0].current_at == utc("2026-11-28")
    july = report_slots(utc("2026-07-14T12:00"), utc("2026-07-14T22:00"))
    assert [s.scheduled for s in july] == [utc("2026-07-14T13:00"), utc("2026-07-14T20:45")]
    assert not report_slots(utc("2026-10-04T23:00"), utc("2026-10-05T00:00"))


def test_only_exact_assets_dates_and_known_bars_are_usable():
    slot = ReportSlot("us_post", utc("2026-11-27T18:45"))
    target = report_targets(slot)[0]
    before, current = bar("SPX", utc("2026-11-25"), 100), bar("SPX", utc("2026-11-27"), 102)
    following = bar("SPX", utc("2026-11-30"), 999)
    proxy = bar("SPY", utc("2026-11-27"), 999)
    late = bar("SPX", utc("2026-11-27"), 999, available=utc("2026-11-29"))
    missing = report_observation(target, [before, following, proxy, late], slot.scheduled, "test")
    assert missing["close"] is None and missing["source"] is None
    assert report_observation(target, [current], slot.scheduled, "test")["change_pct"] is None
    exact = report_observation(target, [before, current, following], slot.scheduled, "test")
    assert (exact["close"], exact["change_pct"]) == (102, 2)

    slot = ReportSlot("crypto_weekend", utc("2026-11-28T00:15"))
    target = report_targets(slot)[0]
    old = bar("BTCUSDT", utc("2026-11-27T22:00"), 100, tf=Timeframe.HOUR_1)
    late = bar("BTCUSDT", utc("2026-11-27T23:00"), 115, tf=Timeframe.HOUR_1, available=utc("2026-11-28T00:16"))
    assert report_observation(target, [old, late], slot.scheduled, "test")["close"] is None
    exact = bar("BTCUSDT", utc("2026-11-27T23:00"), 115, tf=Timeframe.HOUR_1)
    assert report_observation(target, [old, exact], slot.scheduled, "test")["change_pct"] == 15


def test_catchup_is_bounded_idempotent_and_recovers_partial_without_losing_data(tmp_path):
    now = utc("2026-12-03T01:00")
    store = Phase16Store(tmp_path)
    state = {"phase": 0}
    us_post = ReportSlot("us_post", utc("2026-12-02T21:45"))

    def equities(symbol: str, first: date, last: date) -> list[Candle]:
        assert first <= date(2026, 12, 1) <= last
        if (state["phase"], symbol) not in {(1, "SPX"), (2, "IXIC")}:
            raise DataSourceError("offline")
        return [bar(symbol, utc("2026-12-01"), 100), bar(symbol, utc("2026-12-02"), 103)]

    reports = ScheduledReports(store, clock=lambda: now, equities=equities, crypto=lambda *_: [])
    assert reports.catch_up() > 0
    assert store.report(us_post.key)["status"] == "unavailable"
    assert reports.catch_up() == 0
    state["phase"] = 1
    now += timedelta(hours=2)
    assert reports.catch_up() > 0
    partial = store.report(us_post.key)
    assert partial["status"] == "partial"
    assert partial["missed"] and partial["created_at"] == now.isoformat()
    state["phase"] = 2
    now += timedelta(hours=2)
    reports.catch_up()
    restored = store.report(us_post.key)
    assert restored["status"] == "ready"
    assert [row["close"] for row in restored["observations"]] == [103, 103]
    assert restored["created_at"] == now.isoformat()
    assert reports.catch_up() == 0
    archive = reports.payload()["reports"]
    assert len({row["id"] for row in archive}) == len(archive)
    assert all(now - REPORT_HISTORY <= datetime.fromisoformat(row["scheduled_at"]) <= now for row in archive)
    assert Phase16Store(tmp_path).report(us_post.key) == restored


def test_on_time_report_and_headline_representatives(tmp_path):
    cutoff = utc("2026-12-02T21:45")
    now = cutoff - timedelta(seconds=10)
    category = LedgerClaimCategory.VERIFIED_FACT

    def article(key, title, when, claim=category):
        return MacroIntelItem(key, MacroDomain.NEWS, claim, MacroDirection.MIXED, Decimal(0),
                              "Wire", title, when, source_url="https://example.com/news")

    title = "Markets await inflation report as dollar rises"
    news = [article("a", title, now), article("b", title + " - Reuters", now - timedelta(minutes=1)),
            article("c", "Not published at this cutoff", cutoff),
            article("d", "Unconfirmed discussion", now, LedgerClaimCategory.UNCONFIRMED_RUMOR)]
    assert [item["title"] for item in _scheduled_headlines(news, cutoff)] == [title]
    report = ScheduledReports(Phase16Store(tmp_path), clock=lambda: now, news=lambda: news, crypto=lambda *_: [],
                              equities=lambda symbol, *_: [bar(symbol, utc("2026-12-01"), 100),
                                                           bar(symbol, utc("2026-12-02"), 103)])
    now = cutoff + timedelta(seconds=10)
    report.catch_up()
    latest = report.payload()["reports"][0]
    assert not latest["missed"] and latest["headlines"][0]["title"] == title
    assert all(not row["headlines"] for row in report.payload()["reports"][1:])


def test_exercise_compares_same_observations_and_does_not_use_examples_or_future_prices(tmp_path):
    now = utc("2026-12-03T05:15")
    symbol = "BTCUSDT"
    close = now.replace(minute=0)
    bars = [bar(symbol, close - timedelta(hours=24-i), 100+i, tf=Timeframe.HOUR_1) for i in range(24)]
    bars.append(bar(symbol, close, 999, tf=Timeframe.HOUR_1))
    inputs = dict(instrument=get_instrument_spec(symbol), timeframe="1h", at=now,
                  candles=bars, intel=[], weights=BriefingWeights())
    result = run_exercise("rates_up", origin="LIVE", **inputs)
    assert result["status"] == "ready" and result["known_at"] == close.isoformat()
    assert result["hypothesis"]["score"] < result["baseline"]["score"]
    assert all(row["baseline"] == row["hypothesis"] for row in result["desks"][:2])
    assert result["desks"][2]["baseline"] != result["desks"][2]["hypothesis"]
    assert result == run_exercise("rates_up", origin="LIVE", **{**inputs, "candles": bars[:-1]})
    unavailable = run_exercise("rates_up", origin="SEED", **inputs)
    assert unavailable["baseline"] is unavailable["hypothesis"] is unavailable["known_at"] is None

    store = Phase16Store(tmp_path)
    service = Phase16(store, SituationGatewayAI(api_key="", api_base=""), clock=lambda: now)
    exercise = service.save_exercise(unavailable)
    debate = service.debate(exercise["id"])["debate"]
    assert debate["mode"] == "rule_engine"
    assert all(debate[key] for key in ("bull_1", "red_1", "bull_2", "red_2", "verdict"))
    assert "수치는 판단하지" in debate["bull_2"]
    assert Phase16Store(tmp_path).exercises()[0]["debate"] == debate


def test_holdings_are_manual_local_and_totals_exclude_old_and_missing_prices(tmp_path):
    now = utc("2026-12-03T05:15")
    failed = set()

    def price(symbol, _now):
        if symbol in failed:
            raise DataSourceError("unavailable")
        val = {"005930": "80000", "QQQ": "500", "BTCUSDT": "100000", "ETHUSDT": "600"}.get(symbol)
        stamp = {"005930": "2026-12-02T06:30", "QQQ": "2026-12-02T21:00",
                 "BTCUSDT": "2026-12-03T05:00", "ETHUSDT": "2026-12-03T01:00"}.get(symbol)
        return {"price": val, "observed_at": utc(stamp).isoformat(), "received_at": now.isoformat(), "source": "test"} if stamp else None

    ai = SituationGatewayAI(api_key="test", api_base="https://example.com", transport=lambda *_: pytest.fail("holdings called AI"))
    store = Phase16Store(tmp_path)
    service = Phase16(store, ai, clock=lambda: now, quote=price)
    for sym, amount in [("005930", "2"), ("QQQ", "3"), ("BTCUSDT", "0.00010000"), ("ETHUSDT", "1"), ("SOLUSDT", "2")]:
        service.set_holding(sym, amount)
    with pytest.raises(ValidationError):
        service.set_holding("SPX", "1")
    with pytest.raises(ValidationError):
        service.set_holding("QQQ", "0")
    marked = service.refresh_holdings()
    assert marked["totals"] == [{"currency": "KRW", "value": 160000}, {"currency": "USD", "value": 1500},
                                {"currency": "USDT", "value": 10}]
    rows = {row["symbol"]: row for row in marked["items"]}
    assert rows["ETHUSDT"]["status"] == "old" and rows["ETHUSDT"]["value"] is None
    assert rows["SOLUSDT"]["status"] == "missing" and rows["SOLUSDT"]["value"] is None
    assert rows["BTCUSDT"]["quantity"] == "0.0001"
    failed.add("QQQ")
    reloaded = Phase16(Phase16Store(tmp_path), ai, clock=lambda: now, quote=price)
    assert reloaded.holdings() == service.holdings()
    assert reloaded.refresh_holdings()["totals"] == marked["totals"]
    assert reloaded.set_holding("QQQ", "1")["totals"][1]["value"] == 500
    assert all(row["currency"] != "USD" for row in reloaded.remove_holding("QQQ")["totals"])


def test_routes_keep_existing_brief_and_ledger_and_request_ai_only_on_click(tmp_path):
    app = create_app(config=AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)}), allow_test_host=True)
    service = app.state.session.phase16
    now = service.clock()
    cutoff = now - timedelta(hours=1)
    report = {"id": "controlled-slot", "kind": "us_post", "label": "미국장 마감 후", "status": "ready", "missed": True,
              "scheduled_at": cutoff.isoformat(), "created_at": now.isoformat(),
              "observations": [{"symbol": "SPX", "close": 100, "change_pct": 1, "observed_at": cutoff.isoformat(), "source": "test"}]}
    service.store.save_report(report)
    outbound = []

    def transport(_url, _headers, body, _timeout):
        outbound.append(json.loads(body))
        raise DataSourceError("unavailable")

    service.ai = SituationGatewayAI(api_key="test", api_base="https://example.com", transport=transport,
                                    daily_limit=1, usage=service.store.ai_usage)
    with TestClient(app) as client:
        before = client.get("/api/situation").json()
        desk = "/api/situation/desk"
        assert client.get(f"{desk}/reports").json()["reports"][0]["id"] == report["id"]
        assert client.put(f"{desk}/holdings/QQQ", json={"quantity": "987.12345678"}).status_code == 200
        assert client.post(f"{desk}/exercises", json={"preset": "bad"}).status_code == 400
        assert client.post(f"{desk}/exercises", json={"preset": "rates_up", "symbol": "mismatch"}).status_code == 400
        res = client.post(f"{desk}/exercises", json={"preset": "rates_up"})
        assert res.status_code == 201 and not outbound
        exercise = res.json()
        assert exercise["baseline"] is None  # Test mode does not use live prices.
        assert client.post(f"{desk}/reports/analysis", json={"slot": report["id"]}).json()["mode"] == "offline_fallback"
        assert len(outbound) == 1 and "987.12345678" not in str(outbound)
        debate = client.post(f"{desk}/exercises/{exercise['id']}/debate").json()["debate"]
        assert debate["mode"] == "budget_fallback" and len(outbound) == 1
        assert client.get(f"{desk}/exercises").json()["items"][0]["debate"] == debate
        after = client.get("/api/situation").json()
        assert before["inspectorate"] == after["inspectorate"]
        assert before["brief"]["scenarios"] == after["brief"]["scenarios"]
        assert client.get("/api/health").json()["live_trading_enabled"] is False


def test_daily_quota_reservations_are_shared_and_atomic_after_reopen(tmp_path):
    stores = [Phase16Store(tmp_path) for _ in range(8)]
    day = "2026-12-03"
    with ThreadPoolExecutor() as workers:
        reserved = list(workers.map(lambda s: s.ai_usage(day, 3), stores))
    assert sorted(val for val in reserved if val is not None) == [1, 2, 3]
    assert Phase16Store(tmp_path).ai_usage(day, None) == 3
    assert Phase16Store(tmp_path).ai_usage("2026-12-04", 3) == 1
