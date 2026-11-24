"""④ AI Research endpoints: experiments, evidence ledger, scenarios, revisions, export."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.schemas import (
    ArchiveExperimentRequest,
    EvidenceCreateRequest,
    ForecastRevisionRequest,
    ReportExportRequest,
    ScenarioRunRequest,
)
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/research", tags=["research"])


@router.get("/state")
def get_research_state(session: SessionDep) -> dict[str, object]:
    return session.research_state_payload()


@router.get("/experiments")
def list_experiments(session: SessionDep) -> dict[str, object]:
    return {
        "experiments": session.research_vm.list_experiments(),
        "active_experiment_id": session.active_experiment_id,
    }


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str, session: SessionDep) -> dict[str, object]:
    detail = safe_call(
        lambda: session.research_vm.get_experiment_detail(experiment_id),
        "실험 불러오기 실패",
    )
    with session.lock:
        session.active_experiment_id = experiment_id
        session.active_experiment_detail = detail
    return detail


@router.post("/experiments", status_code=202)
def archive_experiment(
    body: ArchiveExperimentRequest,
    session: SessionDep,
) -> dict[str, object]:
    output = session.get_run(body.run_id) if body.run_id else session.latest_output
    if output is None:
        raise ApiError(
            400,
            "저장할 백테스트 없음",
            "실험 기록을 남기려면 먼저 ② 백테스트 탭에서 백테스트를 1회 실행해 주세요.",
        )
    suggested = session.research_state_payload()["suggested_experiment_name"]
    name_clean = body.experiment_name.strip() or str(suggested)

    def _run(token: object, report: object) -> dict[str, object]:
        return session.research_vm.record_backtest_experiment(
            output,
            experiment_name=name_clean,
            model_version=body.model_version,
            prompt_version=body.prompt_version,
            token=token,  # type: ignore[arg-type]
            progress_cb=report,  # type: ignore[arg-type]
        )

    def _done(detail: dict[str, object]) -> dict[str, object]:
        with session.lock:
            session.active_experiment_id = str(detail["experiment_id"])
            session.active_experiment_detail = detail
        return {
            "detail": detail,
            "experiments": session.research_vm.list_experiments(),
            "state": session.research_state_payload(),
        }

    record = session.tasks.submit(f"실험 저장 ({name_clean})", "research_archive", _run, on_success=_done)
    return {"task": record.as_dict()}


@router.get("/evidence")
def list_evidence(session: SessionDep) -> dict[str, object]:
    state = session.research_state_payload()
    return {
        "fact_evidence": state["fact_evidence"],
        "rumor_evidence": state["rumor_evidence"],
    }


@router.post("/evidence")
def add_evidence(
    body: EvidenceCreateRequest,
    session: SessionDep,
) -> dict[str, object]:
    return safe_call(
        lambda: session.add_evidence(
            summary=body.summary,
            source_name=body.source_name,
            is_fact=body.is_fact,
            category_str=body.category,
            source_url=body.source_url,
            snapshot_id=body.snapshot_id,
            evidence_id=body.evidence_id,
            published_at_iso=body.published_at_iso,
            observed_at_iso=body.observed_at_iso,
        ),
        "근거 항목 형식 오류",
    )


@router.post("/scenarios", status_code=202)
def run_scenarios(
    body: ScenarioRunRequest,
    session: SessionDep,
) -> dict[str, object]:
    fid = body.forecast_id.strip() or str(session.research_state_payload()["suggested_forecast_id"])
    as_of = body.as_of_iso.strip() or datetime.now(UTC).isoformat(timespec="microseconds")

    def _run(token: object, report: object) -> object:
        return session.research_vm.run_thesis_analysis(
            forecast_id=fid,
            as_of_text=as_of,
            symbol=body.symbol,
            trend_direction=body.trend_direction,
            token=token,  # type: ignore[arg-type]
            progress_cb=report,  # type: ignore[arg-type]
        )

    def _done(res: object) -> dict[str, object]:
        return session.apply_analysis_result(res)  # type: ignore[arg-type]

    record = session.tasks.submit(f"AI 시나리오 분석 ({fid})", "research_scenario", _run, on_success=_done)
    return {"task": record.as_dict()}


@router.post("/forecasts/active/revisions")
def revise_active_forecast(
    body: ForecastRevisionRequest,
    session: SessionDep,
) -> dict[str, object]:
    if not session.active_forecast_id:
        raise ApiError(
            400,
            "선택된 예측 없음",
            "먼저 시나리오 분석을 실행한 뒤 예측을 수정해 주세요.",
        )
    if not body.reason.strip():
        raise ApiError(400, "수정 사유 필요", "예측을 수정하는 이유를 입력해 주세요.")
    revised_at = body.revised_at_iso.strip() or datetime.now(UTC).isoformat(timespec="microseconds")

    def _op() -> dict[str, object]:
        rows = session.research_vm.append_forecast_revision(
            forecast_id=session.active_forecast_id,
            reason=body.reason,
            revised_at_text=revised_at,
            decision_kind_text=body.decision_kind,
            selected_strategy_id=body.strategy_id,
            target_weight_text=body.weight_text or "0",
        )
        with session.lock:
            session.revision_rows = list(rows)
        return session.research_state_payload()

    return safe_call(_op, "예측 수정 거부됨")


@router.post("/exports", status_code=202)
def export_reports(
    body: ReportExportRequest,
    session: SessionDep,
) -> dict[str, object]:
    output = session.get_run(body.run_id) if body.run_id else session.latest_output
    if output is None:
        raise ApiError(
            400,
            "내보낼 백테스트 없음",
            "보고서를 생성하려면 먼저 ② 백테스트 탭에서 백테스트를 1회 실행해 주세요.",
        )
    reports_dir = Path(session.config.data_dir) / "reports"
    prefix_clean = "".join(ch for ch in (body.prefix or "report") if ch.isalnum() or ch in ("_", "-"))
    prefix_final = prefix_clean or "report"

    def _run(token: object, report: object) -> dict[str, str]:
        return session.research_vm.export_output_reports(
            output,
            reports_dir,
            prefix=prefix_final,
            token=token,  # type: ignore[arg-type]
            progress_cb=report,  # type: ignore[arg-type]
        )

    def _done(paths: dict[str, str]) -> dict[str, object]:
        return session.register_exports(paths)

    record = session.tasks.submit("분석 보고서 내보내기", "research_export", _run, on_success=_done)
    return {"task": record.as_dict()}


@router.get("/exports/{filename}")
def download_export(filename: str, session: SessionDep) -> FileResponse:
    path = session.resolve_export_file(filename)
    return FileResponse(path, filename=path.name)
