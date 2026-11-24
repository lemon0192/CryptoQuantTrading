"""③ Charts & strategy comparison endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/charts", tags=["charts"])


@router.get("/runs/{run_id}")
def get_run_chart(
    run_id: str,
    session: SessionDep,
    window_start: int | None = Query(default=None),
    window_end: int | None = Query(default=None),
    max_bars: int = Query(default=240, ge=20, le=2000),
) -> dict[str, object]:
    return safe_call(
        lambda: session.chart_payload(
            run_id,
            window_start=window_start,
            window_end=window_end,
            max_bars=max_bars,
        ),
        "차트 데이터 생성 실패",
    )


@router.get("/comparison")
def compare_runs(
    session: SessionDep,
    run_ids: str | None = Query(default=None),
) -> dict[str, object]:
    ids = [part.strip() for part in run_ids.split(",") if part.strip()] if run_ids else None
    return session.comparison_payload(ids)
