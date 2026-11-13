"""Crash recovery, orphan temp cleanup, and workspace storage integrity verification (P9-B)."""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from cryptoquanttrading.core.paper import ForwardPaperEngine
from cryptoquanttrading.errors import StorageError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.paper_store import PaperStore
from cryptoquanttrading.ui.settings import UISettingsStore


@dataclass(frozen=True, slots=True)
class RecoveryAuditReport:
    """Structured result of post-crash recovery and integrity audit."""

    data_dir: str
    cleaned_temp_files: tuple[str, ...]
    verified_raw_files: int
    verified_snapshots: int
    verified_paper_accounts: int
    sqlite_integrity_ok: bool
    corrupted_artifacts: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return self.sqlite_integrity_ok and len(self.corrupted_artifacts) == 0

    def as_dict(self) -> dict[str, object]:
        return {
            "data_dir": self.data_dir,
            "passed": self.passed,
            "cleaned_temp_files": list(self.cleaned_temp_files),
            "verified_raw_files": self.verified_raw_files,
            "verified_snapshots": self.verified_snapshots,
            "verified_paper_accounts": self.verified_paper_accounts,
            "sqlite_integrity_ok": self.sqlite_integrity_ok,
            "corrupted_artifacts": list(self.corrupted_artifacts),
            "warnings": list(self.warnings),
        }


def _sqlite_integrity_ok(db_path: Path) -> bool:
    if not db_path.is_file():
        return True
    try:
        con = sqlite3.connect(db_path, timeout=15)
        try:
            row = con.execute("PRAGMA integrity_check(1)").fetchone()
            return row is not None and str(row[0]).lower() == "ok"
        finally:
            con.close()
    except sqlite3.Error:
        return False


def _cleanup_orphan_temps(root: Path) -> tuple[str, ...]:
    patterns = (
        root / "snapshots" / ".snapshot-*.parquet",
        root / "raw" / "bybit" / ".stage-*",
    )
    removed: list[str] = []
    # Fixed candidate globs across known atomic write targets
    for sub_dir, glob_pat in (
        (root / "snapshots", ".snapshot-*.parquet"),
        (root / "raw" / "bybit", ".stage-*"),
        (root, "*.tmp"),
    ):
        if sub_dir.is_dir():
            for candidate in sorted(sub_dir.glob(glob_pat)):
                if candidate.is_file():
                    candidate.unlink(missing_ok=True)
                    removed.append(str(candidate.relative_to(root)).replace("\\", "/"))
    _ = patterns
    return tuple(removed)


def recover_and_verify_workspace(
    data_dir: Path,
    *,
    clean_orphans: bool = True,
) -> RecoveryAuditReport:
    """Clean crash-orphan temp files and verify SHA256, SQLite, and PaperStore digests."""
    root = Path(data_dir)
    if not root.exists():
        return RecoveryAuditReport(
            data_dir=str(root),
            cleaned_temp_files=(),
            verified_raw_files=0,
            verified_snapshots=0,
            verified_paper_accounts=0,
            sqlite_integrity_ok=True,
            corrupted_artifacts=(),
            warnings=("workspace directory does not exist yet",),
        )

    cleaned: tuple[str, ...] = _cleanup_orphan_temps(root) if clean_orphans else ()
    corrupted: list[str] = []
    warnings: list[str] = []

    sqlite_ok = True
    for db_name in ("catalog.sqlite3", "research_ledger.sqlite3", "paper_trading.sqlite3"):
        db_file = root / db_name
        if db_file.is_file() and not _sqlite_integrity_ok(db_file):
            sqlite_ok = False
            corrupted.append(f"sqlite_integrity_failed:{db_name}")

    verified_raw = 0
    verified_snaps = 0
    catalog_db = root / "catalog.sqlite3"
    if catalog_db.is_file() and sqlite_ok:
        try:
            cat = SQLiteCatalog(root)
            with cat._connect() as con:
                raw_rows = con.execute(
                    "SELECT id, relative_path, payload_sha256 FROM raw_pages"
                ).fetchall()
            for raw_id, rel_path, expected_sha in raw_rows:
                target = (root / str(rel_path)).resolve()
                if not target.is_relative_to(root.resolve()) or not target.is_file():
                    corrupted.append(f"missing_raw:{raw_id}")
                    continue
                actual = hashlib.sha256(target.read_bytes()).hexdigest()
                if actual != str(expected_sha):
                    corrupted.append(f"raw_sha256_mismatch:{raw_id}")
                else:
                    verified_raw += 1

            snap_rows = cat.list_snapshots()
            registered_snap_paths = set()
            snap_base = cat.snapshot_dir.resolve()
            for rec in snap_rows:
                sid = str(rec["id"])
                target = (root / str(rec["relative_path"])).resolve()
                if not target.is_relative_to(snap_base) or target.suffix != ".parquet":
                    corrupted.append(f"unsafe_snapshot_path:{sid}")
                    continue
                registered_snap_paths.add(target)
                if not target.is_file():
                    corrupted.append(f"missing_snapshot:{sid}")
                    continue
                actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
                if actual_sha != str(rec["parquet_sha256"]):
                    corrupted.append(f"snapshot_sha256_mismatch:{sid}")
                else:
                    verified_snaps += 1

            if cat.snapshot_dir.is_dir():
                for pq_file in sorted(cat.snapshot_dir.glob("*.parquet")):
                    if pq_file.resolve() not in registered_snap_paths:
                        warnings.append(f"unregistered_snapshot_file:{pq_file.name}")
        except (StorageError, sqlite3.Error, OSError) as exc:
            corrupted.append(f"catalog_verification_error:{exc}")

    verified_accounts = 0
    paper_db = root / "paper_trading.sqlite3"
    if paper_db.is_file() and sqlite_ok:
        try:
            pstore = PaperStore(root)
            with pstore._connect() as con:
                accounts = [
                    str(r[0])
                    for r in con.execute("SELECT account_id FROM paper_checkpoints").fetchall()
                ]
                dup_groups = con.execute(
                    """
                    SELECT account_id, bar_open_time, COUNT(*) c
                    FROM paper_step_audits
                    GROUP BY account_id, bar_open_time
                    HAVING c > 1
                    """
                ).fetchall()
                if dup_groups:
                    corrupted.append("paper_duplicate_audit_keys")
            for acct in accounts:
                cp = pstore.load_checkpoint(acct)
                restored = ForwardPaperEngine.restore(cp)
                if restored.state_digest() != cp.state_digest:
                    corrupted.append(f"paper_digest_mismatch:{acct}")
                else:
                    verified_accounts += 1
        except (StorageError, sqlite3.Error) as exc:
            corrupted.append(f"paper_recovery_error:{exc}")

    settings_file = root / "ui_settings.json"
    if settings_file.is_file():
        _, err = UISettingsStore(root).load_or_default()
        if err is not None:
            warnings.append(f"ui_settings_fallback:{err}")

    return RecoveryAuditReport(
        data_dir=str(root),
        cleaned_temp_files=cleaned,
        verified_raw_files=verified_raw,
        verified_snapshots=verified_snaps,
        verified_paper_accounts=verified_accounts,
        sqlite_integrity_ok=sqlite_ok,
        corrupted_artifacts=tuple(corrupted),
        warnings=tuple(warnings),
    )
