"""Safety contract tests for the web backend: purity, binding, secrets, no live orders."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.release.integrity_audit import audit_codebase_invariants
from cryptoquanttrading.web.app import create_app
from cryptoquanttrading.web.server import run_web_smoke, validate_bind_host


def test_codebase_invariants_pass_with_web_package() -> None:
    report = audit_codebase_invariants()
    assert report.passed, f"Invariants failed: {report.findings}"
    assert report.simulation_safety_verified is True


def test_no_live_order_routes_or_pyside_import_in_web_package() -> None:
    app = create_app(allow_test_host=True)
    paths = [getattr(route, "path", "") for route in app.routes]
    joined = "\n".join(paths).lower()
    for forbidden in ("order", "live_trading", "live-trading", "trade/execute"):
        assert forbidden not in joined

    web_root = Path(__file__).resolve().parents[1] / "src" / "cryptoquanttrading" / "web"
    for py_file in web_root.rglob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "PySide6" not in src and "PyQt" not in src

    loaded_web_mods = [name for name in sys.modules if name.startswith("cryptoquanttrading.web")]
    assert loaded_web_mods


def test_bind_host_is_locked_to_loopback() -> None:
    assert validate_bind_host("127.0.0.1") == "127.0.0.1"
    assert validate_bind_host("localhost") == "127.0.0.1"
    for bad in ("0.0.0.0", "192.168.0.10", "::", ""):
        with pytest.raises(ValidationError):
            validate_bind_host(bad)


def test_external_host_header_is_rejected(tmp_path: Path) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "host_guard")})
    app = create_app(config=cfg, allow_test_host=False)
    with TestClient(app) as tc:
        ok = tc.get("/api/health", headers={"Host": "127.0.0.1:8765"})
        assert ok.status_code == 200
        blocked = tc.get("/api/health", headers={"Host": "evil.example.com"})
        assert blocked.status_code == 403


def test_llm_secret_is_never_exposed_in_responses(tmp_path: Path) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "secret_check")})
    app = create_app(config=cfg, allow_test_host=True)
    secret_value = "sk-super-secret-plaintext-value-9999"
    with TestClient(app) as tc:
        put_resp = tc.put(
            "/api/cockpit/llm-config",
            json={
                "provider": "openai",
                "model_name": "gpt-4o-mini",
                "endpoint_url": "",
                "llm_secret": secret_value,
            },
        )
        assert put_resp.status_code == 202
        tid = put_resp.json()["task"]["task_id"]
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            t_resp = tc.get(f"/api/tasks/{tid}").json()
            if t_resp["status"] in {"succeeded", "failed", "cancelled"}:
                assert secret_value not in json.dumps(t_resp)
                break
            time.sleep(0.03)

        cockpit_resp = tc.get("/api/cockpit")
        assert cockpit_resp.status_code == 200
        body = cockpit_resp.text
        assert secret_value not in body
        llm_summary = cockpit_resp.json()["summary"]["llm"]
        assert llm_summary["has_key"] is True
        assert llm_summary["masked_key"] != secret_value


def test_web_smoke_starts_and_shuts_down(tmp_path: Path) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "smoke")})
    assert run_web_smoke(config=cfg) == 0
