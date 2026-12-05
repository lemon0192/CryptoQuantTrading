"""Phase 14 release gates: sealed forecasts and point-in-time grading."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research.inspectorate import (
    VipApprovalEntry,
    build_immutable_forecast_record,
    build_monthly_inspectorate_report,
    grade_due_forecast,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError, SimulationError, ValidationError
from cryptoquanttrading.storage.situation_store import SituationRoomStore
from cryptoquanttrading.ui.situation_vm import SituationRoomViewModel
from cryptoquanttrading.web.app import create_app

HOUR = timedelta(hours=1)
MARKET = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")


def _hour() -> datetime:
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def _record(issued: datetime, fid: str = "f1", horizon: int = 3, *, symbol=MARKET.symbol, tf="1h", theater="crypto"):
    return build_immutable_forecast_record(
        forecast_id=fid, symbol=symbol, timeframe=tf, theater=theater, pattern_code="test",
        issued_at_utc=issued, anchor_close=Decimal(100), up_prob_pct=70, flat_prob_pct=20, down_prob_pct=10,
        desk1_score=Decimal(30), desk2_score=Decimal(-30), desk3_score=Decimal(0), desk4_score=Decimal(0),
        weights_chart=25, weights_anomaly=25, weights_official=30, weights_intel=20,
        posture_level=4, invalidation_price=Decimal(90), horizon_bars=horizon,
    )


def _bar(opened: datetime, close: int = 110, *, tf: Timeframe = Timeframe.HOUR_1) -> Candle:
    p = Decimal(close)
    return Candle(MARKET, tf, opened, p, p, p, p, Decimal(10))


def test_maturity_excludes_pre_issue_wrong_timeframe_delayed_and_future_candles() -> None:
    issue = _hour() - 4 * HOUR
    rec = replace(_record(issue), vip_stance="up")
    ref = rec.expires_at_utc
    correct = _bar(ref - HOUR)
    invalid = [
        _bar(issue, 40), _bar(ref, 50), _bar(ref - timedelta(minutes=15), 55, tf=Timeframe.MINUTE_15),
        replace(_bar(ref - HOUR, 60), available_at=ref + HOUR),
    ]
    assert grade_due_forecast(rec, [correct, *invalid], as_of_utc=ref - timedelta(seconds=1)) is None
    assert grade_due_forecast(rec, invalid, as_of_utc=ref + HOUR) is None
    assert grade_due_forecast(rec, [_bar(issue + HOUR)], as_of_utc=ref + HOUR) is None
    result = grade_due_forecast(rec, [*invalid, correct], as_of_utc=ref + HOUR)
    assert result is not None
    assert (result.realized_close, result.brier_score, result.vip_hit) == (Decimal(110), Decimal("0.14"), True)
    assert (result.outcome_bar_open_utc, result.outcome_bar_known_utc) == (ref - HOUR, ref)
    with pytest.raises(SimulationError):
        grade_due_forecast(replace(rec, up_prob_pct=80), [correct], as_of_utc=ref)


def test_all_three_ledgers_block_update_delete_and_replace(tmp_path: Path) -> None:
    store = SituationRoomStore(tmp_path)
    rec = _record(_hour() - 4 * HOUR)
    result = grade_due_forecast(rec, [_bar(rec.expires_at_utc - HOUR)], as_of_utc=_hour())
    assert result is not None
    assert store.append_inspectorate_forecast(rec)
    assert not store.append_inspectorate_forecast(rec)
    assert store.save_inspectorate_grading(result)
    assert not store.save_inspectorate_grading(result)
    store.append_inspectorate_approval(VipApprovalEntry("a1", "forecast_call", "f1", "approved", "up", "", rec.issued_at_utc))
    with sqlite3.connect(store.db_path) as conn:
        assert not conn.execute("PRAGMA recursive_triggers").fetchone()[0]
        statements = {
            "inspectorate_forecasts": ("anchor_close", "9", "forecast_id"),
            "inspectorate_gradings": ("realized_close", "9", "forecast_id"),
            "inspectorate_approvals": ("vip_stance", "'down'", "approval_id"),
        }
        for table, (field, value, key) in statements.items():
            for sql in (
                f"UPDATE {table} SET {field} = {value}", f"DELETE FROM {table}",
                f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
                f"INSERT OR REPLACE INTO {table} ({key}) SELECT {key} FROM {table}",
            ):
                with pytest.raises(sqlite3.IntegrityError, match="immutable append-only"):
                    conn.execute(sql)
    assert store.get_inspectorate_forecast("f1") == replace(rec, vip_stance="up")
    assert store.list_inspectorate_gradings() == [result]


def test_startup_recovers_expired_forecast_beyond_current_prices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = _hour()
    rec = _record(now - 140 * HOUR, horizon=24)
    store = SituationRoomStore(tmp_path)
    assert store.append_inspectorate_forecast(rec)
    called = []

    def history(symbol: str, tf: Timeframe, expiry: datetime) -> list[Candle]:
        called.append((symbol, tf, expiry))
        return [_bar(expiry - HOUR), _bar(expiry, 50)]

    monkeypatch.setattr("cryptoquanttrading.ui.situation_vm.fetch_spot_maturity_candles", history)
    SituationRoomViewModel(tmp_path, allow_live_market=True, candle_fetcher=lambda *_: [_bar(now - HOUR)])
    assert called == [("BTCUSDT", Timeframe.HOUR_1, rec.expires_at_utc)]
    assert [g.realized_close for g in store.list_inspectorate_gradings()] == [Decimal(110)]
    SituationRoomViewModel(tmp_path, allow_live_market=True, candle_fetcher=lambda *_: [_bar(now - HOUR)])
    assert len(called) == 1  # The same forecast cannot be scored twice.


def test_unavailable_prices_leave_forecast_pending_beyond_old_row_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = _hour()
    rec = _record(now - 5 * HOUR)
    store = SituationRoomStore(tmp_path)
    for index in range(501):
        assert store.append_inspectorate_forecast(_record(now, f"not-due-{index}"))
    assert store.append_inspectorate_forecast(rec)
    assert store.list_ungraded_due_forecasts(now) == [rec]
    def offline(*_args):
        raise DataSourceError("offline")
    vm = SituationRoomViewModel(tmp_path)
    vm._allow_live_market = True
    monkeypatch.setattr("cryptoquanttrading.ui.situation_vm.fetch_spot_maturity_candles", offline)
    assert vm.grade_due_forecasts(as_of_utc=now) == 0
    assert store.list_inspectorate_gradings() == []
    with pytest.raises(ValidationError, match="실제 마감 시세"):
        vm.lock_current_forecast()


def test_api_seals_completed_price_and_persists_only_the_first_vip_call(tmp_path: Path) -> None:
    clock = _hour()
    app = create_app(config=AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)}), allow_test_host=True)
    vm = app.state.session.situation_vm
    vm._candles = [_bar(clock - HOUR, 110), _bar(clock, 80)]
    vm._data_origin = "LIVE"
    with TestClient(app) as client:
        lock = "/api/situation/inspectorate/lock"
        initial = client.post(lock, json={"vip_stance": "up"})
        assert initial.status_code == 200, initial.text
        sealed = initial.json()["inspectorate"]["recent_forecasts"][0]
        assert sealed["anchor_close"] == 110 and sealed["integrity_ok"]
        assert client.post(lock, json={"vip_stance": "up"}).status_code == 200
        assert client.post(lock, json={"vip_stance": "down"}).status_code == 400
        assert client.post("/api/situation/inspectorate/grade").status_code == 200
        report = client.get("/api/situation").json()["inspectorate"]
        assert report["total_issued"] == report["pending_count"] == 1
        assert len(report["approvals"]) == 1 and report["recent_forecasts"][0]["vip_stance"] == "up"
    assert SituationRoomStore(tmp_path).get_inspectorate_forecast(sealed["forecast_id"]).vip_stance == "up"


def test_weight_proposal_is_current_and_changes_only_after_approval(tmp_path: Path) -> None:
    store = SituationRoomStore(tmp_path)
    now = _hour()
    for index in range(4):
        rec = _record(now - (4 + index) * HOUR, f"graded-{index}")
        store.append_inspectorate_forecast(rec)
        grading = grade_due_forecast(rec, [_bar(rec.expires_at_utc - HOUR)], as_of_utc=now)
        assert grading is not None and store.save_inspectorate_grading(grading)
    vm = SituationRoomViewModel(tmp_path)
    report = vm.inspectorate_report()
    assert report["graded_count"] == 4 and report["hit_rate_pct"] == 100.0
    assert report["desk_scorecards"][0]["hit_count"] == 4
    current = store.load_state()["weights"]
    proposal = report["weight_proposal"]
    assert proposal["has_changes"] and proposal["status"] == "pending"
    target = {"target_type": "weight_proposal", "target_id": proposal["proposal_id"]}
    with pytest.raises(ValidationError, match="바뀐 조정안"):
        vm.submit_inspectorate_approval(**{**target, "target_id": "stale"}, decision="approved")
    vm.submit_inspectorate_approval(**target, decision="deferred", memo="자료 더 확인")
    assert vm.inspectorate_report()["weight_proposal"]["status"] == "deferred"
    assert store.load_state()["weights"] == current
    vm.submit_inspectorate_approval(**target, decision="approved", memo="검토 완료")
    assert store.load_state()["weights"].chart == 30
    assert store.load_state()["weights"].anomaly == 20
    assert store.list_inspectorate_approvals()[-1].memo == "검토 완료"
    applied = vm.inspectorate_report()["weight_proposal"]
    assert applied["status"] == "approved" and not applied["has_changes"]
    with pytest.raises(ValidationError):
        vm.submit_inspectorate_approval(**target, decision="approved")


def test_report_ranks_only_known_misses_and_warns_for_small_samples(tmp_path: Path) -> None:
    now = _hour()
    records = [_record(now - (8 + i) * HOUR, f"miss-{i}") for i in range(4)]
    graded = [grade_due_forecast(rec, [_bar(rec.expires_at_utc - HOUR, 80)], as_of_utc=now) for rec in records]
    assert all(g is not None for g in graded)
    future = _record(now + HOUR, "future")
    report = build_monthly_inspectorate_report(
        records=[*records, future],
        gradings=[replace(g, brier_score=Decimal(i + 1)) for i, g in enumerate(graded) if g],
        current_weights={"chart": 25, "anomaly": 25, "official": 30, "intel": 20},
        as_of_utc=now,
    )
    assert report["total_issued"] == 4 and report["hit_rate_pct"] == 0
    assert [row["forecast_id"] for row in report["top_misses"]] == ["miss-3", "miss-2", "miss-1"]
    assert all("제1본부" in row["miss_root_cause"] for row in report["top_misses"])

    vm = SituationRoomViewModel(tmp_path, candle_fetcher=lambda *_: [_bar(now - HOUR)])
    brief, _ = vm.current_brief()
    assert brief.desk6.pattern_sample_count == 0 and "표본 부족" in brief.desk6.sample_sufficiency_warning


def _kr_bar(day: int, close: int) -> Candle:
    return replace(
        _bar(datetime(2026, 9, day, tzinfo=UTC), close, tf=Timeframe.DAY_1),
        market=replace(MARKET, symbol="005930"),
    )


def test_equity_maturity_skips_holidays_uses_exact_close_and_waits_for_publication():
    issued = datetime(2026, 9, 23, 2, tzinfo=UTC)
    record = _record(issued, horizon=2, symbol="005930", tf="1d", theater="kr_equity")
    assert record.maturity_session == date(2026, 9, 29)
    assert record.expires_at_utc == datetime(2026, 9, 29, 6, 30, tzinfo=UTC)
    assert not replace(record, maturity_session=date(2026, 9, 28)).verify_integrity()
    before, target, after = _kr_bar(28, 90), _kr_bar(29, 110), _kr_bar(30, 50)
    assert grade_due_forecast(record, [target], as_of_utc=record.expires_at_utc) is None
    assert grade_due_forecast(record, [before, after], as_of_utc=after.known_at) is None
    result = grade_due_forecast(record, [before, target, after], as_of_utc=after.known_at)
    assert result is not None and result.realized_close == Decimal(110)

    us_issued = datetime(2026, 11, 26, 16, tzinfo=UTC)  # U.S. Thanksgiving; next session closes early.
    us = _record(us_issued, horizon=1, symbol="SPX", tf="1d", theater="us_equity")
    assert us.maturity_session == date(2026, 11, 27)
    assert us.expires_at_utc == datetime(2026, 11, 27, 18, tzinfo=UTC)


def test_equity_startup_backfills_exact_session_and_persists_grade(tmp_path, monkeypatch):
    issued = datetime(2026, 9, 23, 2, tzinfo=UTC)
    record = _record(issued, horizon=2, symbol="005930", tf="1d", theater="kr_equity")
    store = SituationRoomStore(tmp_path)
    assert store.append_inspectorate_forecast(record)
    assert store.get_inspectorate_forecast(record.forecast_id) == record
    now = _hour()
    seen = []

    def history(symbol, first, last):
        seen.append((symbol, first, last))
        return [_kr_bar(28, 88), _kr_bar(30, 50)] if len(seen) == 1 else [_kr_bar(29, 110)]

    monkeypatch.setattr("cryptoquanttrading.ui.situation_vm.fetch_equity_session_bars", history)
    vm = SituationRoomViewModel(tmp_path, allow_live_market=True, candle_fetcher=lambda *_: [_bar(now - HOUR)])
    assert store.list_inspectorate_gradings() == []
    assert vm.grade_due_forecasts(as_of_utc=now) == 1
    assert store.list_inspectorate_gradings()[0].realized_close == Decimal(110)
    assert vm.grade_due_forecasts(as_of_utc=now) == 0
    assert seen == [("005930", date(2026, 9, 29), date(2026, 9, 29))] * 2


def test_existing_equity_row_keeps_deadline_and_digest_after_additive_migration(tmp_path, monkeypatch):
    issued = datetime(2026, 9, 22, 2, tzinfo=UTC)
    with monkeypatch.context() as old_release:
        old_release.setattr("cryptoquanttrading.core.research.inspectorate._EQUITY_CALENDARS", {})
        record = _record(issued, horizon=7, symbol="005930", tf="1d", theater="kr_equity")
    store = SituationRoomStore(tmp_path)
    assert store.append_inspectorate_forecast(record)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("ALTER TABLE inspectorate_forecasts DROP COLUMN maturity_session")
    restored = SituationRoomStore(tmp_path).get_inspectorate_forecast(record.forecast_id)
    assert restored == record and restored.verify_integrity()
    assert grade_due_forecast(restored, [_kr_bar(23, 80), _kr_bar(29, 100)], as_of_utc=_kr_bar(30, 100).known_at) is None
    result = grade_due_forecast(restored, [_kr_bar(28, 110)], as_of_utc=record.expires_at_utc)
    assert result is not None and result.realized_close == Decimal(110)


def test_equity_forecast_api_exposes_sealed_maturity_and_refuses_example_prices(tmp_path):
    app = create_app(config=AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)}), allow_test_host=True)
    vm = app.state.session.situation_vm
    midnight = _hour().replace(hour=0)
    price = Decimal(100)
    yesterday = Candle(replace(MARKET, symbol="005930"), Timeframe.DAY_1, midnight - timedelta(days=1),
                       price, price, price, price, Decimal(10))
    lock = "/api/situation/inspectorate/lock"
    with TestClient(app) as client:
        assert client.put("/api/situation/context", json={"symbol": "005930", "timeframe": "1d"}).status_code == 200
        vm._candles = [yesterday]
        vm._data_origin = "SEED"
        assert client.post(lock, json={"horizon_bars": 2}).status_code == 400
        vm._data_origin = "DELAYED"
        response = client.post(lock, json={"horizon_bars": 2})
        assert response.status_code == 200, response.text
        sealed = response.json()["inspectorate"]["recent_forecasts"][0]
        assert sealed["maturity_session"] == sealed["expires_at_utc"][:10] and sealed["integrity_ok"]
        assert sealed["anchor_close"] == 100 and sealed["grading"] is None
    stored = SituationRoomStore(tmp_path).get_inspectorate_forecast(sealed["forecast_id"])
    assert stored is not None and stored.maturity_session.isoformat() == sealed["maturity_session"]
