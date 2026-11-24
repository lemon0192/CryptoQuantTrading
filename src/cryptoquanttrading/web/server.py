"""Local-only uvicorn server launcher (127.0.0.1 enforced) and smoke check."""

from __future__ import annotations

import socket
import threading
import time
import urllib.error
import urllib.request
import webbrowser

import uvicorn

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.web.app import create_app

ALLOWED_BIND_HOSTS = frozenset({"127.0.0.1", "localhost"})


def validate_bind_host(host: str) -> str:
    clean = host.strip().lower()
    if clean not in ALLOWED_BIND_HOSTS:
        raise ValidationError(
            f"웹 UI 서버는 로컬 주소(127.0.0.1)에만 바인딩할 수 있어요: {host!r}"
        )
    return "127.0.0.1" if clean == "localhost" else clean


def find_free_port(host: str = "127.0.0.1") -> int:
    safe_host = validate_bind_host(host)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((safe_host, 0))
        return int(sock.getsockname()[1])


def run_web_smoke(config: AppConfig | None = None) -> int:
    """Start the web server on an ephemeral 127.0.0.1 port, verify health & sample flow, exit."""
    app = create_app(config=config)
    port = find_free_port("127.0.0.1")
    uv_config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(uv_config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    ready = False
    while time.monotonic() < deadline:
        if server.started:
            try:
                with urllib.request.urlopen(f"{base}/api/health", timeout=2.0) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except urllib.error.URLError:
                pass
        time.sleep(0.05)

    try:
        if not ready:
            raise RuntimeError("웹 서버 스모크 기동 시간 초과")
        with urllib.request.urlopen(f"{base}/api/app", timeout=2.0) as resp:
            if resp.status != 200:
                raise RuntimeError(f"/api/app HTTP {resp.status}")
        return 0
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def launch_web_ui(
    config: AppConfig | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
    smoke_test: bool = False,
) -> int:
    """Launch local FastAPI web workstation on 127.0.0.1 (never public 0.0.0.0)."""
    if smoke_test:
        return run_web_smoke(config=config)

    safe_host = validate_bind_host(host)
    chosen_port = int(port) if port > 0 else find_free_port(safe_host)
    app = create_app(config=config)
    url = f"http://{safe_host}:{chosen_port}"

    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    uvicorn.run(app, host=safe_host, port=chosen_port, log_level="info")
    return 0
