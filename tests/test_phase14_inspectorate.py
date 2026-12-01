from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research.inspectorate import (
    build_immutable_forecast_record,
    build_monthly_inspectorate_report,
    grade_due_forecast,
)
from cryptoquanttrading.core.research.situation_room import (
    analyze_desk1_technical,
    analyze_desk2_anomalies,
    run_desk5_cross_refinement,
    run_desk6_red_team,
)
from cryptoquanttrading.domain import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.storage.situation_store import SituationRoomStore
from cryptoquanttrading.ui.situation_vm import SituationRoomViewModel
from cryptoquanttrading.web.app import create_app


def _make_candles(
    start_utc: datetime,
    count: int,
    *,
    start_price: Decimal = Decimal("100"),
    step: Decimal = Decimal("0.5"),
) -> list[Candle]:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    rows: list[Candle] = []
    for idx in range(count):
        open_time = start_utc + timedelta(hours=idx)
        close_time = open_time + timedelta(hours=1)
        px = start_price + step * Decimal(idx)
        rows.append(
            Candle(
                market=market,
                timeframe=Timeframe.HOUR_1,
                open_time=open_time,
                open=px,
                high=px + Decimal("0.5"),
                low=px - Decimal("0.5"),
                close=px + Decimal("0.2"),
                volume=Decimal("1000"),
                available_at=close_time,
            )
        )
    return rows


def test_immutable_forecast_digest_and_tamper_detection() -> None:
    issued = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    rec = build_immutable_forecast_record(
        forecast_id="fc-1",
        symbol="BTCUSDT",
        timeframe="1h",
        theater="crypto",
        pattern_code="CONFIRMED_BULL",
        issued_at_utc=issued,
        anchor_close=Decimal("100"),
        up_prob_pct=60,
        flat_prob_pct=25,
        down_prob_pct=15,
        desk1_score=Decimal("20"),
        desk2_score=Decimal("15"),
        desk3_score=Decimal("18"),
        desk4_score=Decimal("10"),
        weights_chart=30,
        weights_anomaly=25,
        weights_official=25,
        weights_intel=20,
        posture_level=4,
        invalidation_price=Decimal("95"),
        horizon_bars=24,
        vip_stance="up",
    )
    assert rec.verify_integrity() is True
    assert rec.predicted_top() == "up"

    tampered = replace(rec, up_prob_pct=70)
    assert tampered.verify_integrity() is False

    with pytest.raises(ValidationError):
        build_immutable_forecast_record(
            forecast_id="fc-bad",
            symbol="BTCUSDT",
            timeframe="1h",
            theater="crypto",
            pattern_code="CONFIRMED_BULL",
            issued_at_utc=issued,
            anchor_close=Decimal("100"),
            up_prob_pct=50,
            flat_prob_pct=25,
            down_prob_pct=15,
            desk1_score=Decimal("0"),
            desk2_score=Decimal("0"),
            desk3_score=Decimal("0"),
            desk4_score=Decimal("0"),
            weights_chart=25,
            weights_anomaly=25,
            weights_official=25,
            weights_intel=25,
            posture_level=3,
            invalidation_price=Decimal("95"),
        )


def test_grade_due_forecast_anti_lookahead_and_brier() -> None:
    issued = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    rec = build_immutable_forecast_record(
        forecast_id="fc-grade-1",
        symbol="BTCUSDT",
        timeframe="1h",
        theater="crypto",
        pattern_code="CONFIRMED_BULL",
        issued_at_utc=issued,
        anchor_close=Decimal("100"),
        up_prob_pct=70,
        flat_prob_pct=20,
        down_prob_pct=10,
        desk1_score=Decimal("25"),
        desk2_score=Decimal("20"),
        desk3_score=Decimal("15"),
        desk4_score=Decimal("5"),
        weights_chart=30,
        weights_anomaly=25,
        weights_official=25,
        weights_intel=20,
        posture_level=4,
        invalidation_price=Decimal("95"),
        horizon_bars=24,
        vip_stance="up",
    )
    # Pre-expiry returns None
    candles = _make_candles(issued - timedelta(hours=5), 40, start_price=Decimal("98"), step=Decimal("0.6"))
    assert grade_due_forecast(rec, candles, as_of_utc=issued + timedelta(hours=12)) is None

    # Post-expiry grades strictly on post-issue, pre-expiry candles
    grading = grade_due_forecast(rec, candles, as_of_utc=issued + timedelta(hours=30))
    assert grading is not None
    assert grading.realized_outcome == "up"
    assert grading.is_hit is True
    assert grading.vip_hit is True
    assert Decimal("0") <= grading.brier_score < Decimal("0.2")


def test_sqlite_append_only_triggers_and_restart_grading(tmp_path: Path) -> None:
    store = SituationRoomStore(tmp_path)
    db_path = store.db_path
    issued = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    rec = build_immutable_forecast_record(
        forecast_id="fc-restart-1",
        symbol="BTCUSDT",
        timeframe="1h",
        theater="crypto",
        pattern_code="CONFIRMED_BULL",
        issued_at_utc=issued,
        anchor_close=Decimal("100"),
        up_prob_pct=65,
        flat_prob_pct=25,
        down_prob_pct=10,
        desk1_score=Decimal("20"),
        desk2_score=Decimal("15"),
        desk3_score=Decimal("15"),
        desk4_score=Decimal("10"),
        weights_chart=30,
        weights_anomaly=25,
        weights_official=25,
        weights_intel=20,
        posture_level=4,
        invalidation_price=Decimal("95"),
        horizon_bars=24,
        vip_stance="up",
    )
    assert store.append_inspectorate_forecast(rec) is True
    # Duplicate id is ignored cleanly
    assert store.append_inspectorate_forecast(rec) is False

    # SQLite triggers must block UPDATE and DELETE on append-only tables
    with sqlite3.connect(db_path) as conn:
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            conn.execute(
                "UPDATE inspectorate_forecasts SET up_prob_pct = 99 WHERE forecast_id = ?",
                ("fc-restart-1",),
            )
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            conn.execute(
                "DELETE FROM inspectorate_forecasts WHERE forecast_id = ?",
                ("fc-restart-1",),
            )

    # Re-open store via fresh ViewModel (simulating app restart) and grade expired forecast
    vm = SituationRoomViewModel(tmp_path, allow_live_market=False)
    post_candles = _make_candles(issued, 30, start_price=Decimal("100"), step=Decimal("0.4"))
    graded_count = vm.grade_due_forecasts(candles_override=post_candles)
    assert graded_count >= 1
    gradings = vm._store.list_inspectorate_gradings()
    assert any(g.forecast_id == "fc-restart-1" for g in gradings)

    with sqlite3.connect(db_path) as conn:
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            conn.execute("DELETE FROM inspectorate_gradings WHERE forecast_id = ?", ("fc-restart-1",))


def test_monthly_report_and_desk6_sample_sufficiency_warning() -> None:
    issued = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    rec = build_immutable_forecast_record(
        forecast_id="fc-rep-1",
        symbol="BTCUSDT",
        timeframe="1h",
        theater="crypto",
        pattern_code="CONFIRMED_BULL",
        issued_at_utc=issued,
        anchor_close=Decimal("100"),
        up_prob_pct=70,
        flat_prob_pct=20,
        down_prob_pct=10,
        desk1_score=Decimal("25"),
        desk2_score=Decimal("20"),
        desk3_score=Decimal("-20"),
        desk4_score=Decimal("5"),
        weights_chart=30,
        weights_anomaly=25,
        weights_official=25,
        weights_intel=20,
        posture_level=4,
        invalidation_price=Decimal("95"),
        horizon_bars=24,
        vip_stance="down",
    )
    candles = _make_candles(issued, 30, start_price=Decimal("100"), step=Decimal("0.5"))
    grading = grade_due_forecast(rec, candles, as_of_utc=issued + timedelta(hours=30))
    assert grading is not None

    report = build_monthly_inspectorate_report(
        records=[rec],
        gradings=[grading],
        current_weights={"chart": 30, "anomaly": 25, "official": 25, "intel": 20},
        as_of_utc=issued + timedelta(days=5),
    )
    assert report["total_issued"] == 1
    assert report["graded_count"] == 1
    assert report["hit_rate_pct"] == 100.0
    assert len(report["desk_scorecards"]) == 4

    # Desk 6 Red Team must emit sample sufficiency warning when < 20 matching samples
    d1 = analyze_desk1_technical(candles)
    d2 = analyze_desk2_anomalies(candles)
    d5 = run_desk5_cross_refinement(d1, d2, ())
    red = run_desk6_red_team(Decimal("20"), d1, d2, d5, pattern_sample_count=5)
    assert "20건 미만" in red.sample_sufficiency_warning


def test_inspectorate_api_lock_grade_and_approve(tmp_path: Path) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "data")})
    app = create_app(config=cfg, allow_test_host=True)
    with TestClient(app) as client:
        locked = client.post(
            "/api/situation/inspectorate/lock",
            json={"vip_stance": "up", "horizon_bars": 24},
        )
        assert locked.status_code == 200
        body = locked.json()
        assert body["inspectorate"]["total_issued"] >= 1
        forecast_id = body["inspectorate"]["recent_forecasts"][0]["forecast_id"]

        graded = client.post("/api/situation/inspectorate/grade")
        assert graded.status_code == 200

        approved = client.post(
            "/api/situation/inspectorate/approve",
            json={
                "target_type": "forecast_call",
                "target_id": forecast_id,
                "decision": "approved",
                "vip_stance": "up",
                "memo": "Phase 14 결재 테스트",
            },
        )
        assert approved.status_code == 200
        approvals = approved.json()["inspectorate"]["approvals"]
        assert any(a["target_id"] == forecast_id and a["decision"] == "approved" for a in approvals)
