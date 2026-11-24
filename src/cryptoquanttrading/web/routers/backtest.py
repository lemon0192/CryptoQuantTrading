"""② Backtest endpoints: strategies, parameter validation, async execution, run history."""

from __future__ import annotations

from fastapi import APIRouter

from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.ui.backtest_vm import BacktestRunConfig, BacktestRunOutput
from cryptoquanttrading.ui.strategy_forms import build_parameters_text, strategy_form_rows
from cryptoquanttrading.web.deps import SessionDep
from cryptoquanttrading.web.errors import ApiError, from_domain_error
from cryptoquanttrading.web.schemas import BacktestRunRequest, ParametersPreviewRequest
from cryptoquanttrading.web.state import safe_call

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


@router.get("/strategies")
def list_strategies(session: SessionDep) -> dict[str, object]:
    strategies = session.backtest_vm.list_strategies()
    forms = strategy_form_rows([str(s["strategy_id"]) for s in strategies])
    return {"strategies": strategies, "strategy_forms": forms}


@router.post("/parameters-preview")
def preview_parameters(body: ParametersPreviewRequest) -> dict[str, object]:
    try:
        text = build_parameters_text(body.strategy_id, dict(body.values or {}))
        return {"valid": True, "parameters_text": text, "error": ""}
    except ValidationError as exc:
        return {"valid": False, "parameters_text": f"⚠ {exc}", "error": str(exc)}


@router.post("/runs", status_code=202)
def start_backtest(
    body: BacktestRunRequest,
    session: SessionDep,
) -> dict[str, object]:
    if not body.snapshot_id.strip():
        raise ApiError(
            400,
            "스냅샷 미선택",
            "① 데이터 탭에서 스냅샷을 만들거나 '샘플 데이터로 바로 시작'을 눌러 주세요.",
        )
    try:
        if body.values is not None and body.parameters_text is None:
            params_text = build_parameters_text(body.strategy_id, dict(body.values))
        else:
            params_text = body.parameters_text or ""
        cfg = BacktestRunConfig.from_strings(
            snapshot_id=body.snapshot_id,
            strategy_id=body.strategy_id,
            parameters_text=params_text,
            max_weight=body.max_weight,
            initial_cash=body.initial_cash,
            fee_bps=body.fee_bps,
            slippage_bps=body.slippage_bps,
            include_stress=body.include_stress,
        )
    except (ValidationError, ValueError) as exc:
        raise from_domain_error(exc, "백테스트 설정 오류") from exc

    def _run(token: object, report: object) -> BacktestRunOutput:
        return session.backtest_vm.run_backtest(
            cfg,
            token=token,  # type: ignore[arg-type]
            progress_cb=report,  # type: ignore[arg-type]
        )

    def _done(output: BacktestRunOutput) -> dict[str, object]:
        return session.register_backtest_output(output)

    record = session.tasks.submit(
        f"백테스트 실행 ({cfg.strategy_id})",
        "backtest_run",
        _run,
        on_success=_done,
    )
    return {"task": record.as_dict()}


@router.get("/runs")
def list_runs(session: SessionDep) -> dict[str, object]:
    latest = session.latest_output
    return {
        "runs": session.list_runs(),
        "active_run_id": session.active_run_id,
        "latest_summary": latest.summary_dict() if latest is not None else None,
        "latest_trades": latest.trades_rows() if latest is not None else [],
    }


@router.get("/runs/{run_id}")
def get_run(run_id: str, session: SessionDep) -> dict[str, object]:
    out = safe_call(lambda: session.get_run(run_id), "백테스트 결과 조회 실패")
    return {
        "run_id": out.run_id,
        "summary": out.summary_dict(),
        "trades": out.trades_rows(),
    }
