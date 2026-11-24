"""⑦ Macro Cockpit endpoints (optional companion mode; LLM key is write-only)."""

from __future__ import annotations

from fastapi import APIRouter

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.schemas import (
    CockpitAutoWeightRequest,
    CockpitContextRequest,
    CockpitCopilotRequest,
    CockpitFeedFilterRequest,
    CockpitIntelRequest,
    CockpitLlmConfigRequest,
    CockpitWeightsRequest,
)
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/cockpit", tags=["cockpit"])


@router.get("")
def get_cockpit(session: SessionDep) -> dict[str, object]:
    return session.cockpit_payload()


@router.put("/context")
def set_context(
    body: CockpitContextRequest,
    session: SessionDep,
) -> dict[str, object]:
    safe_call(
        lambda: session.cockpit_vm.set_global_context(body.symbol, body.timeframe),
        "종목/봉 설정 오류",
    )
    return session.cockpit_payload()


@router.put("/feed-filter")
def set_feed_filter(
    body: CockpitFeedFilterRequest,
    session: SessionDep,
) -> dict[str, object]:
    with session.lock:
        session.cockpit_feed_filter = body.domain_filter.strip().lower() or "all"
    return session.cockpit_payload()


@router.put("/weights")
def set_weights(
    body: CockpitWeightsRequest,
    session: SessionDep,
) -> dict[str, object]:
    safe_call(
        lambda: session.cockpit_vm.set_weights(
            body.liquidity,
            body.diplomacy,
            body.news,
            body.market,
        ),
        "가중치 설정 오류",
    )
    return session.cockpit_payload()


@router.put("/auto-weight", status_code=202)
def set_auto_weight(
    body: CockpitAutoWeightRequest,
    session: SessionDep,
) -> dict[str, object]:
    def _run(token: object, report: object) -> object:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, "가중치 모드 전환 및 AI 맥락 재계산 중...")  # type: ignore[operator]
        return session.cockpit_vm.set_auto_weight_mode(bool(body.enabled))

    record = session.tasks.submit(
        "매크로 가중치 모드 전환",
        "cockpit_auto_weight",
        _run,
        on_success=lambda _v: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/feeds/refresh", status_code=202)
def refresh_feeds(session: SessionDep) -> dict[str, object]:
    def _run(token: object, report: object) -> int:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 2, "무료 공개 RSS · FRED 유동성 지표 수집 중...")  # type: ignore[operator]
        snap = session.cockpit_vm.collect_macro_feeds()
        report(2, 2, "AI 맥락 재해석 완료")  # type: ignore[operator]
        return len(snap.items)

    record = session.tasks.submit(
        "매크로 RSS·유동성 자동 수집",
        "cockpit_feeds",
        _run,
        on_success=lambda _c: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/candles/fetch", status_code=202)
def fetch_candles(session: SessionDep) -> dict[str, object]:
    def _run(token: object, report: object) -> int:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, f"Bybit에서 {session.cockpit_vm.symbol} 최신 시세 불러오는 중...")  # type: ignore[operator]
        return session.cockpit_vm.fetch_live_candles()

    record = session.tasks.submit(
        f"{session.cockpit_vm.symbol} 실시간 캔들 갱신",
        "cockpit_candles",
        _run,
        on_success=lambda _c: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/intel", status_code=202)
def add_intel(
    body: CockpitIntelRequest,
    session: SessionDep,
) -> dict[str, object]:
    clean = body.summary.strip()
    if not clean:
        raise ApiError(400, "내용 없음", "첩보 또는 뉴스 문장을 입력해 주세요.")

    def _run(token: object, report: object) -> object:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, "새 정보·첩보 반영 및 AI 맥락 판독 중...")  # type: ignore[operator]
        return session.cockpit_vm.add_user_intel(
            summary=clean,
            domain_text=body.domain,
            is_rumor=bool(body.is_rumor),
            direction_text=body.direction,
        )

    record = session.tasks.submit(
        "첩보 등록 및 AI 재분석",
        "cockpit_intel",
        _run,
        on_success=lambda _i: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.put("/llm-config", status_code=202)
def configure_llm(
    body: CockpitLlmConfigRequest,
    session: SessionDep,
) -> dict[str, object]:
    def _run(token: object, report: object) -> dict[str, object]:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, f"AI 엔진({body.provider}) 설정 저장 및 맥락 재분석 중...")  # type: ignore[operator]
        return session.cockpit_vm.configure_llm(
            provider_text=body.provider,
            model_name=body.model_name,
            endpoint_url=body.endpoint_url,
            llm_secret=body.llm_secret,
        )

    # Response uses cockpit_payload(), which exposes masked_summary() only — never plaintext secrets.
    record = session.tasks.submit(
        "AI 모델 · API 키 적용",
        "cockpit_llm",
        _run,
        on_success=lambda _cfg: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/copilot", status_code=202)
def ask_copilot(
    body: CockpitCopilotRequest,
    session: SessionDep,
) -> dict[str, object]:
    clean = body.question.strip()
    if not clean:
        raise ApiError(400, "질문 필요", "AI 참모에게 보낼 질문을 입력해 주세요.")

    def _run(token: object, report: object) -> str:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, "AI 참모가 매크로 맥락을 답변하는 중...")  # type: ignore[operator]
        return session.cockpit_vm.ask_copilot(clean)

    record = session.tasks.submit(
        "AI 참모 질문",
        "cockpit_copilot",
        _run,
        on_success=lambda _ans: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/verdict/recompute", status_code=202)
def recompute_verdict(session: SessionDep) -> dict[str, object]:
    def _run(token: object, report: object) -> object:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, "AI 매크로 맥락 재해석 중...")  # type: ignore[operator]
        return session.cockpit_vm.recompute_verdict(use_llm=True)

    record = session.tasks.submit(
        "AI 맥락 판단 생성",
        "cockpit_verdict",
        _run,
        on_success=lambda _v: session.cockpit_payload(),
    )
    return {"task": record.as_dict()}


@router.post("/apply-weight")
def apply_recommended_weight(session: SessionDep) -> dict[str, object]:
    safe_call(lambda: session.cockpit_vm.apply_recommended_weight(), "추천 비중 반영 오류")
    return session.cockpit_payload()


@router.post("/step-bar")
def step_simulated_bar(session: SessionDep) -> dict[str, object]:
    safe_call(lambda: session.cockpit_vm.step_simulated_bar(), "가상 시뮬레이션 오류")
    return session.cockpit_payload()


@router.post("/emergency-toggle")
def toggle_emergency(session: SessionDep) -> dict[str, object]:
    if session.paper_vm.risk_gate.is_emergency_stop_active:
        safe_call(
            lambda: session.paper_vm.clear_emergency_stop("human_risk_owner"),
            "비상 정지 해제 거부됨",
        )
    else:
        safe_call(
            lambda: session.paper_vm.trigger_emergency_stop("상황실 수동 비상 정지"),
            "비상 정지 오류",
        )
    return session.cockpit_payload()
