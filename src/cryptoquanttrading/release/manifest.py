"""SHA256 release artifact manifest, tamper verifier, and sample workspace seeder (P9-G)."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptoquanttrading import __version__
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import StorageError, ValidationError
from cryptoquanttrading.release.integrity_audit import (
    DeterministicBatchSource,
    build_deterministic_candles,
)
from cryptoquanttrading.release.migration import migrate_workspace
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui.settings import UISettings, UISettingsStore


@dataclass(frozen=True, slots=True)
class ReleaseManifestEntry:
    """Single packaged source or UI resource entry recorded in the release manifest."""

    path: str
    size_bytes: int
    sha256: str

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
        }


@dataclass(frozen=True, slots=True)
class ReleaseManifest:
    """Immutable SHA256 inventory for CryptoQuantTrading v1.0.0 deliverables."""

    version: str
    generated_at: str
    file_count: int
    manifest_sha256: str
    entries: tuple[ReleaseManifestEntry, ...]
    simulation_only: bool = True

    def as_dict(self) -> dict[str, object]:
        return {
            "version": self.version,
            "generated_at": self.generated_at,
            "file_count": self.file_count,
            "manifest_sha256": self.manifest_sha256,
            "simulation_only": self.simulation_only,
            "entries": [entry.as_dict() for entry in self.entries],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False) + "\n"


@dataclass(frozen=True, slots=True)
class ManifestVerificationReport:
    """Integrity result comparing packaged files on disk against ReleaseManifest."""

    verified: bool
    expected_version: str
    checked_files: int
    manifest_digest_ok: bool
    mismatches: tuple[str, ...]
    missing_files: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "verified": self.verified,
            "expected_version": self.expected_version,
            "checked_files": self.checked_files,
            "manifest_digest_ok": self.manifest_digest_ok,
            "mismatches": list(self.mismatches),
            "missing_files": list(self.missing_files),
        }


def _default_package_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _should_include(path: Path) -> bool:
    if "__pycache__" in path.parts:
        return False
    if path.suffix == ".py":
        return True
    if "static" in path.parts and path.suffix in {".html", ".js", ".css", ".woff", ".woff2", ".svg"}:
        return True
    return False


def _compute_manifest_digest(version: str, entries: tuple[ReleaseManifestEntry, ...]) -> str:
    return canonical_sha256(
        {
            "version": version,
            "simulation_only": True,
            "entries": [entry.as_dict() for entry in entries],
        }
    )


def generate_release_manifest(
    package_root: Path | None = None,
    *,
    version: str | None = None,
    output_path: Path | None = None,
) -> ReleaseManifest:
    """Compute SHA256 release inventory across all source and built web static files."""
    root = _default_package_root() if package_root is None else Path(package_root)
    if not root.is_dir():
        raise StorageError(f"package root directory not found: {root}")
    ver = __version__ if version is None else str(version).strip()
    if not ver:
        raise ValidationError("version cannot be empty")

    entries: list[ReleaseManifestEntry] = []
    for item in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if not item.is_file() or not _should_include(item):
            continue
        rel = item.relative_to(root).as_posix()
        entries.append(
            ReleaseManifestEntry(
                path=rel,
                size_bytes=item.stat().st_size,
                sha256=_sha256_file(item),
            )
        )

    entry_tuple = tuple(sorted(entries, key=lambda e: e.path))
    digest = _compute_manifest_digest(ver, entry_tuple)
    manifest = ReleaseManifest(
        version=ver,
        generated_at=datetime.now(UTC).isoformat(),
        file_count=len(entry_tuple),
        manifest_sha256=digest,
        entries=entry_tuple,
        simulation_only=True,
    )
    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.name}.tmp.{os.getpid()}")
        tmp.write_text(manifest.to_json(), encoding="utf-8")
        os.replace(tmp, out)
    return manifest


def verify_release_manifest(
    manifest_path: Path,
    *,
    package_root: Path | None = None,
) -> ManifestVerificationReport:
    """Verify packaged code & web static files match every SHA256 digest in manifest JSON."""
    mpath = Path(manifest_path)
    if not mpath.is_file():
        raise StorageError(f"release manifest not found: {mpath}")
    root = _default_package_root() if package_root is None else Path(package_root)
    if not root.is_dir():
        raise StorageError(f"package root directory not found: {root}")

    try:
        raw = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"invalid release manifest JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise StorageError("release manifest must be a JSON object")

    ver = str(raw.get("version", ""))
    expected_digest = str(raw.get("manifest_sha256", ""))
    raw_entries = raw.get("entries")
    if not isinstance(raw_entries, list) or not ver or not expected_digest:
        raise StorageError("release manifest missing required fields")

    parsed_entries: list[ReleaseManifestEntry] = []
    mismatches: list[str] = []
    missing: list[str] = []
    root_resolved = root.resolve()

    for item in raw_entries:
        if not isinstance(item, dict):
            raise StorageError("malformed entry in release manifest")
        rel = str(item["path"])
        size = int(item["size_bytes"])
        sha = str(item["sha256"])
        parsed_entries.append(ReleaseManifestEntry(path=rel, size_bytes=size, sha256=sha))
        candidate = (root / rel).resolve()
        if not candidate.is_relative_to(root_resolved):
            mismatches.append(f"unsafe_path:{rel}")
            continue
        if not candidate.is_file():
            missing.append(rel)
            continue
        if candidate.stat().st_size != size or _sha256_file(candidate) != sha:
            mismatches.append(rel)

    recomputed_digest = _compute_manifest_digest(
        ver, tuple(sorted(parsed_entries, key=lambda e: e.path))
    )
    digest_ok = recomputed_digest == expected_digest
    verified = digest_ok and not mismatches and not missing
    return ManifestVerificationReport(
        verified=verified,
        expected_version=ver,
        checked_files=len(parsed_entries),
        manifest_digest_ok=digest_ok,
        mismatches=tuple(mismatches),
        missing_files=tuple(missing),
    )


def seed_sample_workspace(
    target_dir: Path,
    *,
    symbol: str = "BTCUSDT",
    timeframe: Timeframe = Timeframe.HOUR_1,
    bar_count: int = 120,
) -> dict[str, object]:
    """Create a zero-network deterministic sample workspace ready for CLI/UI exploration."""
    if isinstance(bar_count, bool) or bar_count < 30:
        raise ValidationError("bar_count for sample workspace must be >= 30")
    root = Path(target_dir)
    root.mkdir(parents=True, exist_ok=True)
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol.strip().upper())
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = t0 + bar_count * timeframe.duration
    candles = build_deterministic_candles(
        symbol=market.symbol, timeframe=timeframe, count=bar_count, start=t0
    )
    catalog = SQLiteCatalog(root)
    ingest_res = collect(DeterministicBatchSource(candles), catalog, market, timeframe, t0, end)
    snap, _ = create_snapshot(catalog, market, timeframe, t0, end)
    if not (root / "ui_settings.json").exists():
        UISettingsStore(root).save(UISettings())
    mig = migrate_workspace(root, create_backup=False)
    return {
        "data_dir": str(root),
        "symbol": market.symbol,
        "timeframe": timeframe.value,
        "bar_count": bar_count,
        "inserted_candles": ingest_res.inserted_candles,
        "snapshot_id": str(snap["id"]),
        "schema_version": mig.current_schema_version,
        "simulation_only": True,
    }
