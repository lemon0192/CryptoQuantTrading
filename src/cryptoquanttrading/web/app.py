"""FastAPI application factory, local-host guard, and static SPA serving."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from cryptoquanttrading import __version__
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.ui.catalog_vm import SourceFactory
from cryptoquanttrading.ui.settings import UISettingsStore
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.routers import (
    backtest,
    blind,
    catalog,
    charts,
    cockpit,
    paper,
    phase16,
    research,
    situation,
    system,
    themes,
    ws,
)
from cryptoquanttrading.web.state import WebSession

DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def _extract_hostname(host_header: str) -> str:
    raw = host_header.strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.split(":", 1)[0]


def create_app(
    *,
    config: AppConfig | None = None,
    settings_store: UISettingsStore | None = None,
    catalog_source_factory: SourceFactory | None = None,
    static_dir: Path | None = None,
    allow_test_host: bool = False,
) -> FastAPI:
    """Create the local-only FastAPI application wrapping headless ViewModels."""
    session = WebSession(
        config=config,
        settings_store=settings_store,
        catalog_source_factory=catalog_source_factory,
        allow_live_market=not allow_test_host,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stop = Event()

        def schedule() -> None:
            while not stop.is_set():
                try:
                    session.phase16.reports.catch_up(stop)
                except Exception:
                    logging.getLogger(__name__).exception("Scheduled market report collection failed")
                stop.wait(20)

        thread = Thread(target=schedule, name="cqt-market-reports", daemon=True) if not allow_test_host else None
        if thread:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if thread:
                await asyncio.to_thread(thread.join, 8)
            session.close()

    app = FastAPI(
        title="CryptoQuantTrading 연구 워크스테이션",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.session = session

    allowed_hosts = set(LOCAL_HOSTS)
    if allow_test_host:
        allowed_hosts.add("testserver")

    @app.middleware("http")
    async def enforce_local_host(request: Request, call_next: object) -> object:
        hostname = _extract_hostname(request.headers.get("host", ""))
        if hostname not in allowed_hosts:
            return JSONResponse(
                status_code=403,
                content={
                    "message": "허용되지 않은 접근 주소예요",
                    "detail": "이 화면은 내 컴퓨터(127.0.0.1 / localhost)에서만 열 수 있어요.",
                    "recoverable": False,
                    "code": "FORBIDDEN_HOST",
                },
            )
        return await call_next(request)  # type: ignore[operator]

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.payload())

    for router in (
        system.router,
        ws.router,
        situation.router,
        phase16.router,
        themes.router,
        catalog.router,
        backtest.router,
        charts.router,
        research.router,
        blind.router,
        paper.router,
        cockpit.router,
    ):
        app.include_router(router)

    resolved_static = Path(static_dir) if static_dir is not None else DEFAULT_STATIC_DIR
    assets_dir = resolved_static / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    index_file = resolved_static / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> object:
        if full_path.startswith("api/"):
            return JSONResponse(
                status_code=404,
                content={
                    "message": "요청한 기능을 찾을 수 없어요",
                    "detail": f"존재하지 않는 API 경로입니다: /{full_path}",
                    "recoverable": True,
                    "code": "NOT_FOUND",
                },
            )
        candidate = (resolved_static / full_path).resolve() if full_path else index_file
        if (
            full_path
            and candidate.is_file()
            and candidate.is_relative_to(resolved_static.resolve())
        ):
            return FileResponse(candidate)
        if index_file.is_file():
            return FileResponse(index_file)
        return HTMLResponse(
            status_code=503,
            content=(
                "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
                "<title>CryptoQuantTrading 웹 UI</title></head>"
                "<body style='font-family:sans-serif;background:#0b111a;color:#e5edf7;padding:32px;'>"
                "<h1>웹 화면 빌드가 아직 없어요</h1>"
                "<p>프론트엔드 화면을 먼저 빌드해 주세요: <code>cd web && npm ci && npm run build</code></p>"
                "</body></html>"
            ),
        )

    return app
