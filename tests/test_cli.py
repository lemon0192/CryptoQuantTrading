"""Test public CLI in a subprocess to catch packaging and stdout issues."""

import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def invoke(args: list[str], tmp_path: Path, extra_env: dict[str, str] | None = None):
    env = os.environ.copy()
    env.update({
        "PYTHONPATH": str(PROJECT_ROOT / "src"),
        "CQT_DATA_DIR": str(tmp_path / "my_data"),
        "CQT_LOG_DIR": str(tmp_path / "my_data" / "logs"),
        "CQT_LOG_LEVEL": "INFO", "CQT_JSON_LOGS": "false",
    })
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "cryptoquanttrading", *args],
        capture_output=True, text=True, env=env, cwd=PROJECT_ROOT, check=False,
    )


def test_version(tmp_path: Path) -> None:
    result = invoke(["version"], tmp_path)
    assert result.returncode == 0
    assert result.stdout.strip() == "1.0.0"


def test_doctor_does_not_write_files(tmp_path: Path) -> None:
    result = invoke(["doctor", "--json"], tmp_path)
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["phase"] == 10
    assert report["live_trading_enabled"] is False
    assert report["python_supported"] is True
    assert report["web_ui_available"] is True
    assert "pyside6_available" not in report
    assert not (tmp_path / "my_data").exists()


def test_init_is_repeatable(tmp_path: Path) -> None:
    for _ in range(2):
        result = invoke(["init", "--json"], tmp_path)
        assert result.returncode == 0
        assert json.loads(result.stdout)["initialized"] is True
    assert (tmp_path / "my_data" / "logs" / "cqt.log").is_file()


def test_bad_configuration_gives_machine_readable_error(tmp_path: Path) -> None:
    result = invoke(["doctor", "--json"], tmp_path, {"CQT_LOG_LEVEL": "INVALID"})
    assert result.returncode == 2
    error = json.loads(result.stderr)
    assert error["code"] == "CONFIG_ERROR"
    assert result.stdout == ""
