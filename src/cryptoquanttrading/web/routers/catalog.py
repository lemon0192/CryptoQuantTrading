"""① Data catalog endpoints: snapshots, quality check, exchange collect, sample data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.schemas import CatalogCollectRequest, CatalogQualityRequest
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/snapshots")
def list_snapshots(session: SessionDep) -> dict[str, object]:
    return {
        "snapshots": session.catalog_vm.list_snapshots(),
        "snapshot_choices": session.snapshot_choices(),
        "selected_snapshot_id": session.selected_snapshot_id,
        "quality_summary_text": session.last_quality_text,
    }


@router.get("/preset-range")
def preset_range(days: int = Query(default=7, ge=1, le=365)) -> dict[str, str]:
    safe_days = max(1, min(365, int(days)))
    end_dt = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start_dt = end_dt - timedelta(days=safe_days)
    return {
        "start": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


@router.post("/quality", status_code=202)
def inspect_quality(
    body: CatalogQualityRequest,
    session: SessionDep,
) -> dict[str, object]:
    def _run(_token: object, report: object) -> dict[str, object]:
        report(1, 1, "시세 구간의 누락·품질 상태를 점검하는 중입니다")  # type: ignore[operator]
        return session.catalog_vm.inspect_quality(
            symbol=body.symbol,
            timeframe=body.timeframe,
            start_iso=body.start_iso,
            end_iso=body.end_iso,
        )

    def _done(payload: dict[str, object]) -> dict[str, object]:
        status_ko = "품질 통과" if payload["complete"] else "결측 봉 발견"
        text = (
            f"{status_ko} · 기대 {payload['expected_count']}봉 · "
            f"실제 {payload['actual_count']}봉 · 결측 {payload['missing_count']}봉"
        )
        with session.lock:
            session.last_quality_summary = payload
            session.last_quality_text = text
        return {"quality": payload, "quality_summary_text": text}

    record = session.tasks.submit("시세 품질 점검", "catalog_quality", _run, on_success=_done)
    return {"task": record.as_dict()}


@router.post("/collect", status_code=202)
def collect_and_snapshot(
    body: CatalogCollectRequest,
    session: SessionDep,
) -> dict[str, object]:
    def _run(token: object, report: object) -> dict[str, object]:
        return session.catalog_vm.collect_and_snapshot(
            symbol=body.symbol,
            timeframe=body.timeframe,
            start_iso=body.start_iso,
            end_iso=body.end_iso,
            create_frozen_snapshot=True,
            allow_gaps=body.allow_gaps,
            token=token,  # type: ignore[arg-type]
            progress_cb=report,  # type: ignore[arg-type]
        )

    def _done(payload: dict[str, object]) -> dict[str, object]:
        q = payload["quality"]
        snap_id = str(payload.get("snapshot_id", ""))
        status_ko = "품질 통과" if q["complete"] else "결측 포함"
        text = (
            f"스냅샷 {snap_id} · {status_ko} · "
            f"신규 저장 {payload['inserted_candles']}봉 · 결측 {q['missing_count']}봉"
        )
        preview_rows: list[dict[str, object]] = []
        if snap_id:
            preview = session.catalog_vm.query_snapshot(snap_id, limit=20)
            preview_rows = list(preview["rows"])
        with session.lock:
            if snap_id:
                session.selected_snapshot_id = snap_id
            session.last_quality_text = text
        return {
            "snapshot_id": snap_id,
            "quality_summary_text": text,
            "preview_rows": preview_rows,
            "result": payload,
        }

    record = session.tasks.submit(
        "시세 수집 · 스냅샷 생성",
        "catalog_collect",
        _run,
        on_success=_done,
    )
    return {"task": record.as_dict()}


@router.post("/sample-snapshot", status_code=202)
def create_sample_snapshot(session: SessionDep) -> dict[str, object]:
    def _run(token: object, report: object) -> dict[str, object]:
        token.raise_if_cancelled()  # type: ignore[attr-defined]
        report(1, 1, "오프라인 샘플 시세(SAMPLEUSDT · 1시간봉)를 만드는 중입니다")  # type: ignore[operator]
        return session.catalog_vm.create_sample_snapshot()

    def _done(payload: dict[str, object]) -> dict[str, object]:
        snap_id = str(payload.get("snapshot_id", ""))
        text = (
            f"샘플 스냅샷 {snap_id} · 총 {payload['row_count']}봉 · "
            "오프라인 결정적 데이터(실제 시세 아님)"
        )
        preview_rows: list[dict[str, object]] = []
        if snap_id:
            preview = session.catalog_vm.query_snapshot(snap_id, limit=20)
            preview_rows = list(preview["rows"])
        with session.lock:
            if snap_id:
                session.selected_snapshot_id = snap_id
            session.last_quality_text = text
        return {
            "snapshot_id": snap_id,
            "quality_summary_text": text,
            "preview_rows": preview_rows,
            "result": payload,
        }

    record = session.tasks.submit(
        "샘플 데이터 생성",
        "catalog_sample",
        _run,
        on_success=_done,
    )
    return {"task": record.as_dict()}


@router.get("/snapshots/{snapshot_id}/preview")
def preview_snapshot(
    snapshot_id: str,
    session: SessionDep,
    limit: int = Query(default=20, ge=1, le=500),
) -> dict[str, object]:
    payload = safe_call(
        lambda: session.catalog_vm.query_snapshot(snapshot_id, limit=limit),
        "스냅샷 미리보기 조회 실패",
    )
    snap = payload["snapshot"]
    text = (
        f"스냅샷 {snap['id']} · 총 {snap['row_count']}봉 · "
        f"결측 {snap['missing_count']}봉 · SHA256 {str(snap['parquet_sha256'])[:16]}"
    )
    with session.lock:
        session.selected_snapshot_id = str(snap["id"])
        session.last_quality_text = text
    return {
        "snapshot": snap,
        "rows": list(payload["rows"]),
        "quality_summary_text": text,
    }
