"""Tests for P8-B DataCatalogViewModel, CLI parity, and QML DataCatalogView."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import DataIntegrityError, ValidationError
from cryptoquanttrading.ui import DataCatalogViewModel, UIStatusKind
from phase12_helpers import BASE, TF, batch, candle
from test_cli import invoke


class _StubSource:
    """Deterministic offline read-only source returning complete or gapped candle batches."""

    def __init__(self, indices: tuple[int, ...]) -> None:
        self._indices = indices

    def fetch_batch(self, market, timeframe, start, stop):
        del market, timeframe, start, stop
        return batch(*(candle(i) for i in self._indices))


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
        app = QGuiApplication(["pytest-ui-catalog"])
    return app, QCoreApplication, QObject


def test_catalog_viewmodel_matches_cli_quality_and_snapshot_outputs(tmp_path: Path) -> None:
    data_dir = tmp_path / "my_data"
    vm = DataCatalogViewModel(data_dir, source_factory=lambda: _StubSource((0, 1, 2)))
    start_iso = BASE.isoformat()
    end_iso = (BASE + TF.duration * 3).isoformat()

    progress_steps: list[int] = []
    collected = vm.collect_and_snapshot(
        symbol="btcusdt",
        timeframe="1h",
        start_iso=start_iso,
        end_iso=end_iso,
        progress_cb=lambda idx, _tot, _msg: progress_steps.append(idx),
    )
    assert progress_steps == [1]
    assert collected["inserted_candles"] == 3
    assert collected["quality"]["complete"] is True
    snap_id = str(collected["snapshot_id"])

    vm_quality = vm.inspect_quality(
        symbol="BTCUSDT",
        timeframe="1h",
        start_iso=start_iso,
        end_iso=end_iso,
    )
    cli_quality_res = invoke(
        [
            "quality",
            "--symbol",
            "BTCUSDT",
            "--timeframe",
            "1h",
            "--start",
            start_iso,
            "--end",
            end_iso,
            "--json",
        ],
        tmp_path,
    )
    assert cli_quality_res.returncode == 0
    assert vm_quality == json.loads(cli_quality_res.stdout)

    cli_snaps_res = invoke(["snapshots", "--json"], tmp_path)
    assert cli_snaps_res.returncode == 0
    cli_snaps = json.loads(cli_snaps_res.stdout)
    vm_snaps = vm.list_snapshots()
    assert len(vm_snaps) == 1
    assert vm_snaps[0]["snapshot_id"] == cli_snaps[0]["id"] == snap_id
    assert vm_snaps[0]["parquet_sha256"] == cli_snaps[0]["parquet_sha256"]

    vm_query = vm.query_snapshot(snap_id, limit=2)
    cli_query_res = invoke(["query-snapshot", snap_id, "--limit", "2", "--json"], tmp_path)
    assert cli_query_res.returncode == 0
    assert vm_query == json.loads(cli_query_res.stdout)


def test_catalog_viewmodel_enforces_range_validation_and_gap_policy(tmp_path: Path) -> None:
    vm = DataCatalogViewModel(tmp_path, source_factory=lambda: _StubSource((0, 2)))
    start_iso = BASE.isoformat()
    end_iso = (BASE + TF.duration * 3).isoformat()

    with pytest.raises(ValidationError, match="UTC"):
        vm.inspect_quality(
            symbol="BTCUSDT",
            timeframe="1h",
            start_iso="2025-01-01T00:00:00",
            end_iso=end_iso,
        )

    with pytest.raises(DataIntegrityError, match="missing"):
        vm.collect_and_snapshot(
            symbol="BTCUSDT",
            timeframe="1h",
            start_iso=start_iso,
            end_iso=end_iso,
            allow_gaps=False,
        )

    allowed = vm.collect_and_snapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        start_iso=start_iso,
        end_iso=end_iso,
        allow_gaps=True,
    )
    assert allowed["quality"]["missing_count"] == 1
    assert vm.list_snapshots()[0]["missing_count"] == 1


def test_qml_data_catalog_view_collects_and_queries_in_background(tmp_path: Path) -> None:
    _, qcore, qobject = _require_qt()
    from cryptoquanttrading.ui.bridge import ResearchAppController, create_qml_engine

    cfg = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    ctrl = ResearchAppController(
        config=cfg,
        catalog_source_factory=lambda: _StubSource((0, 1, 2)),
    )
    engine, _ = create_qml_engine(config=cfg, controller=ctrl)
    try:
        win = engine.rootObjects()[0]
        snap_list = win.findChild(qobject, "snapshotListView")
        quality_txt = win.findChild(qobject, "qualitySummaryText")
        assert snap_list is not None
        assert quality_txt is not None

        ctrl.catalog.collectAndSnapshot(
            "BTCUSDT",
            "1h",
            BASE.isoformat(),
            (BASE + TF.duration * 3).isoformat(),
            False,
        )
        deadline = time.monotonic() + 5.0
        while (ctrl.busy or not ctrl.catalog.snapshots) and time.monotonic() < deadline:
            qcore.processEvents()
            time.sleep(0.01)

        assert ctrl.statusKind == UIStatusKind.READY.value
        assert len(ctrl.catalog.snapshots) == 1
        assert len(ctrl.catalog.snapshotChoices) == 1
        assert "1시간봉" in str(ctrl.catalog.snapshotChoices[0]["display_label"])
        assert len(ctrl.catalog.previewRows) == 3
        assert "품질 통과" in str(quality_txt.property("text"))

        rng = ctrl.catalog.presetUtcRange(7)
        assert rng["start"].endswith("Z") and rng["end"].endswith("Z")

        snap_id = str(ctrl.catalog.snapshots[0]["snapshot_id"])
        ctrl.navigateWithSnapshot(1, snap_id)
        qcore.processEvents()
        assert ctrl.activeTabIndex == 1
        assert ctrl.catalog.selectedSnapshotId == snap_id
    finally:
        ctrl.shutdown()
        del engine
