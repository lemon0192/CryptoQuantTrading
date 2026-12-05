"""End-to-end API and WebSocket tests for the FastAPI web backend (Phase 1)."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui.catalog_vm import build_sample_candles
from cryptoquanttrading.web import connection_checks
from cryptoquanttrading.web.app import create_app


def _wait_task(client: TestClient, task_id: str, timeout: float = 15.0) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/tasks/{task_id}")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in {"succeeded", "failed", "cancelled"}:
            return data
        time.sleep(0.03)
    raise AssertionError(f"task {task_id} did not finish within {timeout}s")


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "data")})
    app = create_app(config=cfg, allow_test_host=True)
    with TestClient(app) as tc:
        yield tc


def test_connection_diagnostics_redact_credentials_and_never_generate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BAZE_API_BASE", "https://gateway.example.test/private-prefix")
    monkeypatch.setenv("BAZE_API_KEY", "test-baze-key")
    monkeypatch.setenv("ECOS_API_KEY", "test-ecos-key")
    calls: list[tuple[str, dict[str, str]]] = []

    def get(url: str, headers: dict[str, str]) -> str:
        calls.append((url, headers))
        if url.endswith("/models/?type=llm"):
            return '{"data":[{"id":"test-model"}]}'
        if "ecos.bok.or.kr" in url:
            raise HTTPError(url, 403, "test-ecos-key", {}, None)
        return '{"retCode":20001,"retMsg":"no data"}'

    monkeypatch.setattr(connection_checks, "_get_text", get)
    inventory = client.get("/api/settings/connections")
    assert inventory.status_code == 200
    assert not calls
    listed = {entry["id"]: entry for entry in inventory.json()["sources"]}
    assert listed["baze"]["target"] == "https://gateway.example.test/…/chat/completions"
    assert all(value not in inventory.text for value in ("test-baze-key", "test-ecos-key", "private-prefix"))

    route = "/api/settings/connections/check"
    assert client.post(route, json={"source": "https://example.test"}).status_code == 404
    assert not calls
    assert client.post(route, json={"source": "baze"}).json()["status"] == "ok"
    assert calls[0] == ("https://gateway.example.test/private-prefix/models/?type=llm", {"Authorization": "Bearer test-baze-key"})
    denied = client.post(route, json={"source": "ecos"})
    assert denied.json()["status"] == "denied"
    assert "test-ecos-key" not in denied.text
    assert client.post(route, json={"source": "bybit"}).json()["status"] == "no_data"
    monkeypatch.delenv("BAZE_API_KEY")
    assert client.post(route, json={"source": "baze"}).json()["status"] == "unconfigured"
    assert len(calls) == 3


def test_health_app_settings_and_selection(client: TestClient) -> None:
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert h["live_trading_enabled"] is False
    assert h["simulation_only"] is True

    meta = client.get("/api/app").json()
    assert meta["live_trading_enabled"] is False
    assert [t["id"] for t in meta["workspace_tabs"]] == [
        "data_catalog",
        "backtest",
        "charts",
        "research",
        "blind_replay",
        "paper_risk",
    ]

    s = client.put(
        "/api/settings",
        json={"theme_variant": "light", "font_scale": 1.15, "reduce_motion": True},
    )
    assert s.status_code == 200
    assert s.json()["theme_variant"] == "light"
    assert s.json()["font_scale"] == pytest.approx(1.15)
    assert s.json()["reduce_motion"] is True

    bad = client.put("/api/settings", json={"font_scale": 3.0})
    assert bad.status_code == 400
    assert "message" in bad.json()

    sel = client.put(
        "/api/selection",
        json={"selected_snapshot_id": "snap_demo", "active_tab_index": 2},
    )
    assert sel.status_code == 200
    assert sel.json()["selected_snapshot_id"] == "snap_demo"
    assert sel.json()["active_tab"] == "charts"


def test_full_six_tab_flow_through_api(client: TestClient, tmp_path: Path) -> None:
    # 1. Data catalog: sample snapshot + preview
    sample_resp = client.post("/api/catalog/sample-snapshot")
    assert sample_resp.status_code == 202
    sample_task = _wait_task(client, sample_resp.json()["task"]["task_id"])
    assert sample_task["status"] == "succeeded"
    snap_id = sample_task["result"]["snapshot_id"]
    assert snap_id

    snaps = client.get("/api/catalog/snapshots").json()
    assert snaps["selected_snapshot_id"] == snap_id
    assert len(snaps["snapshots"]) == 1

    prev = client.get(f"/api/catalog/snapshots/{snap_id}/preview?limit=5").json()
    assert len(prev["rows"]) == 5

    # 2. Backtest: strategies + validation + 2 runs
    strat_info = client.get("/api/backtest/strategies").json()
    assert len(strat_info["strategies"]) >= 2
    assert len(strat_info["strategy_forms"]) == len(strat_info["strategies"])

    pv = client.post(
        "/api/backtest/parameters-preview",
        json={"strategy_id": "buy_and_hold", "values": {}},
    ).json()
    assert pv["valid"] is True

    bt1 = client.post(
        "/api/backtest/runs",
        json={
            "snapshot_id": snap_id,
            "strategy_id": "buy_and_hold",
            "values": {},
            "max_weight": "1",
            "initial_cash": "10000",
            "fee_bps": "10",
            "slippage_bps": "5",
        },
    )
    assert bt1.status_code == 202
    t1 = _wait_task(client, bt1.json()["task"]["task_id"])
    assert t1["status"] == "succeeded"
    run1_id = t1["result"]["run_id"]

    bt2 = client.post(
        "/api/backtest/runs",
        json={
            "snapshot_id": snap_id,
            "strategy_id": "buy_and_hold",
            "values": {},
            "max_weight": "0.5",
            "initial_cash": "20000",
            "fee_bps": "10",
            "slippage_bps": "5",
        },
    )
    t2 = _wait_task(client, bt2.json()["task"]["task_id"])
    assert t2["status"] == "succeeded"
    run2_id = t2["result"]["run_id"]

    # 3. Charts & comparison
    chart = client.get(f"/api/charts/runs/{run1_id}").json()
    assert chart["run_id"] == run1_id
    assert len(chart["frame"]["candles"]) > 0
    assert len(chart["frame"]["equity_points"]) > 0

    cmp_data = client.get(f"/api/charts/comparison?run_ids={run1_id},{run2_id}").json()
    assert len(cmp_data["rows"]) == 2
    assert any("initial capital" in w for w in cmp_data["warnings"])

    # 4. AI Research: archive + fact/rumor evidence + scenario + revision + export
    arch = client.post(
        "/api/research/experiments",
        json={"run_id": run1_id, "experiment_name": "웹전환검증"},
    )
    assert arch.status_code == 202
    arch_task = _wait_task(client, arch.json()["task"]["task_id"])
    assert arch_task["status"] == "succeeded"
    assert len(client.get("/api/research/experiments").json()["experiments"]) == 1

    ev1 = client.post(
        "/api/research/evidence",
        json={"summary": "현물 거래대금 증가 확인", "source_name": "공시", "is_fact": True},
    )
    assert ev1.status_code == 200
    ev2 = client.post(
        "/api/research/evidence",
        json={"summary": "미확인 루머 확산", "source_name": "커뮤니티", "is_fact": False},
    )
    assert ev2.status_code == 200
    ev_data = ev2.json()
    assert len(ev_data["fact_evidence"]) == 1
    assert len(ev_data["rumor_evidence"]) == 1

    scen = client.post(
        "/api/research/scenarios",
        json={"forecast_id": "fc_web_01", "trend_direction": "bullish"},
    )
    assert scen.status_code == 202
    scen_task = _wait_task(client, scen.json()["task"]["task_id"])
    assert scen_task["status"] == "succeeded"
    assert len(scen_task["result"]["scenario_rows"]) == 3

    rev = client.post(
        "/api/research/forecasts/active/revisions",
        json={"reason": "보수적 관망 유지", "decision_kind": "WAIT", "weight_text": "0"},
    )
    assert rev.status_code == 200
    assert len(rev.json()["revision_rows"]) >= 2

    exp = client.post("/api/research/exports", json={"run_id": run1_id, "prefix": "web_test"})
    assert exp.status_code == 202
    exp_task = _wait_task(client, exp.json()["task"]["task_id"])
    assert exp_task["status"] == "succeeded"
    files = exp_task["result"]["last_export_files"]
    assert files
    first_file = next(iter(files.values()))
    dl = client.get(first_file["download_url"])
    assert dl.status_code == 200

    # Path traversal rejected
    assert client.get("/api/research/exports/..%2Fsecret.txt").status_code in {400, 404}

    # 5. Blind replay: strict causal cutoff + lock before reveal
    started = client.post(
        "/api/blind/sessions",
        json={"snapshot_id": snap_id, "initial_bars": 4, "blind_mode": True},
    )
    assert started.status_code == 200
    bdata = started.json()
    assert len(bdata["chart_frame"]["candles"]) == 4
    assert bdata["chart_frame"]["blind_cutoff_applied"] is True
    visible_ms = [c["open_ms"] for c in bdata["chart_frame"]["candles"]]
    # Serialized response must not contain timestamps beyond the 4th bar
    raw_json = json.dumps(bdata)
    assert str(visible_ms[-1] + 3600_000) not in raw_json

    blocked_reveal = client.post("/api/blind/reveal")
    assert blocked_reveal.status_code == 409

    locked = client.post(
        "/api/blind/predictions",
        json={
            "forecast_id": "blind_01",
            "up_prob": "0.5",
            "down_prob": "0.3",
            "flat_prob": "0.2",
            "invalidation": "직전 저점 이탈",
            "rationale": "초기 상승 추세",
        },
    )
    assert locked.status_code == 200
    revealed = client.post("/api/blind/reveal")
    assert revealed.status_code == 200
    assert len(revealed.json()["chart_frame"]["candles"]) == 5

    # 6. Paper & safety monitor: create BTCUSDT 1h snapshot for paper stepping
    data_dir = tmp_path / "data"
    cat = SQLiteCatalog(data_dir)
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    candles = build_sample_candles(market, Timeframe.HOUR_1, 60)
    t0, t1 = candles[0].open_time, candles[-1].open_time + Timeframe.HOUR_1.duration
    page = RawPage(t0, t1, t1, "offline://test", {"retCode": 0, "result": {"list": []}})
    cat.save_batch(market, Timeframe.HOUR_1, KlineBatch(tuple(candles), (page,)))
    btc_snap, _ = create_snapshot(cat, market, Timeframe.HOUR_1, t0, t1)

    pstate = client.get("/api/paper/state").json()
    assert pstate["live_order_controls_present"] is False
    assert pstate["wallet"]["live_trading_enabled"] is False

    client.put("/api/paper/mode", json={"mode": "rule_only"})
    client.post("/api/paper/emergency-stop", json={"reason": "테스트 비상 정지"})
    step_blocked = client.post(
        "/api/paper/step",
        json={"snapshot_id": str(btc_snap["id"]), "max_steps": 1},
    )
    assert step_blocked.status_code == 202
    blocked_res = _wait_task(client, step_blocked.json()["task"]["task_id"])
    assert blocked_res["status"] == "succeeded"
    assert blocked_res["result"]["state"]["emergency_stop_active"] is True

    client.post("/api/paper/emergency-stop/clear", json={"operator_id": "risk_owner"})
    step_ok = client.post(
        "/api/paper/step",
        json={"snapshot_id": str(btc_snap["id"]), "max_steps": 1},
    )
    ok_res = _wait_task(client, step_ok.json()["task"]["task_id"])
    assert ok_res["status"] == "succeeded"
    assert len(ok_res["result"]["state"]["decision_history"]) >= 1

    # Timestamp sanity
    assert datetime.now(UTC).year >= 2025


def test_websocket_receives_task_events_and_cancels(tmp_path: Path) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "ws_data")})
    app = create_app(config=cfg, allow_test_host=True)
    with TestClient(app) as tc:
        with tc.websocket_connect("/api/ws/tasks") as ws:
            snap = ws.receive_json()
            assert snap["type"] == "snapshot"

            resp = tc.post("/api/catalog/sample-snapshot")
            assert resp.status_code == 202
            tid = resp.json()["task"]["task_id"]

            seen_types: list[str] = []
            while True:
                msg = ws.receive_json()
                if msg.get("task", {}).get("task_id") == tid:
                    seen_types.append(msg["type"])
                    if msg["type"] == "finished":
                        assert msg["task"]["status"] == "succeeded"
                        break
            assert "finished" in seen_types

        # Cooperative cancellation of a slow task
        session = app.state.session
        gate_started = __import__("threading").Event()

        def _slow(token, report):
            gate_started.set()
            for idx in range(50):
                token.raise_if_cancelled()
                report(idx, 50, "처리 중")
                time.sleep(0.02)
            return {}

        rec = session.tasks.submit("느린 테스트 작업", "test_slow", _slow)
        gate_started.wait(timeout=2.0)
        cancel_resp = tc.post(f"/api/tasks/{rec.task_id}/cancel")
        assert cancel_resp.status_code == 200
        done = _wait_task(tc, rec.task_id)
        assert done["status"] == "cancelled"
