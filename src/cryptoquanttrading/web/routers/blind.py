"""⑤ Blind replay endpoints with strict causal cutoffs (no future bars in payload)."""

from __future__ import annotations

from fastapi import APIRouter

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.schemas import BlindPredictionRequest, BlindStartRequest
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/blind", tags=["blind"])


@router.get("/session")
def get_blind_session(session: SessionDep) -> dict[str, object]:
    return session.serialize_blind_state()


@router.post("/sessions")
def start_blind_session(
    body: BlindStartRequest,
    session: SessionDep,
) -> dict[str, object]:
    snap_id = body.snapshot_id.strip() or session.selected_snapshot_id
    if not snap_id:
        raise ApiError(
            400,
            "스냅샷 미선택",
            "블라인드 훈련을 시작하려면 먼저 스냅샷을 선택해 주세요.",
        )

    def _op() -> dict[str, object]:
        state = session.blind_vm.start_session(
            snapshot_id=snap_id,
            initial_revealed_bars=int(body.initial_bars),
            blind_mode=bool(body.blind_mode),
            blind_label=body.blind_label,
            require_prediction_before_reveal=True,
        )
        with session.lock:
            session.blind_state = state
        return session.serialize_blind_state(state)

    return safe_call(_op, "블라인드 훈련 시작 실패")


@router.post("/predictions")
def lock_prediction(
    body: BlindPredictionRequest,
    session: SessionDep,
) -> dict[str, object]:
    def _op() -> dict[str, object]:
        state = session.blind_vm.lock_prediction(
            forecast_id=body.forecast_id,
            up_prob_text=body.up_prob,
            down_prob_text=body.down_prob,
            flat_prob_text=body.flat_prob,
            invalidation=body.invalidation,
            rationale=body.rationale,
        )
        with session.lock:
            session.blind_state = state
        return session.serialize_blind_state(state)

    return safe_call(_op, "예측 잠금 거부됨")


@router.post("/reveal")
def reveal_next_bar(session: SessionDep) -> dict[str, object]:
    def _op() -> dict[str, object]:
        state = session.blind_vm.reveal_next_bar()
        with session.lock:
            session.blind_state = state
        return session.serialize_blind_state(state)

    return safe_call(_op, "예측 잠금 전 다음 봉 공개 차단")
