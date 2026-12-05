"""System, metadata, settings, shared selection, and background task endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cryptoquanttrading import __version__
from cryptoquanttrading.web.connection_checks import SOURCES, check_connection, list_connections
from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.schemas import SelectionUpdateRequest, SettingsUpdateRequest
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "version": __version__,
        "live_trading_enabled": False,
        "simulation_only": True,
    }


@router.get("/app")
def app_info(session: SessionDep) -> dict[str, object]:
    return session.app_metadata()


@router.get("/dashboard")
def get_dashboard(session: SessionDep) -> dict[str, object]:
    return session.dashboard_payload()


@router.get("/settings")
def get_settings(session: SessionDep) -> dict[str, object]:
    return session.settings_payload()


class ConnectionCheckRequest(BaseModel):
    source: str = Field(min_length=1, max_length=32)


@router.get("/settings/connections")
def get_connections(session: SessionDep) -> dict[str, object]:
    return {"sources": list_connections(), "ai": session.situation_vm.ai_connection_stats()}


@router.post("/settings/connections/check")
def run_connection_check(body: ConnectionCheckRequest) -> dict[str, object]:
    if body.source not in SOURCES:
        raise HTTPException(status_code=404, detail="등록된 연결이 아니에요.")
    return check_connection(body.source)


@router.put("/settings")
def put_settings(
    body: SettingsUpdateRequest,
    session: SessionDep,
) -> dict[str, object]:
    return safe_call(
        lambda: session.update_settings(
            theme_variant=body.theme_variant,
            font_scale=body.font_scale,
            high_contrast=body.high_contrast,
            reduce_motion=body.reduce_motion,
            active_tab=body.active_tab,
            sidebar_collapsed=body.sidebar_collapsed,
        ),
        "화면 설정 저장 오류",
    )


@router.get("/selection")
def get_selection(session: SessionDep) -> dict[str, object]:
    return session.selection_payload()


@router.put("/selection")
def put_selection(
    body: SelectionUpdateRequest,
    session: SessionDep,
) -> dict[str, object]:
    return safe_call(
        lambda: session.update_selection(
            selected_snapshot_id=body.selected_snapshot_id,
            active_tab=body.active_tab,
            active_tab_index=body.active_tab_index,
            cockpit_mode=body.cockpit_mode,
        ),
        "작업 상태 전환 오류",
    )


@router.get("/tasks")
def list_tasks(session: SessionDep) -> dict[str, object]:
    return {"tasks": [t.as_dict() for t in session.tasks.list()]}


@router.get("/tasks/{task_id}")
def get_task(task_id: str, session: SessionDep) -> dict[str, object]:
    return session.tasks.get(task_id).as_dict()


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str, session: SessionDep) -> dict[str, object]:
    return session.tasks.cancel(task_id).as_dict()
