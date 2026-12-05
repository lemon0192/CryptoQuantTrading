"""Theme desk checks with isolated local data and no external requests."""

import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from urllib.error import HTTPError

from fastapi.testclient import TestClient

from cryptoquanttrading.adapters import theme_sec_bulk
from cryptoquanttrading.adapters.theme_market_data import parse_price
from cryptoquanttrading.adapters.theme_sec_snapshot import disclosed_snapshot
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research.theme_flows import (
    basket,
    classify,
    fund_window,
    measure,
    public_fund_months,
)
from cryptoquanttrading.web.app import create_app

SERIES = "S000012318"
SUBMISSIONS = """ACCESSION_NUMBER\tSUB_TYPE\tFILING_DATE\tREPORT_DATE
0000000002-26-000001\tNPORT-P\t26-FEB-2026\t31-DEC-2025
0000000002-26-000002\tNPORT-P\t27-MAY-2026\t31-MAR-2026
0000000001-26-000001\tNPORT-P/A\t27-MAY-2026\t31-MAR-2026
0000000003-26-000001\tNPORT-P/A\t05-JUN-2026\t31-MAR-2026
"""
FUNDS = f"""ACCESSION_NUMBER\tSERIES_ID\tNET_ASSETS\tSALES_FLOW_MON1\tREDEMPTION_FLOW_MON1\tSALES_FLOW_MON2\tREDEMPTION_FLOW_MON2\tSALES_FLOW_MON3\tREDEMPTION_FLOW_MON3
0000000002-26-000001\t{SERIES}\t100\t2\t2\t2\t2\t2\t2
0000000002-26-000002\t{SERIES}\t400\t20\t10\t20\t10\t20\t10
0000000001-26-000001\t{SERIES}\t800\t9\t7\t8\t7\t6\t10
0000000003-26-000001\t{SERIES}\t\t\t\t\t\t\t
"""


def test_fund_revision_as_of_missing_months_and_period_start_assets(monkeypatch):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("SUBMISSION.tsv", SUBMISSIONS)
        archive.writestr("FUND_REPORTED_INFO.tsv", FUNDS)
        archive.writestr("FUND_REPORTED_HOLDING.tsv", bytes(100_000), compress_type=zipfile.ZIP_STORED)
    raw = buffer.getvalue()
    def get_range(_url, spec):
        first, stop = (len(raw) - 65536, len(raw)) if spec == "-65536" else (0, int(spec.split("-")[-1]) + 1)
        return first, len(raw), raw[first:stop]
    monkeypatch.setattr(theme_sec_bulk, "_range", get_range)
    parsed = theme_sec_bulk.quarter_dataset("2026q3", {SERIES: 1064642})
    records = list(parsed[SERIES].values())
    flow, assets = public_fund_months(records, "2026-05-26")
    assert max(flow) == "2025-12-31"
    flow, assets = public_fund_months(records, "2026-05-27")
    window = fund_window(flow, assets, 3)
    assert [row["net"] for row in window["months"]] == [2, 1, -4]
    assert window["net"] == -1 and window["ratio"] == -1
    assert window["base"]["month"] == "2025-12-31" and window["base"]["assets"] == 100
    assert fund_window(flow, assets, 1)["ratio"] is None
    incomplete = fund_window({day: node for day, node in flow.items() if day != "2026-02-28"}, assets, 3)
    assert incomplete["count"] == 2 and incomplete["net"] is None
    assert max(public_fund_months(records, "2026-06-05")[0]) == "2025-12-31"


def test_checked_snapshot_preserves_accession_and_separates_publication_from_month():
    records = list(disclosed_snapshot()[SERIES].values())
    flow, assets = public_fund_months(records, "2026-11-25")
    total = fund_window(flow, assets, 3)
    assert total["net"] == 294042461.72
    assert total["ratio"] == 4.546
    assert total["end"] == "2026-09-30" and total["published"] == "2026-11-25"
    assert total["months"][-1]["accession"] == "0001410368-26-123753"


def test_official_evidence_and_price_breadth_do_not_imply_inflows():
    proof = {"source": "DART 사업보고서", "date": "2026-03-10", "url": "https://dart.fss.or.kr/"}
    assert classify(["메모리 반도체"], None, None) == []
    assert {row["id"] for row in classify(["메모리 반도체", "이차전지 제조"], None, proof)} == {"semi", "memory", "battery"}
    assert classify([], {"source": "SEC EDGAR", "label": "Other Equipment", "code": "3600"}, None) == []
    days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(22)]
    benchmark = {day: [100 if day != days[-1] else 101, 0] for day in days}
    prices = {day: [200, 1000, 205] for day in days}
    prices[days[-1]] = [204, 2000, 209]
    best = measure(prices, benchmark, "1d")
    quiet = measure({**prices, days[-1]: [200.001, 1000, 205]}, benchmark, "1d")
    assert best["change"] == 2 and best["relative"] == 1
    assert best["close"] == 209 and best["turnover_ratio"] == 2
    assert measure(prices, benchmark, "5y") is None
    assert basket([{"price": best}])["ranked"] is False
    assert basket([{"price": best}, {"price": quiet}])["breadth"] == 100
    flow, assets = public_fund_months(list(disclosed_snapshot()[SERIES].values()), "2026-11-25")
    assert fund_window(flow, assets, 1, end_month="2026-07-31")["net"] < 0 < best["change"]


def test_only_completed_yahoo_sessions_are_counted():
    chart = {"meta": {"symbol": "ABC", "currency": "USD"},
             "timestamp": [datetime(2026, 12, day, 15, tzinfo=UTC).timestamp() for day in (1, 2)],
             "indicators": {"quote": [{"close": [30, 60], "volume": [500, 650]}], "adjclose": [{"adjclose": [29, 60]}]}}
    result = parse_price(chart, "ABC", "US", datetime(2026, 12, 2, 21, 5, tzinfo=UTC))
    assert result["bars"] == {"2026-12-01": [29, 15000, 30]}


def test_theme_api_saves_owner_records_preserves_archives_and_reports_unavailable_refresh(tmp_path, monkeypatch):
    config = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)})
    app = create_app(config=config, allow_test_host=True)
    session = app.state.session.theme_desk
    base = "/api/situation/themes"
    # Exercise the provider error path without live networking.
    def forbidden():
        raise HTTPError("https://www.sec.gov/", 403, "Forbidden", None, None)
    monkeypatch.setattr(theme_sec_bulk, "releases", forbidden)
    session._run("fund", session._refresh_funds, datetime.now(UTC), True)
    with TestClient(app) as client:
        board = client.get(base).json()
        assert board["failed"]["fund"] == 1 and board["funds"][0]["saved_copy"]
        assert client.get(base, params={"region": "kr"}).json()["funds"] == []
        stamp = "2026-12-03T00:00:00+00:00"
        session.store.observe(stamp, board)
        item = client.get(base + "/search", params={"q": "005930"}).json()["items"][0]
        assert item["symbol"] == "005930.KS" and {row["id"] for row in item["themes"]} == {"semi", "memory"}
        assert client.get(base + "/search", params={"q": "AAPL"}).json()["items"][0]["state"] == "review"
        data = {"name": "관찰용 테마", "symbols": [item["symbol"], item["symbol"]], "hidden": False}
        created = client.post(base + "/custom", json=data)
        assert created.status_code == 201 and created.json()["symbols"] == [item["symbol"]]
        key = created.json()["id"]
        edited = client.put(f"{base}/custom/{key}", json={**data, "name": "내 관찰", "hidden": True})
        assert edited.json()["version"] == 2
        result = client.post(f"{base}/{key}/notes", json={"text": "공시 다시 보기", "date": "2026-12-03", "url": "https://example.com"})
        assert result.status_code == 201
        assert client.get(base + "/archive", params={"at": stamp}).json() == board
    with TestClient(create_app(config=config, allow_test_host=True)) as reopened:
        persisted = reopened.get(base).json()
        assert persisted["customs"][0]["hidden"] and persisted["customs"][0]["name"] == "내 관찰"
        assert key not in {row["id"] for row in persisted["rows"]}
        assert reopened.get(f"{base}/{key}/notes").json()["items"][0]["text"] == "공시 다시 보기"
