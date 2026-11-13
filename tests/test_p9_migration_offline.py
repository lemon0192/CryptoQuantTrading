"""Tests for P9-D workspace backup, schema migration, offline bundle, and QML packaging."""

from __future__ import annotations

import json
import tomllib
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.data.analytics import run_snapshot_report
from cryptoquanttrading.data.backtest import run_snapshot_backtest
from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.data.signals import run_snapshot_signals
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError, StorageError, ValidationError
from cryptoquanttrading.release import (
    CURRENT_WORKSPACE_SCHEMA_VERSION,
    backup_workspace,
    export_offline_bundle,
    import_offline_bundle,
    migrate_workspace,
    verify_packaged_qml_resources,
)
from cryptoquanttrading.release.integrity_audit import (
    DeterministicBatchSource,
    build_deterministic_candles,
)
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.paper_store import PaperStore
from cryptoquanttrading.storage.research_store import ResearchStore
from cryptoquanttrading.storage.snapshots import create_snapshot, query_snapshot
from cryptoquanttrading.ui.backtest_vm import BacktestRunConfig, BacktestViewModel
from cryptoquanttrading.ui.blind_replay_vm import BlindReplayViewModel
from cryptoquanttrading.ui.catalog_vm import DataCatalogViewModel
from cryptoquanttrading.ui.settings import UISettingsStore


def _seed_workspace(root: Path) -> str:
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    tf = Timeframe.HOUR_1
    count = 30
    end = t0 + count * tf.duration
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    candles = build_deterministic_candles(symbol="BTCUSDT", timeframe=tf, count=count, start=t0)
    catalog = SQLiteCatalog(root)
    collect(DeterministicBatchSource(candles), catalog, market, tf, t0, end)
    snap, _ = create_snapshot(catalog, market, tf, t0, end)
    PaperStore(root)
    ResearchStore(root)
    return str(snap["id"])


def test_p9d_backup_idempotent_migration_and_future_schema_rejection(tmp_path: Path) -> None:
    ws = tmp_path / "legacy_ws"
    snap_id = _seed_workspace(ws)
    (ws / "ui_settings.json").write_text(
        json.dumps(
            {
                "schema_version": 0,
                "theme_variant": "light",
                "font_scale": 1.1,
                "active_tab": "backtest",
            }
        ),
        encoding="utf-8",
    )

    backup = backup_workspace(ws)
    assert backup.backup_dir.is_dir()
    assert "catalog.sqlite3" in backup.backed_up_files
    assert (backup.backup_dir / "backup_manifest.json").is_file()

    mig1 = migrate_workspace(ws)
    assert mig1.previous_schema_version == 0
    assert mig1.current_schema_version == CURRENT_WORKSPACE_SCHEMA_VERSION
    assert mig1.already_current is False
    assert mig1.backup_dir is not None
    assert (ws / "workspace_meta.json").is_file()

    # Custom user UI preferences preserved and simulation_only stays locked True
    loaded_settings = UISettingsStore(ws).load()
    assert loaded_settings.theme_variant.value == "light"
    assert loaded_settings.font_scale == pytest.approx(1.1)
    assert loaded_settings.simulation_only is True

    # Running migration again must be idempotent without creating extra churn
    mig2 = migrate_workspace(ws)
    assert mig2.already_current is True
    assert mig2.backup_dir is None
    assert mig2.migrated_items == ()

    # Snapshot still queries identically after migration
    queried = query_snapshot(SQLiteCatalog(ws), snap_id, limit=10)
    assert len(queried["rows"]) == 10

    # Future unsupported schema version rejected safely without mutating workspace
    meta_path = ws / "workspace_meta.json"
    meta_path.write_text(json.dumps({"schema_version": 999}), encoding="utf-8")
    with pytest.raises(StorageError, match="unsupported future"):
        migrate_workspace(ws)

    # Disabling simulation_only inside legacy ui_settings.json also rejected
    meta_path.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    (ws / "ui_settings.json").write_text(json.dumps({"simulation_only": False}), encoding="utf-8")
    with pytest.raises(ValidationError, match="simulation_only"):
        migrate_workspace(ws)


def test_p9d_offline_bundle_export_import_reproduces_pipeline_and_blocks_tamper(
    tmp_path: Path,
) -> None:
    src_ws = tmp_path / "src_ws"
    snap_id = _seed_workspace(src_ws)
    migrate_workspace(src_ws, create_backup=False)
    rule = ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5"))

    src_cat = SQLiteCatalog(src_ws)
    src_query = query_snapshot(src_cat, snap_id, limit=30)
    src_signals = run_snapshot_signals(
        src_cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    src_bt = run_snapshot_backtest(
        src_cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    src_rep = run_snapshot_report(
        src_cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )

    bundle_file = tmp_path / "portable" / "offline_bundle.zip"
    exp = export_offline_bundle(src_ws, bundle_file)
    assert exp.sha256_verified is True
    assert snap_id in exp.snapshot_ids
    assert bundle_file.is_file()

    # Import onto a completely fresh directory (simulating an offline clean PC)
    clean_ws = tmp_path / "clean_offline_pc"
    imp = import_offline_bundle(bundle_file, clean_ws)
    assert imp.sha256_verified is True
    assert imp.integrity_verified is True
    assert snap_id in imp.snapshot_ids

    dst_cat = SQLiteCatalog(clean_ws)
    dst_query = query_snapshot(dst_cat, snap_id, limit=30)
    assert dst_query["rows"] == src_query["rows"]

    dst_signals = run_snapshot_signals(
        dst_cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    assert [s.as_dict() for s in dst_signals.signals] == [
        s.as_dict() for s in src_signals.signals
    ]

    dst_bt = run_snapshot_backtest(
        dst_cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    assert dst_bt.final_equity == src_bt.final_equity
    assert len(dst_bt.fills) == len(src_bt.fills)

    dst_rep = run_snapshot_report(
        dst_cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    assert dst_rep.returns.cumulative_return == src_rep.returns.cumulative_return

    cat_vm = DataCatalogViewModel(clean_ws)
    assert any(r["snapshot_id"] == snap_id for r in cat_vm.list_snapshots())
    vm_out = BacktestViewModel(clean_ws).run_backtest(
        BacktestRunConfig.from_strings(
            snapshot_id=snap_id,
            strategy_id="sma_cross",
            parameters_text="fast_period=3, slow_period=6",
            initial_cash="10000",
            fee_bps="10",
            slippage_bps="5",
        )
    )
    assert vm_out.backtest.final_equity == src_bt.final_equity

    br_vm = BlindReplayViewModel(clean_ws)
    br_state = br_vm.start_session(snapshot_id=snap_id, initial_revealed_bars=4)
    assert br_state.chart_frame.total_bars_available == 4
    with pytest.raises(SimulationError):
        br_vm.reveal_next_bar()

    # Importing into non-empty workspace without overwrite raises safely
    with pytest.raises(StorageError, match="non-empty"):
        import_offline_bundle(bundle_file, clean_ws, overwrite=False)

    # Tampered zip member fails SHA256 verification before overwriting clean target
    tampered_zip = tmp_path / "tampered_bundle.zip"
    with (
        zipfile.ZipFile(bundle_file, "r") as zin,
        zipfile.ZipFile(tampered_zip, "w") as zout,
    ):
        for item in zin.infolist():
            raw = zin.read(item.filename)
            if item.filename.endswith(".parquet"):
                raw = b"CORRUPT" + raw[7:]
            zout.writestr(item.filename, raw)

    with pytest.raises(StorageError, match="SHA256 or size mismatch"):
        import_offline_bundle(tampered_zip, tmp_path / "reject_tamper")

    # Path traversal archive rejected
    evil_zip = tmp_path / "evil_traversal.zip"
    with zipfile.ZipFile(evil_zip, "w") as zout:
        zout.writestr("../escape.txt", b"evil")
    with pytest.raises(StorageError, match="path traversal|unsafe"):
        import_offline_bundle(evil_zip, tmp_path / "reject_evil")


def test_p9d_qml_package_resources_and_pyproject_globs() -> None:
    report = verify_packaged_qml_resources()
    assert report.verified is True, f"Missing QML files: {report.missing_files}"
    assert "Main.qml" in report.checked_files
    assert "components/CqtButton.qml" in report.checked_files

    repo_root = Path(__file__).resolve().parents[1]
    pyproject = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    pkg_globs = pyproject["tool"]["setuptools"]["package-data"]["cryptoquanttrading.ui"]
    assert "qml/*.qml" in pkg_globs
    assert "qml/components/*.qml" in pkg_globs
