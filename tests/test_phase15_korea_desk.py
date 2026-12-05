"""Opening desk release checks with a controlled clock and provider failures."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.adapters.korea_disclosures import parse_company_rss
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.markets.korea_opening import (
    opening_quote,
    opening_reference,
    prior_us_closes,
)
from cryptoquanttrading.core.markets.sessions import CalendarOverride
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError
from cryptoquanttrading.storage.situation_store import SituationRoomStore
from cryptoquanttrading.ui.korea_desk import KoreaOpeningDesk
from cryptoquanttrading.web.app import create_app


def _rss(*items):
    return ("<rss><channel><title>DART : (유가)삼성전자의 공시</title>" + "".join(
        f"<item><title>(유가)삼성전자 - {title}</title><pubDate>{published}</pubDate>"
        f"<link>https://{host}/api/link.jsp?rcpNo={receipt}</link></item>"
        for title, receipt, published, host in items
    ) + "</channel></rss>").encode()


def _bar(symbol, day, price):
    stamp = datetime.fromisoformat(day).replace(tzinfo=UTC)
    val = Decimal(price)
    return Candle(Market(Exchange.BYBIT, MarketKind.SPOT, symbol), Timeframe.DAY_1, stamp, val, val, val, val, Decimal(1))


def test_dart_deduplicates_marks_corrections_and_distinguishes_bad_responses():
    as_of = datetime(2026, 12, 3, tzinfo=UTC)
    host = "dart.fss.or.kr"
    stamp = "Wed, 02 Dec 2026 07:53:00 GMT"
    original = ("전환사채권발행결정", "20261202000438", stamp, host)
    correction = ("[기재정정]유상증자결정", "20261202000439", stamp, host)
    cancellation = ("유상증자결정 철회", "20261202000440", stamp, host)
    future = ("자기주식취득결정", "20261203000440", "Thu, 03 Dec 2026 09:53:00 GMT", host)
    ignored = ("임원주요주주특정증권등소유상황보고서", "20261202000441", stamp, host)
    rows = parse_company_rss(_rss(original, original, correction, cancellation, future, ignored), "005930", as_of=as_of)
    assert [(row["correction"], row["dilution_risk"]) for row in rows] == [(False, True), (True, True), (False, False)]
    assert rows[0]["url"] == f"https://{host}/dsaf001/main.do?rcpNo=20261202000438"
    assert rows[0]["published_at"] == "2026-12-02T07:53:00+00:00"
    assert parse_company_rss(_rss(ignored), "005930", as_of=as_of) == []
    for malformed, symbol in [
        (_rss(original), "000660"), (b"<html>bad gateway</html>", "005930"),
        (_rss((original[0], original[1], stamp, "elsewhere.invalid")), "005930"),
    ]:
        with pytest.raises(DataSourceError):
            parse_company_rss(malformed, symbol, as_of=as_of)


def test_opening_calendar_requires_latest_completed_us_session_and_timely_macro():
    before = datetime(2026, 11, 27, 17, 59, tzinfo=UTC)  # Black Friday 13:00 ET early close.
    assert prior_us_closes(before)[0] == date(2026, 11, 25)
    assert prior_us_closes(before + timedelta(minutes=31))[0] == date(2026, 11, 27)
    after = datetime(2026, 12, 3, 2, tzinfo=UTC)
    assert opening_reference(after) == (date(2026, 12, 3), after.replace(hour=0), "reference")
    assert opening_reference(datetime(2026, 10, 5, 2, tzinfo=UTC))[2] == "closed"
    assert opening_reference(datetime(2026, 12, 5, 2, tzinfo=UTC))[2] == "closed"
    assert opening_quote("SPX", [_bar("SPX", "2026-12-01", 100)], after, equity=True) is None
    assert opening_quote("US10Y", [_bar("US10Y", "2026-11-20", 2)], after, equity=False) is None
    summary = opening_quote("US10Y", [_bar("US10Y", "2026-12-01", 2), _bar("US10Y", "2026-12-02", "2.1"),
                                       _bar("US10Y", "2026-12-03", 3)], after, equity=False)
    assert summary is not None and summary["change"] == 10 and summary["observation_date"] == "2026-12-02"


def test_opening_and_disclosures_routes_preserve_success_across_partial_and_total_failure(tmp_path):
    app = create_app(config=AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)}), allow_test_host=True)
    now = datetime(2026, 12, 3, 0, 10, tzinfo=UTC)
    offline = set()

    def filings(symbol, as_of):
        if symbol in offline:
            raise DataSourceError("offline")
        if symbol == "000660":
            return []
        return parse_company_rss(_rss(
            ("자기주식취득결정", "20261202000438", "Wed, 02 Dec 2026 07:53:00 GMT", "dart.fss.or.kr"),
            ("자기주식처분결정", "20261203000441", "Thu, 03 Dec 2026 00:05:00 GMT", "dart.fss.or.kr"),
        ), symbol, as_of=as_of)

    def quotes(symbol, cutoff):
        if symbol in offline:
            raise DataSourceError("offline")
        if symbol in {"SPX", "IXIC"}:
            return [_bar(symbol, d.isoformat(), 120) for d in prior_us_closes(cutoff)], "Yahoo Finance"
        return [_bar(symbol, "2026-12-01", 10)], "FRED"

    session = app.state.session

    def new_desk():
        session.situation_vm.korea_desk = KoreaOpeningDesk(
            SituationRoomStore(tmp_path), clock=lambda: now, filings=filings, quotes=quotes,
            overrides=CalendarOverride(extra_holidays={date(2026, 12, 4): "휴장 테스트"}),
        )

    new_desk()
    prefix = "/api/situation/korea"
    with TestClient(app) as client:
        assert client.get(f"{prefix}/disclosures?symbol=NOPE").status_code == 400
        offline.add("000660")
        assert client.get(f"{prefix}/disclosures?symbol=000660").json()["status"] == "error"
        offline.clear()
        now += timedelta(minutes=1)
        assert client.get(f"{prefix}/disclosures?symbol=000660&refresh=true").json()["status"] == "empty"
        first = client.get(f"{prefix}/opening").json()
        assert first["market"] == "reference" and first["status"] == "ready"
        assert first["received_at"] != first["cutoff"]
        assert [row["status"] for row in first["quotes"]] == ["delayed"] * 4
        assert [row["receipt"] for row in first["disclosures"]] == ["20261202000438"]
        now += timedelta(days=1)
        offline.update(("SPX", "005930", "000660"))
        new_desk()  # Simulate reopening the app with the same local records.
        saved = client.get(f"{prefix}/disclosures?symbol=005930&refresh=true").json()
        assert saved["status"] == "saved" and len(saved["items"]) == 2
        assert client.get(f"{prefix}/disclosures?symbol=000660&refresh=true").json()["status"] == "saved"
        partial = client.get(f"{prefix}/opening?refresh=true").json()
        assert partial["status"] == "ready" and partial["market"] == "closed"
        assert partial["quotes"][0] == {"symbol": "SPX", "status": "missing"}
        assert partial["saved_report"]["received_at"] == first["received_at"]
        offline.update(("IXIC", "USDKRW", "US10Y"))
        now += timedelta(minutes=1)
        stale = client.get(f"{prefix}/opening?refresh=true").json()
        assert stale["status"] == "saved" and stale["received_at"] is None
        assert stale["saved_report"]["date"] == first["date"]
