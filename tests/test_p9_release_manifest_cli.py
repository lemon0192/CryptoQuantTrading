"""Tests for P9-G release manifest, tamper detection, and Phase 9 CLI operational commands."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from cryptoquanttrading import __version__
from cryptoquanttrading.release import generate_release_manifest, verify_release_manifest


def _invoke_cli(args: list[str], data_dir: Path) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "CQT_DATA_DIR": str(data_dir),
        "CQT_LOG_DIR": str(data_dir / "logs"),
        "CQT_REQUIRE_STORAGE_DEPS": "1",
        "QT_QPA_PLATFORM": "offscreen",
    }
    return subprocess.run(
        [sys.executable, "-m", "cryptoquanttrading.cli", *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_p9g_release_manifest_generation_and_tamper_detection(tmp_path: Path) -> None:
    src_copy = tmp_path / "pkg_copy"
    real_pkg = Path(__file__).resolve().parents[1] / "src" / "cryptoquanttrading"
    shutil.copytree(
        real_pkg,
        src_copy,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    manifest_file = tmp_path / "release_manifest.json"
    manifest = generate_release_manifest(package_root=src_copy, output_path=manifest_file)
    assert manifest.version == __version__ == "1.0.0"
    assert manifest.simulation_only is True
    assert manifest.file_count > 40
    assert any(e.path == "cli.py" for e in manifest.entries)
    assert any(e.path == "ui/qml/Main.qml" for e in manifest.entries)
    assert all("__pycache__" not in e.path for e in manifest.entries)

    verified = verify_release_manifest(manifest_file, package_root=src_copy)
    assert verified.verified is True
    assert verified.manifest_digest_ok is True
    assert verified.mismatches == ()
    assert verified.missing_files == ()

    # Modify a single character in a packaged module -> tamper detection triggers
    target_mod = src_copy / "__init__.py"
    target_mod.write_text(target_mod.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
    tampered = verify_release_manifest(manifest_file, package_root=src_copy)
    assert tampered.verified is False
    assert "__init__.py" in tampered.mismatches

    # Delete a QML file -> missing file flagged
    (src_copy / "ui" / "qml" / "Main.qml").unlink()
    missing_rep = verify_release_manifest(manifest_file, package_root=src_copy)
    assert missing_rep.verified is False
    assert "ui/qml/Main.qml" in missing_rep.missing_files


def test_p9g_cli_ops_commands_roundtrip(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    sample = _invoke_cli(["sample-workspace", "--bars", "40", "--json"], ws)
    assert sample.returncode == 0, sample.stderr
    sample_data = json.loads(sample.stdout)
    assert sample_data["bar_count"] == 40
    assert sample_data["simulation_only"] is True
    snap_id = sample_data["snapshot_id"]

    rec = _invoke_cli(["verify-recovery", "--json"], ws)
    assert rec.returncode == 0, rec.stderr
    assert json.loads(rec.stdout)["passed"] is True

    mig = _invoke_cli(["migrate", "--json"], ws)
    assert mig.returncode == 0, mig.stderr
    assert json.loads(mig.stdout)["already_current"] is True

    bundle_path = tmp_path / "portable" / "bundle.zip"
    exp = _invoke_cli(["offline-export", str(bundle_path), "--json"], ws)
    assert exp.returncode == 0, exp.stderr
    assert json.loads(exp.stdout)["sha256_verified"] is True

    clean_ws = tmp_path / "clean_pc"
    imp = _invoke_cli(["offline-import", str(bundle_path), "--json"], clean_ws)
    assert imp.returncode == 0, imp.stderr
    assert json.loads(imp.stdout)["integrity_verified"] is True

    queried = _invoke_cli(["query-snapshot", snap_id, "--limit", "10", "--json"], clean_ws)
    assert queried.returncode == 0, queried.stderr
    assert len(json.loads(queried.stdout)["rows"]) == 10

    bench_out = tmp_path / "bench_artifacts"
    bench = _invoke_cli(
        ["benchmark", "--bars", "200", "--timeframe", "15m", "--out-dir", str(bench_out), "--json"],
        ws,
    )
    assert bench.returncode == 0, bench.stderr
    bench_json = json.loads(bench.stdout)
    assert bench_json["bar_count"] == 200
    assert (bench_out / "scale_benchmark.json").is_file()
    assert (bench_out / "scale_benchmark.md").is_file()

    manifest_file = tmp_path / "cli_manifest.json"
    gen = _invoke_cli(["release-manifest", "--out-file", str(manifest_file), "--json"], ws)
    assert gen.returncode == 0, gen.stderr
    assert json.loads(gen.stdout)["version"] == "1.0.0"

    ver = _invoke_cli(["release-manifest", "--verify", str(manifest_file), "--json"], ws)
    assert ver.returncode == 0, ver.stderr
    assert json.loads(ver.stdout)["verified"] is True
