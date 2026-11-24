"""⑥ Paper trading & RiskGate safety monitor endpoints (simulation-only)."""

from __future__ import annotations

from fastapi import APIRouter

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.schemas import (
    PaperClearEmergencyRequest,
    PaperEmergencyStopRequest,
    PaperModeRequest,
    PaperOutageRequest,
    PaperStepRequest,
)
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/paper", tags=["paper"])


@router.get("/state")
def get_paper_state(session: SessionDep) -> dict[str, object]:
    return session.paper_state_payload()


@router.put("/mode")
def set_coordinator_mode(
    body: PaperModeRequest,
    session: SessionDep,
) -> dict[str, object]:
    safe_call(lambda: session.paper_vm.set_coordinator_mode(body.mode), "잘못된 코디네이터 모드")
    return session.paper_state_payload()


@router.post("/emergency-stop")
def trigger_emergency_stop(
    body: PaperEmergencyStopRequest,
    session: SessionDep,
) -> dict[str, object]:
    safe_call(lambda: session.paper_vm.trigger_emergency_stop(body.reason), "비상 정지 오류")
    return session.paper_state_payload()


@router.post("/emergency-stop/clear")
def clear_emergency_stop(
    body: PaperClearEmergencyRequest,
    session: SessionDep,
) -> dict[str, object]:
    safe_call(lambda: session.paper_vm.clear_emergency_stop(body.operator_id), "비상 정지 해제 거부됨")
    return session.paper_state_payload()


@router.post("/step", status_code=202)
def step_paper(
    body: PaperStepRequest,
    session: SessionDep,
) -> dict[str, object]:
    snap_id = body.snapshot_id.strip() or session.selected_snapshot_id
    if not snap_id:
        raise ApiError(
            400,
            "스냅샷 미선택",
            "모의투자를 진행하려면 먼저 스냅샷을 선택해 주세요.",
        )

    def _run(token: object, report: object) -> list[dict[str, object]]:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, f"위험 통제(RiskGate) 점검 및 모의 체결 중 ({snap_id})...")  # type: ignore[operator]
        return session.paper_vm.step_snapshot_cycles(
            snapshot_id=snap_id,
            max_steps=int(body.max_steps),
            simulated_data_lag_seconds=int(body.simulated_lag_seconds),
        )

    def _done(rows: list[dict[str, object]]) -> dict[str, object]:
        return {"step_rows": rows, "state": session.paper_state_payload()}

    record = session.tasks.submit("모의투자 1봉 진행", "paper_step", _run, on_success=_done)
    return {"task": record.as_dict()}


@router.post("/outage-simulation")
def simulate_outage(
    body: PaperOutageRequest,
    session: SessionDep,
) -> dict[str, object]:
    safe_call(
        lambda: session.paper_vm.record_outage_event(
            source_name=body.source_name,
            reason=body.reason,
        ),
        "장애 폴백 기록 오류",
    )
    return session.paper_state_payload()
