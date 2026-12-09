"""White House Situation Room (PDB) endpoints for 6-Desk Intelligence & VIP Briefings."""

from __future__ import annotations

from fastapi import APIRouter

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.schemas import (
    InspectorateApprovalRequest,
    InspectorateLockRequest,
    SituationAskRequest,
    SituationContextRequest,
    SituationIntelSubmitRequest,
    SituationWeightsRequest,
)
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/situation", tags=["situation"])


@router.get("")
def get_situation_room(session: SessionDep) -> dict[str, object]:
    return session.situation_payload()


@router.get("/chart/daily")
def get_daily_chart(symbol: str, session: SessionDep) -> dict[str, object]:
    return session.situation_vm.daily_chart_payload(symbol, lock=session.lock)


@router.get("/live-quote")
def get_live_quote(symbol: str, session: SessionDep) -> dict[str, object]:
    return session.situation_vm.live_quote(symbol)


@router.get("/chart/live")
def get_live_chart(symbol: str, interval: str, session: SessionDep) -> dict[str, object]:
    return session.situation_vm.live_chart_payload(symbol, interval)


@router.post("/chart/annotations")
def generate_chart_annotations(session: SessionDep) -> dict[str, object]:
    with session.lock:
        return safe_call(session.situation_vm.generate_chart_annotations, "차트 근거 해설을 만들지 못했어요.")


@router.get("/korea/disclosures")
def get_korea_disclosures(symbol: str, session: SessionDep, refresh: bool = False) -> dict[str, object]:
    return safe_call(
        lambda: session.situation_vm.korea_desk.disclosures(symbol, force=refresh), "국내 공시 조회 실패",
    )


@router.get("/korea/opening")
def get_korea_opening(session: SessionDep, refresh: bool = False) -> dict[str, object]:
    return safe_call(lambda: session.situation_vm.korea_desk.opening(force=refresh), "한국장 브리핑 조회 실패")


@router.put("/context")
def update_situation_context(
    body: SituationContextRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        payload = safe_call(
            lambda: session.situation_vm.set_context(body.symbol, body.timeframe),
            "관제 종목·시간 단위 변경 실패",
        )
        return {**payload, "market_update_needed": session.situation_vm.context_market_update_needed()}


@router.post("/context/market", status_code=204)
def refresh_context_market(body: SituationContextRequest, session: SessionDep) -> None:
    return session.situation_vm.refresh_context_market(body.symbol, body.timeframe, lock=session.lock)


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
        report(1, 3, "시세와 뉴스를 받아 분석하고 있어요.")  # type: ignore[operator]
        with session.lock:
            payload = session.situation_vm.refresh_all()
        report(3, 3, "관제 자료를 확인했어요.")  # type: ignore[operator]
        return {"symbol": payload["symbol"], "timeframe": payload["timeframe"]}

    record = session.tasks.submit(
        "새 자료 받기",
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
