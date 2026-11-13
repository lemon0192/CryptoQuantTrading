"""Tests for P8-E ResearchViewModel, EvidenceLedger filtering, revisions, export & ResearchView QML."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research import (
    AnalystOutcomeStatus,
    LedgerClaimCategory,
    MockContextAnalyst,
)
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui import (
    BacktestRunConfig,
    BacktestViewModel,
    ResearchViewModel,
    UIStatusKind,
)
from phase12_helpers import BASE, MARKET, TF, batch, candle


def _seed_snapshot(data_dir: Path, closes: list[str]) -> str:
    cat = SQLiteCatalog(data_dir)
    bars = [candle(idx, price=c) for idx, c in enumerate(closes)]
    cat.save_batch(MARKET, TF, batch(*bars))
    record, _ = create_snapshot(cat, MARKET, TF, BASE, BASE + TF.duration * len(closes))
    return str(record["id"])


def _require_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QCoreApplication, QObject
        from PySide6.QtGui import QGuiApplication
    except ImportError as exc:
        if os.environ.get("CQT_REQUIRE_UI_DEPS") == "1":
            pytest.fail(f"PySide6-Essentials is required when CQT_REQUIRE_UI_DEPS=1: {exc}")
        pytest.skip(f"PySide6-Essentials not installed: {exc}")
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(["pytest-ui-research"])
    return app, QCoreApplication, QObject


def test_research_viewmodel_experiment_persistence_evidence_and_revisions(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap_id = _seed_snapshot(data_dir, ["100", "105", "102", "110", "116", "124"])
    bt_out = BacktestViewModel(data_dir).run_backtest(
        BacktestRunConfig.from_strings(
            snapshot_id=snap_id,
            strategy_id="sma_cross",
            parameters_text="fast_period=2, slow_period=3",
        )
    )

    vm = ResearchViewModel(data_dir)
    detail = vm.record_backtest_experiment(
        bt_out,
        experiment_name="btc-sma-pilot",
        model_version="rule-v1",
        prompt_version="p-v1",
    )
    reloaded = ResearchViewModel(data_dir)
    exps = reloaded.list_experiments()
    assert len(exps) == 1
    assert exps[0]["experiment_id"] == detail["experiment_id"]
    assert exps[0]["model_version"] == "rule-v1"
    assert exps[0]["prompt_version"] == "p-v1"

    as_of = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    vm.add_evidence_record(
        evidence_id="ev-fact-1",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="Exchange Feed",
        summary="Spot ETF net inflows positive",
        source_url="https://example.com/etf",
        published_at=datetime(2026, 1, 4, 12, 0, tzinfo=UTC),
        observed_at=datetime(2026, 1, 4, 12, 5, tzinfo=UTC),
    )
    vm.add_evidence_record(
        evidence_id="ev-rumor-1",
        category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
        source_name="Social Feed",
        summary="Unverified rumor post",
        source_url="https://example.com/rumor",
        published_at=datetime(2026, 1, 4, 18, 0, tzinfo=UTC),
        observed_at=datetime(2026, 1, 4, 18, 5, tzinfo=UTC),
    )
    vm.add_evidence_record(
        evidence_id="ev-future-1",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="Exchange Feed",
        summary="Future post-cutoff report",
        source_url="https://example.com/future",
        published_at=datetime(2026, 1, 6, 1, 0, tzinfo=UTC),
        observed_at=datetime(2026, 1, 6, 1, 5, tzinfo=UTC),
    )

    res = vm.run_thesis_analysis(
        forecast_id="fc-1",
        as_of_text="2026-01-05T00:00:00Z",
        symbol="BTCUSDT",
        trend_direction="bullish",
    )
    assert res.outcome.status is AnalystOutcomeStatus.ACCEPTED
    assert [r["evidence_id"] for r in res.admissible_rows] == ["ev-fact-1"]
    excluded_ids = {r["evidence_id"]: r["exclusion_reason"] for r in res.excluded_rows}
    assert "ev-rumor-1" in excluded_ids
    assert "ev-future-1" in excluded_ids
    assert len(res.scenario_rows) == 3
    assert [s["name"] for s in res.scenario_rows] == ["bull", "bear", "sideways"]
    assert len(res.revision_rows) == 1
    rev1_digest = res.revision_rows[0]["content_digest"]

    # Append immutable revision 2 after expiry and ensure revision 1 remains unchanged
    revs = vm.append_forecast_revision(
        forecast_id="fc-1",
        reason="Post-event risk reduction",
        revised_at_text="2026-01-07T00:00:00Z",
        decision_kind_text="WAIT",
        selected_strategy_id="",
        target_weight_text="0",
    )
    assert len(revs) == 2
    assert revs[0]["content_digest"] == rev1_digest
    assert revs[1]["previous_digest"] == rev1_digest
    assert revs[1]["revised_after_expiry"] is True

    # Timeout/failing AI context analyst safely abstains into WAIT fallback
    vm_fail = ResearchViewModel(data_dir)
    vm_fail.add_evidence_record(
        evidence_id="ev-fact-ok",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="Exchange Feed",
        summary="Verified quote anchor",
        source_url="https://example.com/quote",
        published_at=as_of,
        observed_at=as_of,
    )

    def _timeout(_ctx):
        raise TimeoutError("upstream timeout")

    abstain = vm_fail.run_thesis_analysis(
        forecast_id="fc-timeout",
        as_of_text="2026-01-05T00:00:00Z",
        analyst=MockContextAnalyst(_timeout),
    )
    assert abstain.outcome.status is AnalystOutcomeStatus.ABSTAINED_ON_TIMEOUT
    assert abstain.outcome.forecast.decision.kind.value == "WAIT"

    exported = vm.export_output_reports(bt_out, tmp_path / "exports", prefix="audit")
    assert Path(exported["json"]).exists()
    assert Path(exported["summary_csv"]).exists()
    assert Path(exported["equity_csv"]).exists()
    assert Path(exported["trades_csv"]).exists()


def test_qml_research_view_archive_thesis_revision_and_export(tmp_path: Path) -> None:
    _, qcore, qobject = _require_qt()
    from cryptoquanttrading.ui.bridge import ResearchAppController, create_qml_engine

    cfg_app = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    snap = _seed_snapshot(cfg_app.data_dir, ["100", "105", "112", "118", "124", "130"])

    ctrl = ResearchAppController(config=cfg_app)
    engine, _ = create_qml_engine(config=cfg_app, controller=ctrl)
    try:
        win = engine.rootObjects()[0]
        ctrl.selectTab(3)
        qcore.processEvents()

        status_txt = win.findChild(qobject, "analystStatusText")
        rev_header = win.findChild(qobject, "revisionChainHeaderText")
        assert status_txt is not None
        assert rev_header is not None

        def _wait_ready() -> None:
            deadline = time.monotonic() + 5.0
            while ctrl.busy and time.monotonic() < deadline:
                qcore.processEvents()
                time.sleep(0.01)

        ctrl.backtest.executeBacktest(snap, "buy_and_hold", "", "1", "10000", "10", "5", True)
        _wait_ready()

        ctrl.research.archiveLatestBacktest("ui-archive", "rule-v1", "p-v1")
        _wait_ready()
        assert ctrl.statusKind == UIStatusKind.READY.value
        assert len(ctrl.research.experiments) == 1

        ctrl.research.addEvidenceItem(
            "ev-qml-fact",
            "verified_fact",
            "Bybit Spot",
            "Verified OHLCV breakout",
            "",
            snap,
            "2026-01-04T00:00:00Z",
            "2026-01-04T00:05:00Z",
        )
        ctrl.research.addEvidenceItem(
            "ev-qml-rumor",
            "unconfirmed_rumor",
            "Anonymous",
            "Rumor should be flagged excluded",
            "https://example.com/r",
            "",
            "2026-01-04T12:00:00Z",
            "2026-01-04T12:00:00Z",
        )
        ctrl.research.runScenarioAnalysis("fc-qml-1", "2026-01-05T00:00:00Z", "BTCUSDT", "bullish")
        _wait_ready()
        assert len(ctrl.research.scenarioTriadRows) == 3
        assert len(ctrl.research.evidenceRows) == 2
        badges = {r["evidence_id"]: r["status_badge"] for r in ctrl.research.evidenceRows}
        assert badges == {"ev-qml-fact": "ADMISSIBLE", "ev-qml-rumor": "EXCLUDED"}
        assert "accepted" in status_txt.property("text")

        ctrl.research.reviseActiveForecast(
            "Adjust risk stance",
            "NO_TRADE",
            "",
            "0",
            "2026-01-05T12:00:00Z",
        )
        qcore.processEvents()
        assert len(ctrl.research.revisionHistoryRows) == 2
        assert "2 revisions" in rev_header.property("text")

        export_dir = tmp_path / "qml_exports"
        ctrl.research.exportLatestReports(str(export_dir), "qml_audit")
        _wait_ready()
        assert "json" in ctrl.research.lastExportPaths
        assert Path(ctrl.research.lastExportPaths["json"]).exists()
        assert Path(ctrl.research.lastExportPaths["stress_csv"]).exists()
    finally:
        ctrl.shutdown()
        del engine
