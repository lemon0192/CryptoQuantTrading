"""Structured, local-only workflow for Phase 16; no order or account endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/situation/desk", tags=["situation-desk"])


class ReportAnalysisInput(BaseModel):
    slot: str = Field(min_length=8, max_length=100)


class ExerciseInput(BaseModel):
    preset: str = Field(min_length=1, max_length=40)
    symbol: str | None = Field(default=None, max_length=20)
    timeframe: str | None = Field(default=None, max_length=10)


class HoldingInput(BaseModel):
    quantity: str = Field(min_length=1, max_length=21)


@router.get("/reports")
def list_reports(session: SessionDep) -> dict:
    return session.phase16.reports.payload()


@router.post("/reports/analysis")
def analyze_report(body: ReportAnalysisInput, session: SessionDep) -> dict:
    return safe_call(lambda: session.phase16.report_analysis(body.slot), "정기 보고 해설 실패")


@router.get("/exercises")
def list_exercises(session: SessionDep) -> dict:
    return session.phase16.exercises()


@router.post("/exercises", status_code=201)
def run_exercise(body: ExerciseInput, session: SessionDep) -> dict:
    def run() -> dict:
        vm = session.situation_vm
        if body.symbol not in (None, vm.symbol) or body.timeframe not in (None, vm.timeframe.value):
            raise ValidationError("관제 대상 또는 시간 단위가 바뀌었어요. 새 선택을 확인한 뒤 다시 실행해 주세요.")
        return session.phase16.save_exercise(vm.run_market_exercise(body.preset, as_of=datetime.now(UTC)))

    with session.lock:
        return safe_call(run, "시장 가정 실험 실패")


@router.post("/exercises/{exercise_id}/debate")
def debate(exercise_id: str, session: SessionDep) -> dict:
    return safe_call(lambda: session.phase16.debate(exercise_id), "참모 토론 실패")


@router.get("/holdings")
def holdings(session: SessionDep) -> dict:
    return session.phase16.holdings()


@router.put("/holdings/{symbol}")
def save_holding(symbol: str, body: HoldingInput, session: SessionDep) -> dict:
    return safe_call(lambda: session.phase16.set_holding(symbol, body.quantity), "보유 수량 저장 실패")


@router.delete("/holdings/{symbol}")
def remove_holding(symbol: str, session: SessionDep) -> dict:
    return safe_call(lambda: session.phase16.remove_holding(symbol), "보유 기록 제거 실패")


@router.post("/holdings/refresh")
def refresh_holdings(session: SessionDep) -> dict:
    return safe_call(session.phase16.refresh_holdings, "보유 시세 갱신 실패")
