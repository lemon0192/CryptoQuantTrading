"""White House Situation Room (PDB) endpoints for 6-Desk Intelligence & VIP Briefings."""

from __future__ import annotations

from fastapi import APIRouter

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.schemas import (
    InspectorateApprovalRequest,
    InspectorateLockRequest,
    SituationAskRequest,
    SituationContextRequest,
    SituationHoldingRequest,
    SituationIntelSubmitRequest,
    SituationWarGameRequest,
    SituationWeightsRequest,
)
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/situation", tags=["situation"])


@router.get("")
def get_situation_room(session: SessionDep) -> dict[str, object]:
    return session.situation_payload()


@router.put("/context")
def update_situation_context(
    body: SituationContextRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.set_context(body.symbol, body.timeframe),
            "관제 종목·시간 단위 변경 실패",
        )


@router.put("/weights")
def update_situation_weights(
    body: SituationWeightsRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.set_weights(
                chart=body.chart,
                anomaly=body.anomaly,
                official=body.official,
                intel=body.intel,
            ),
            "본부별 반영 비중 조정 실패",
        )


@router.post("/refresh", status_code=202)
def refresh_situation_room(session: SessionDep) -> dict[str, object]:
    def _run(token: object, report: object) -> dict[str, object]:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 3, "공개 거래소 최신 시세 및 거래량 감시망 동기화 중...")  # type: ignore[operator]
        with session.lock:
            payload = session.situation_vm.refresh_all()
        report(3, 3, "6개 본부 상호 교차 정제 및 VIP 브리핑 발행 완료")  # type: ignore[operator]
        return {"symbol": payload["symbol"], "timeframe": payload["timeframe"]}

    record = session.tasks.submit(
        "일제 상황 갱신 및 6개 본부 교차 정제",
        "situation_refresh",
        _run,
        on_success=lambda _res: session.situation_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/intel")
def submit_situation_intel(
    body: SituationIntelSubmitRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.submit_intel(
                raw_text=body.raw_text,
                item_type_str=body.item_type,
                speaker_name=body.speaker_name,
                speaker_role=body.speaker_role,
                source_name=body.source_name,
                use_ai=body.use_ai,
            ),
            "발언·첩보 해독 요청 실패",
        )


@router.delete("/intel/{intel_id}")
def delete_situation_intel(
    intel_id: str,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.remove_intel(intel_id),
            "첩보 항목 제외 실패",
        )


@router.post("/ask")
def ask_situation_staff(
    body: SituationAskRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.ask_staff(body.question),
            "참모단 문답 요청 실패",
        )


@router.post("/memo")
def generate_situation_memo(session: SessionDep) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.generate_memo(),
            "비서실장 특별 작전평 생성 실패",
        )


@router.post("/inspectorate/lock")
def lock_inspectorate_forecast(
    body: InspectorateLockRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.lock_current_forecast(
                vip_stance=body.vip_stance,
                horizon_bars=body.horizon_bars,
            ),
            "시나리오 불변 원장 기록 실패",
        )


@router.post("/inspectorate/grade")
def grade_inspectorate_forecasts(session: SessionDep) -> dict[str, object]:
    with session.lock:
        def _run() -> dict[str, object]:
            session.situation_vm.grade_due_forecasts()
            return session.situation_payload()

        return safe_call(_run, "만기 시나리오 자동 채점 실패")


@router.post("/inspectorate/approve")
def approve_inspectorate_proposal(
    body: InspectorateApprovalRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.submit_inspectorate_approval(
                target_type=body.target_type,
                target_id=body.target_id,
                decision=body.decision,
                vip_stance=body.vip_stance,
                memo=body.memo,
            ),
            "VIP 감찰 결재 처리 실패",
        )


@router.post("/wargame")
def run_situation_wargame(
    body: SituationWarGameRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.run_war_game(body.scenario_prompt),
            "가정 전쟁 게임 시뮬레이션 실패",
        )


@router.post("/debate")
def run_situation_debate(session: SessionDep) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.run_staff_debate(),
            "참모 찬반 토론 생성 실패",
        )


@router.post("/holdings")
def upsert_situation_holding(
    body: SituationHoldingRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.upsert_holding(
                symbol=body.symbol,
                weight_pct=body.weight_pct,
                display_name=body.display_name,
                avg_price=body.avg_price,
                memo=body.memo,
            ),
            "보유 종목 등록 실패",
        )


@router.delete("/holdings/{holding_id}")
def delete_situation_holding(
    holding_id: str,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        return safe_call(
            lambda: session.situation_vm.remove_holding(holding_id),
            "보유 종목 삭제 실패",
        )


@router.post("/periodic-reports/catchup")
def catchup_periodic_reports(session: SessionDep) -> dict[str, object]:
    with session.lock:
        def _run() -> dict[str, object]:
            session.situation_vm.catch_up_periodic_reports(is_catchup=True)
            return session.situation_payload()

        return safe_call(_run, "정기 보고 보충 생성 실패")
