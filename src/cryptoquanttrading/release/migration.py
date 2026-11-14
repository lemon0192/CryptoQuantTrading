"""Workspace backup, idempotent schema migration, offline bundles, and QML checks (P9-D)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path, PurePosixPath
from typing import Any

from cryptoquanttrading import __version__
from cryptoquanttrading.errors import StorageError, ValidationError
from cryptoquanttrading.release.recovery import recover_and_verify_workspace
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.paper_store import PaperStore
from cryptoquanttrading.storage.research_store import ResearchStore
from cryptoquanttrading.storage.snapshots import load_snapshot_candles
from cryptoquanttrading.ui.settings import UISettings, UISettingsStore

CURRENT_WORKSPACE_SCHEMA_VERSION = 1

_SQLITE_DB_FILES = (
    "catalog.sqlite3",
    "paper_trading.sqlite3",
    "research_ledger.sqlite3",
)
_OPTIONAL_JSON_FILES = ("ui_settings.json",)
_REQUIRED_QML_FILES = (
    "Main.qml",
    "MacroCockpitView.qml",
    "DataCatalogView.qml",
    "BacktestView.qml",
    "ChartsView.qml",
    "ResearchView.qml",
    "BlindReplayView.qml",
    "PaperRiskView.qml",
    "StateBanner.qml",
    "components/CqtButton.qml",
    "components/CqtCard.qml",
    "components/CqtCheckBox.qml",
    "components/CqtComboBox.qml",
    "components/CqtEmptyState.qml",
    "components/CqtMetricTile.qml",
    "components/CqtQuickActionsMenu.qml",
    "components/CqtSplitPane.qml",
    "components/CqtStepFlowChip.qml",
    "components/CqtSwitch.qml",
    "components/CqtTabIcon.qml",
    "components/CqtTag.qml",
    "components/CqtTextField.qml",
)


@dataclass(frozen=True, slots=True)
class WorkspaceBackupReport:
    """Result of non-destructive local workspace backup."""

    backup_dir: Path
    backed_up_files: tuple[str, ...]
    manifest_sha256: str

    def as_dict(self) -> dict[str, object]:
        return {
            "backup_dir": str(self.backup_dir),
            "backed_up_files": list(self.backed_up_files),
            "manifest_sha256": self.manifest_sha256,
        }


@dataclass(frozen=True, slots=True)
class WorkspaceMigrationReport:
    """Result of idempotent workspace schema migration."""

    data_dir: Path
    previous_schema_version: int
    current_schema_version: int
    already_current: bool
    backup_dir: str | None
    migrated_items: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "data_dir": str(self.data_dir),
            "previous_schema_version": self.previous_schema_version,
            "current_schema_version": self.current_schema_version,
            "already_current": self.already_current,
            "backup_dir": self.backup_dir,
            "migrated_items": list(self.migrated_items),
        }


@dataclass(frozen=True, slots=True)
class OfflineBundleReport:
    """Metadata and integrity result for portable offline zip export/import."""

    bundle_path: Path
    target_dir: Path | None
    snapshot_ids: tuple[str, ...]
    file_count: int
    total_bytes: int
    sha256_verified: bool
    integrity_verified: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "bundle_path": str(self.bundle_path),
            "target_dir": str(self.target_dir) if self.target_dir is not None else None,
            "snapshot_ids": list(self.snapshot_ids),
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "sha256_verified": self.sha256_verified,
            "integrity_verified": self.integrity_verified,
        }


@dataclass(frozen=True, slots=True)
class QmlResourceReport:
    """Check ensuring packaged QML assets are available on Windows/Linux installs."""

    verified: bool
    missing_files: tuple[str, ...]
    checked_files: tuple[str, ...]
    source: str

    def as_dict(self) -> dict[str, object]:
        return {
            "verified": self.verified,
            "missing_files": list(self.missing_files),
            "checked_files": list(self.checked_files),
            "source": self.source,
        }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")
    os.replace(tmp, path)


def _sqlite_backup(src_db: Path, dst_db: Path) -> None:
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(src_db)
    dst_conn = sqlite3.connect(dst_db)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()


def _read_sqlite_user_version(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("PRAGMA user_version").fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _write_sqlite_user_version(db_path: Path, version: int) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(f"PRAGMA user_version = {int(version)}")
        conn.commit()
    finally:
        conn.close()


def _validate_archive_relpath(raw_path: str) -> str:
    norm = raw_path.replace("\\", "/")
    if not norm or norm.startswith("/") or ":" in norm:
        raise StorageError(f"unsafe relative path in bundle: {raw_path!r}")
    pure = PurePosixPath(norm)
    if pure.is_absolute() or ".." in pure.parts:
        raise StorageError(f"path traversal forbidden in bundle: {raw_path!r}")
    if any(part in {"", "."} for part in pure.parts):
        raise StorageError(f"malformed relative path in bundle: {raw_path!r}")
    return pure.as_posix()


def backup_workspace(data_dir: Path, *, label: str | None = None) -> WorkspaceBackupReport:
    """Create a non-destructive consistent backup of SQLite DBs, snapshots, and UI settings."""
    root = Path(data_dir)
    if not root.exists():
        raise StorageError(f"workspace directory does not exist: {root}")

    stamp = label or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_root = root / ".backup"
    target = backup_root / stamp
    suffix = 1
    while target.exists():
        target = backup_root / f"{stamp}_{suffix}"
        suffix += 1
    target.mkdir(parents=True, exist_ok=True)

    entries: list[dict[str, object]] = []
    backed_up: list[str] = []

    for name in _SQLITE_DB_FILES:
        src = root / name
        if src.is_file():
            dst = target / name
            _sqlite_backup(src, dst)
            entries.append({"path": name, "size_bytes": dst.stat().st_size, "sha256": _sha256_file(dst)})
            backed_up.append(name)

    for name in (*_OPTIONAL_JSON_FILES, "workspace_meta.json"):
        src = root / name
        if src.is_file():
            dst = target / name
            shutil.copy2(src, dst)
            entries.append({"path": name, "size_bytes": dst.stat().st_size, "sha256": _sha256_file(dst)})
            backed_up.append(name)

    for subdir in ("snapshots", "raw"):
        sub_root = root / subdir
        if sub_root.is_dir():
            for src in sorted(sub_root.rglob("*")):
                if not src.is_file():
                    continue
                rel = src.relative_to(root).as_posix()
                dst = target / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                entries.append(
                    {"path": rel, "size_bytes": dst.stat().st_size, "sha256": _sha256_file(dst)}
                )
                backed_up.append(rel)

    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "source_dir": str(root),
        "files": entries,
    }
    manifest_path = target / "backup_manifest.json"
    _atomic_write_json(manifest_path, manifest)
    return WorkspaceBackupReport(
        backup_dir=target,
        backed_up_files=tuple(backed_up),
        manifest_sha256=_sha256_file(manifest_path),
    )


def migrate_workspace(data_dir: Path, *, create_backup: bool = True) -> WorkspaceMigrationReport:
    """Safely and idempotently migrate a legacy workspace up to the current schema version."""
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)

    meta_path = root / "workspace_meta.json"
    prev_version = 0
    if meta_path.is_file():
        try:
            meta_raw = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError(f"corrupted workspace_meta.json: {exc}") from exc
        if not isinstance(meta_raw, dict) or not isinstance(meta_raw.get("schema_version"), int):
            raise StorageError("workspace_meta.json must contain integer schema_version")
        prev_version = int(meta_raw["schema_version"])
        if prev_version < 0 or isinstance(meta_raw["schema_version"], bool):
            raise StorageError("workspace_meta.json schema_version must be non-negative int")
        if prev_version > CURRENT_WORKSPACE_SCHEMA_VERSION:
            raise StorageError(
                f"unsupported future workspace schema version {prev_version} "
                f"(max supported={CURRENT_WORKSPACE_SCHEMA_VERSION})"
            )

    for db_name in _SQLITE_DB_FILES:
        db_ver = _read_sqlite_user_version(root / db_name)
        if db_ver > CURRENT_WORKSPACE_SCHEMA_VERSION:
            raise StorageError(
                f"unsupported future SQLite user_version {db_ver} in {db_name} "
                f"(max supported={CURRENT_WORKSPACE_SCHEMA_VERSION})"
            )
        prev_version = max(prev_version, db_ver)

    settings_path = root / "ui_settings.json"
    if settings_path.is_file():
        try:
            raw_settings = json.loads(settings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError(f"corrupted ui_settings.json: {exc}") from exc
        if not isinstance(raw_settings, dict):
            raise StorageError("ui_settings.json must contain a JSON object")
        if raw_settings.get("simulation_only") is False:
            raise ValidationError("cannot migrate workspace with simulation_only=False")
        # Validate settings before modifying any files
        _ = UISettings.from_mapping(
            {k: v for k, v in raw_settings.items() if k != "schema_version"}
        )

    db_versions_current = all(
        (not (root / db).is_file())
        or _read_sqlite_user_version(root / db) == CURRENT_WORKSPACE_SCHEMA_VERSION
        for db in _SQLITE_DB_FILES
    )
    if (
        prev_version == CURRENT_WORKSPACE_SCHEMA_VERSION
        and meta_path.is_file()
        and db_versions_current
    ):
        return WorkspaceMigrationReport(
            data_dir=root,
            previous_schema_version=prev_version,
            current_schema_version=CURRENT_WORKSPACE_SCHEMA_VERSION,
            already_current=True,
            backup_dir=None,
            migrated_items=(),
        )

    has_existing = any((root / f).exists() for f in (*_SQLITE_DB_FILES, "ui_settings.json")) or (
        root / "snapshots"
    ).is_dir()
    backup_dir_str: str | None = None
    if create_backup and has_existing:
        backup_res = backup_workspace(root, label=f"pre_migrate_v{prev_version}")
        backup_dir_str = str(backup_res.backup_dir)

    migrated: list[str] = []
    SQLiteCatalog(root)
    PaperStore(root)
    ResearchStore(root)
    for db_name in _SQLITE_DB_FILES:
        db_path = root / db_name
        if db_path.is_file():
            _write_sqlite_user_version(db_path, CURRENT_WORKSPACE_SCHEMA_VERSION)
            migrated.append(db_name)

    if settings_path.is_file():
        raw_settings = json.loads(settings_path.read_text(encoding="utf-8"))
        clean_settings = UISettings.from_mapping(
            {k: v for k, v in raw_settings.items() if k != "schema_version"}
        )
        UISettingsStore(root).save(clean_settings)
        migrated.append("ui_settings.json")

    _atomic_write_json(
        meta_path,
        {
            "schema_version": CURRENT_WORKSPACE_SCHEMA_VERSION,
            "migrated_from": prev_version,
            "app_version": __version__,
            "updated_at": datetime.now(UTC).isoformat(),
            "simulation_only": True,
        },
    )
    migrated.append("workspace_meta.json")

    return WorkspaceMigrationReport(
        data_dir=root,
        previous_schema_version=prev_version,
        current_schema_version=CURRENT_WORKSPACE_SCHEMA_VERSION,
        already_current=False,
        backup_dir=backup_dir_str,
        migrated_items=tuple(migrated),
    )


def export_offline_bundle(
    source_dir: Path,
    bundle_path: Path,
    *,
    include_paper: bool = True,
    include_research: bool = True,
    include_settings: bool = True,
) -> OfflineBundleReport:
    """Package SQLite stores, verified Parquet snapshots, and UI settings into a zip bundle."""
    root = Path(source_dir)
    if not root.is_dir():
        raise StorageError(f"source workspace not found: {root}")
    out_zip = Path(bundle_path)
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    catalog = SQLiteCatalog(root)
    snapshots = catalog.list_snapshots()
    snapshot_ids = tuple(str(s["id"]) for s in snapshots)

    # Verify every registered snapshot readable & SHA256-intact before bundling.
    for snap in snapshots:
        _ = load_snapshot_candles(catalog, str(snap["id"]))

    db_candidates = ["catalog.sqlite3"]
    if include_paper and (root / "paper_trading.sqlite3").is_file():
        db_candidates.append("paper_trading.sqlite3")
    if include_research and (root / "research_ledger.sqlite3").is_file():
        db_candidates.append("research_ledger.sqlite3")

    manifest_entries: list[dict[str, object]] = []
    total_bytes = 0
    tmp_zip = out_zip.with_name(f".{out_zip.name}.tmp.{os.getpid()}")

    def _write_member(zf_obj: zipfile.ZipFile, rel_path: str, payload: bytes) -> int:
        zf_obj.writestr(rel_path, payload)
        manifest_entries.append(
            {
                "path": rel_path,
                "size_bytes": len(payload),
                "sha256": _sha256_bytes(payload),
            }
        )
        return len(payload)

    with tempfile.TemporaryDirectory() as tmp_dir:
        stage_dir = Path(tmp_dir)
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for db_name in db_candidates:
                src_db = root / db_name
                if src_db.is_file():
                    staged_db = stage_dir / db_name
                    _sqlite_backup(src_db, staged_db)
                    total_bytes += _write_member(zf, db_name, staged_db.read_bytes())

            raw_root = root / "raw"
            if raw_root.is_dir():
                for raw_file in sorted(raw_root.rglob("*")):
                    if raw_file.is_file():
                        rel = _validate_archive_relpath(raw_file.relative_to(root).as_posix())
                        total_bytes += _write_member(zf, rel, raw_file.read_bytes())

            for snap in snapshots:
                rel = _validate_archive_relpath(str(snap["relative_path"]))
                total_bytes += _write_member(zf, rel, (root / rel).read_bytes())

            if include_settings and (root / "ui_settings.json").is_file():
                total_bytes += _write_member(
                    zf, "ui_settings.json", (root / "ui_settings.json").read_bytes()
                )

            if (root / "workspace_meta.json").is_file():
                total_bytes += _write_member(
                    zf, "workspace_meta.json", (root / "workspace_meta.json").read_bytes()
                )

            bundle_manifest = {
                "format_version": 1,
                "schema_version": CURRENT_WORKSPACE_SCHEMA_VERSION,
                "app_version": __version__,
                "created_at": datetime.now(UTC).isoformat(),
                "simulation_only": True,
                "snapshot_ids": list(snapshot_ids),
                "files": manifest_entries,
            }
            zf.writestr(
                "bundle_manifest.json",
                json.dumps(bundle_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            )

    os.replace(tmp_zip, out_zip)
    return OfflineBundleReport(
        bundle_path=out_zip,
        target_dir=None,
        snapshot_ids=snapshot_ids,
        file_count=len(manifest_entries),
        total_bytes=total_bytes,
        sha256_verified=True,
        integrity_verified=True,
    )


def import_offline_bundle(
    bundle_path: Path,
    target_dir: Path,
    *,
    overwrite: bool = False,
) -> OfflineBundleReport:
    """Import a verified offline zip bundle into a clean (or explicitly backed-up) workspace."""
    archive = Path(bundle_path)
    if not archive.is_file():
        raise StorageError(f"offline bundle not found: {archive}")
    target = Path(target_dir)

    if target.exists() and any(target.iterdir()):
        if not overwrite:
            raise StorageError(
                f"target workspace is non-empty ({target}); pass overwrite=True to replace"
            )
        backup_workspace(target, label="pre_offline_import")

    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise StorageError(f"symlinks forbidden in offline bundle: {info.filename}")
            if not info.is_dir():
                _ = _validate_archive_relpath(info.filename)

        try:
            manifest_raw = json.loads(zf.read("bundle_manifest.json").decode("utf-8"))
        except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StorageError(f"missing or invalid bundle_manifest.json: {exc}") from exc

        if not isinstance(manifest_raw, dict) or manifest_raw.get("format_version") != 1:
            raise StorageError("unsupported offline bundle format_version")
        schema_ver = int(manifest_raw.get("schema_version", 1))
        if schema_ver > CURRENT_WORKSPACE_SCHEMA_VERSION:
            raise StorageError(f"offline bundle requires newer schema version {schema_ver}")
        if manifest_raw.get("simulation_only") is False:
            raise ValidationError("offline bundle cannot disable simulation_only safety lock")

        raw_files = manifest_raw.get("files")
        if not isinstance(raw_files, list) or not raw_files:
            raise StorageError("bundle_manifest.json contains no files")

        validated_payloads: list[tuple[str, bytes]] = []
        total_bytes = 0
        for entry in raw_files:
            if not isinstance(entry, dict):
                raise StorageError("invalid file entry in bundle_manifest.json")
            rel = _validate_archive_relpath(str(entry["path"]))
            expected_size = int(entry["size_bytes"])
            expected_sha = str(entry["sha256"])
            try:
                payload = zf.read(rel)
            except KeyError as exc:
                raise StorageError(f"manifest file missing from bundle archive: {rel}") from exc
            if len(payload) != expected_size or _sha256_bytes(payload) != expected_sha:
                raise StorageError(f"SHA256 or size mismatch in offline bundle for {rel}")
            validated_payloads.append((rel, payload))
            total_bytes += len(payload)

    target.mkdir(parents=True, exist_ok=True)
    # Remove any lingering WAL/SHM sidecars if overwriting existing SQLite files.
    for db_name in _SQLITE_DB_FILES:
        for sidecar in (f"{db_name}-wal", f"{db_name}-shm"):
            sidecar_path = target / sidecar
            if sidecar_path.exists():
                sidecar_path.unlink()

    for rel, payload in validated_payloads:
        dest = (target / rel).resolve()
        target_resolved = target.resolve()
        if not dest.is_relative_to(target_resolved):
            raise StorageError(f"unsafe extraction target outside workspace: {rel}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.tmp.{os.getpid()}")
        tmp.write_bytes(payload)
        os.replace(tmp, dest)

    migrate_report = migrate_workspace(target, create_backup=False)
    _ = migrate_report
    recovery = recover_and_verify_workspace(target, clean_orphans=False)
    if not recovery.passed:
        raise StorageError(
            f"imported offline bundle failed integrity audit: {recovery.corrupted_artifacts}"
        )

    snapshot_ids = tuple(str(sid) for sid in manifest_raw.get("snapshot_ids", []))
    return OfflineBundleReport(
        bundle_path=archive,
        target_dir=target,
        snapshot_ids=snapshot_ids,
        file_count=len(validated_payloads),
        total_bytes=total_bytes,
        sha256_verified=True,
        integrity_verified=recovery.passed,
    )


def verify_packaged_qml_resources(wheel_path: Path | None = None) -> QmlResourceReport:
    """Verify all required QML UI entrypoints/components exist in package or built wheel."""
    if wheel_path is not None:
        whl = Path(wheel_path)
        if not whl.is_file():
            raise StorageError(f"wheel archive not found: {whl}")
        with zipfile.ZipFile(whl, "r") as zf:
            names = set(zf.namelist())
        missing = [
            rel
            for rel in _REQUIRED_QML_FILES
            if f"cryptoquanttrading/ui/qml/{rel}" not in names
        ]
        return QmlResourceReport(
            verified=not missing,
            missing_files=tuple(missing),
            checked_files=_REQUIRED_QML_FILES,
            source=str(whl),
        )

    qml_root = resources.files("cryptoquanttrading.ui").joinpath("qml")
    missing = [rel for rel in _REQUIRED_QML_FILES if not qml_root.joinpath(rel).is_file()]
    return QmlResourceReport(
        verified=not missing,
        missing_files=tuple(missing),
        checked_files=_REQUIRED_QML_FILES,
        source=str(qml_root),
    )
