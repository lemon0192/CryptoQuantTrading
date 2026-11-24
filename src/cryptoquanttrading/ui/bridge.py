"""PySide6 QML controller bridge and non-blocking Qt signal marshalling (P8-A)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research import LedgerClaimCategory
from cryptoquanttrading.errors import SimulationError, StorageError, ValidationError
from cryptoquanttrading.ui.backtest_vm import (
    BacktestRunConfig,
    BacktestRunOutput,
    BacktestViewModel,
)
from cryptoquanttrading.ui.blind_replay_vm import BlindReplayFrameState, BlindReplayViewModel
from cryptoquanttrading.ui.catalog_vm import (
    DataCatalogViewModel,
    SourceFactory,
    parse_utc_timestamp,
)
from cryptoquanttrading.ui.chart_scenegraph import FinancialPlotItem, ensure_chart_qml_registered
from cryptoquanttrading.ui.chart_viewport import (
    ChartFrame,
    build_strategy_comparison_rows,
    frame_from_backtest_output,
)
from cryptoquanttrading.ui.design_system import (
    DEFAULT_KEYBOARD_SHORTCUTS,
    MAX_FONT_SCALE,
    MIN_FONT_SCALE,
    ThemeVariant,
    UIStatusKind,
    UIStatusState,
    WorkspaceTab,
    theme_for_variant,
)
from cryptoquanttrading.ui.macro_vm import MacroCockpitViewModel
from cryptoquanttrading.ui.paper_vm import PaperRiskViewModel
from cryptoquanttrading.ui.research_vm import AnalysisRunResult, ResearchViewModel
from cryptoquanttrading.ui.settings import UISettings, UISettingsStore
from cryptoquanttrading.ui.strategy_forms import build_parameters_text, strategy_form_rows
from cryptoquanttrading.ui.workers import (
    BackgroundTaskRunner,
    WorkerProgress,
    WorkerResult,
    WorkerStatus,
    WorkerTaskFn,
)

QML_DIR = Path(__file__).resolve().parent / "qml"


class _WorkerDispatcher(QObject):
    """Thread-safe Qt signal relay marshalling worker callbacks to GUI thread."""

    progressReceived = Signal(object)
    resultReceived = Signal(object, object, object)


class DataCatalogController(QObject):
    """QML controller bridging DataCatalogViewModel with async worker pool (P8-B)."""

    catalogChanged = Signal()

    def __init__(
        self,
        app_controller: ResearchAppController,
        *,
        vm: DataCatalogViewModel | None = None,
        source_factory: SourceFactory | None = None,
    ) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._vm = (
            vm
            if vm is not None
            else DataCatalogViewModel(app_controller._config.data_dir, source_factory=source_factory)
        )
        self._snapshots: list[dict[str, object]] = self._vm.list_snapshots()
        self._selected_snapshot_id = (
            str(self._snapshots[0]["snapshot_id"]) if self._snapshots else ""
        )
        self._quality_summary = "아직 시세 품질 점검이나 스냅샷 조회를 실행하지 않았습니다."
        self._preview_rows: list[dict[str, object]] = []

    @Property("QVariantList", notify=catalogChanged)
    def snapshots(self) -> list[dict[str, object]]:
        return self._snapshots

    @Property("QVariantList", notify=catalogChanged)
    def snapshotChoices(self) -> list[dict[str, object]]:
        tf_labels = {
            "1m": "1분봉",
            "5m": "5분봉",
            "15m": "15분봉",
            "1h": "1시간봉",
            "4h": "4시간봉",
            "1d": "일봉",
        }
        choices: list[dict[str, object]] = []
        for row in self._snapshots:
            sid = str(row.get("snapshot_id", ""))
            sym = str(row.get("symbol", "-"))
            tf = str(row.get("timeframe", "-"))
            tf_ko = tf_labels.get(tf, tf)
            cnt = int(row.get("row_count", 0))
            short_id = sid[-6:] if len(sid) > 8 else sid
            choices.append(
                {
                    "snapshot_id": sid,
                    "symbol": sym,
                    "timeframe": tf,
                    "row_count": cnt,
                    "missing_count": int(row.get("missing_count", 0)),
                    "short_id": short_id,
                    "display_label": f"{sym} · {tf_ko} · {cnt}봉 ({short_id})",
                }
            )
        return choices

    @Slot(int, result="QVariantMap")
    def presetUtcRange(self, days: int) -> dict[str, str]:
        safe_days = max(1, min(365, int(days)))
        end_dt = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        start_dt = end_dt - timedelta(days=safe_days)
        return {
            "start": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    @Property(str, notify=catalogChanged)
    def selectedSnapshotId(self) -> str:
        return self._selected_snapshot_id

    @Property(str, notify=catalogChanged)
    def qualitySummaryText(self) -> str:
        return self._quality_summary

    @Property("QVariantList", notify=catalogChanged)
    def previewRows(self) -> list[dict[str, object]]:
        return self._preview_rows

    @Slot()
    def refreshSnapshots(self) -> None:
        self._snapshots = self._vm.list_snapshots()
        self.catalogChanged.emit()

    @Slot(str, str, str, str)
    def inspectQuality(
        self,
        symbol: str,
        timeframe: str,
        start_iso: str,
        end_iso: str,
    ) -> None:
        def _run(token, report):
            report(1, 1, "시세 구간의 누락·품질 상태를 점검하는 중입니다")
            return self._vm.inspect_quality(
                symbol=symbol,
                timeframe=timeframe,
                start_iso=start_iso,
                end_iso=end_iso,
            )

        def _done(payload: dict[str, object]) -> None:
            status_ko = "품질 통과" if payload["complete"] else "결측 봉 발견"
            self._quality_summary = (
                f"{status_ko} · 기대 {payload['expected_count']}봉 · "
                f"실제 {payload['actual_count']}봉 · 결측 {payload['missing_count']}봉"
            )
            self.catalogChanged.emit()

        self._app.run_async_task("시세 품질 점검", _run, on_success=_done)

    @Slot(str, str, str, str, bool)
    def collectAndSnapshot(
        self,
        symbol: str,
        timeframe: str,
        start_iso: str,
        end_iso: str,
        allow_gaps: bool,
    ) -> None:
        def _run(token, report):
            return self._vm.collect_and_snapshot(
                symbol=symbol,
                timeframe=timeframe,
                start_iso=start_iso,
                end_iso=end_iso,
                create_frozen_snapshot=True,
                allow_gaps=allow_gaps,
                token=token,
                progress_cb=report,
            )

        def _done(payload: dict[str, object]) -> None:
            q = payload["quality"]
            snap_id = str(payload.get("snapshot_id", ""))
            self._selected_snapshot_id = snap_id
            status_ko = "품질 통과" if q["complete"] else "결측 포함"
            self._quality_summary = (
                f"스냅샷 {snap_id} · {status_ko} · "
                f"신규 저장 {payload['inserted_candles']}봉 · 결측 {q['missing_count']}봉"
            )
            self._snapshots = self._vm.list_snapshots()
            if snap_id:
                preview = self._vm.query_snapshot(snap_id, limit=20)
                self._preview_rows = list(preview["rows"])
            self.catalogChanged.emit()

        self._app.run_async_task("시세 수집 · 스냅샷 생성", _run, on_success=_done)

    @Slot(str, int)
    def inspectSnapshot(self, snapshot_id: str, limit: int = 20) -> None:
        def _run(_token, report):
            report(1, 1, f"DuckDB에서 스냅샷({snapshot_id}) 미리보기를 불러오는 중입니다")
            return self._vm.query_snapshot(snapshot_id, limit=limit)

        def _done(payload: dict[str, object]) -> None:
            snap = payload["snapshot"]
            self._selected_snapshot_id = str(snap["id"])
            self._preview_rows = list(payload["rows"])
            self._quality_summary = (
                f"스냅샷 {snap['id']} · 총 {snap['row_count']}봉 · "
                f"결측 {snap['missing_count']}봉 · SHA256 {str(snap['parquet_sha256'])[:16]}"
            )
            self.catalogChanged.emit()

        self._app.run_async_task("스냅샷 미리보기 조회", _run, on_success=_done)

    @Slot()
    def createSampleSnapshot(self) -> None:
        """1-click offline deterministic sample snapshot for first-run onboarding."""

        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, "오프라인 샘플 시세(SAMPLEUSDT · 1시간봉)를 만드는 중입니다")
            return self._vm.create_sample_snapshot()

        def _done(payload: dict[str, object]) -> None:
            snap_id = str(payload.get("snapshot_id", ""))
            self._selected_snapshot_id = snap_id
            self._snapshots = self._vm.list_snapshots()
            self._quality_summary = (
                f"샘플 스냅샷 {snap_id} · 총 {payload['row_count']}봉 · "
                "오프라인 결정적 데이터(실제 시세 아님)"
            )
            if snap_id:
                preview = self._vm.query_snapshot(snap_id, limit=20)
                self._preview_rows = list(preview["rows"])
            self.catalogChanged.emit()

        self._app.run_async_task("샘플 데이터 생성", _run, on_success=_done)

    @Slot(str)
    def selectSnapshot(self, snapshot_id: str) -> None:
        clean_id = snapshot_id.strip()
        if clean_id != self._selected_snapshot_id:
            self._selected_snapshot_id = clean_id
            self.catalogChanged.emit()


class BacktestController(QObject):
    """QML controller running non-blocking snapshot backtests cleanly (P8-C)."""

    backtestChanged = Signal()
    runCompleted = Signal(object)

    def __init__(
        self,
        app_controller: ResearchAppController,
        *,
        vm: BacktestViewModel | None = None,
    ) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._vm = vm if vm is not None else BacktestViewModel(app_controller._config.data_dir)
        self._strategies = self._vm.list_strategies()
        self._summary_metrics: dict[str, object] = {}
        self._trades_rows: list[dict[str, object]] = []
        self._run_history: list[dict[str, object]] = []
        self._latest_output: BacktestRunOutput | None = None

    @Property("QVariantList", constant=True)
    def strategies(self) -> list[dict[str, object]]:
        return self._strategies

    @Property("QVariantList", constant=True)
    def strategyForms(self) -> list[dict[str, object]]:
        """Korean numeric-input form specs, one per registered strategy (same order)."""
        return strategy_form_rows([str(s["strategy_id"]) for s in self._strategies])

    @Slot(str, "QVariantMap", result=str)
    def previewParametersText(self, strategy_id: str, values: dict[str, object]) -> str:
        """Compose parameters_text for live preview; returns Korean error text prefixed '⚠'."""
        try:
            return build_parameters_text(strategy_id, dict(values or {}))
        except ValidationError as exc:
            return f"⚠ {exc}"

    @Slot(str, str, "QVariantMap", str, str, str, str, bool)
    def executeBacktestWithForm(
        self,
        snapshot_id: str,
        strategy_id: str,
        values: dict[str, object],
        max_weight: str,
        initial_cash: str,
        fee_bps: str,
        slippage_bps: str,
        include_stress: bool,
    ) -> None:
        """Build parameters_text from Korean numeric form and delegate to executeBacktest."""
        if not snapshot_id.strip():
            self._app.reportError(
                "스냅샷 미선택",
                "① 데이터 탭에서 스냅샷을 만들거나 '샘플 데이터로 바로 시작하기'를 눌러 주세요.",
            )
            return
        try:
            params = build_parameters_text(strategy_id, dict(values or {}))
        except ValidationError as exc:
            self._app.reportError("전략 설정 값 오류", str(exc))
            return
        self.executeBacktest(
            snapshot_id,
            strategy_id,
            params,
            max_weight,
            initial_cash,
            fee_bps,
            slippage_bps,
            include_stress,
        )

    @Property("QVariantMap", notify=backtestChanged)
    def summaryMetrics(self) -> dict[str, object]:
        return self._summary_metrics

    @Property("QVariantList", notify=backtestChanged)
    def tradesRows(self) -> list[dict[str, object]]:
        return self._trades_rows

    @Property("QVariantList", notify=backtestChanged)
    def runHistory(self) -> list[dict[str, object]]:
        return self._run_history

    @property
    def latest_output(self) -> BacktestRunOutput | None:
        return self._latest_output

    @Slot(str, str, str, str, str, str, str, bool)
    def executeBacktest(
        self,
        snapshot_id: str,
        strategy_id: str,
        parameters_text: str,
        max_weight: str,
        initial_cash: str,
        fee_bps: str,
        slippage_bps: str,
        include_stress: bool,
    ) -> None:
        try:
            cfg = BacktestRunConfig.from_strings(
                snapshot_id=snapshot_id,
                strategy_id=strategy_id,
                parameters_text=parameters_text,
                max_weight=max_weight,
                initial_cash=initial_cash,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
                include_stress=include_stress,
            )
        except ValidationError as exc:
            self._app.reportError("백테스트 설정 오류", str(exc))
            return

        def _run(token, report):
            return self._vm.run_backtest(cfg, token=token, progress_cb=report)

        def _done(output: BacktestRunOutput) -> None:
            self._latest_output = output
            summary = output.summary_dict()
            self._summary_metrics = summary
            self._trades_rows = output.trades_rows()
            self._run_history = [*self._run_history, summary]
            self.backtestChanged.emit()
            self.runCompleted.emit(output)

        self._app.run_async_task(f"백테스트 실행 ({cfg.strategy_id})", _run, on_success=_done)

    @Slot()
    def cancelBacktest(self) -> None:
        self._app.cancelActiveTask()


class ChartsController(QObject):
    """QML controller feeding GPU SceneGraph FinancialPlotItems and strategy comparisons (P8-D)."""

    chartsChanged = Signal()

    def __init__(self, app_controller: ResearchAppController) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._runs: dict[str, BacktestRunOutput] = {}
        self._run_order: list[str] = []
        self._active_run_id = ""
        self._max_bars = 240
        self._window_start: int | None = None
        self._window_end: int | None = None
        self._frame: ChartFrame | None = None
        self._comparison_rows: list[dict[str, object]] = []
        self._comparison_warnings: list[str] = []

        self._candle_plot: FinancialPlotItem | None = None
        self._equity_plot: FinancialPlotItem | None = None
        self._drawdown_plot: FinancialPlotItem | None = None

    @Property(str, notify=chartsChanged)
    def activeRunId(self) -> str:
        return self._active_run_id

    @Property(str, notify=chartsChanged)
    def latestEquityText(self) -> str:
        return self._frame.latest_equity_text if self._frame is not None else "-"

    @Property(str, notify=chartsChanged)
    def maxDrawdownText(self) -> str:
        return self._frame.max_drawdown_text if self._frame is not None else "-"

    @Property(str, notify=chartsChanged)
    def cumulativeReturnText(self) -> str:
        return self._frame.cumulative_return_text if self._frame is not None else "-"

    @Property(str, notify=chartsChanged)
    def visibleBarRangeText(self) -> str:
        if self._frame is None or self._frame.total_bars_available == 0:
            return "0/0"
        return (
            f"{self._frame.window_start}..{self._frame.window_end}"
            f"/{self._frame.total_bars_available}"
        )

    @Property("QVariantList", notify=chartsChanged)
    def comparisonRows(self) -> list[dict[str, object]]:
        return self._comparison_rows

    @Property("QVariantList", notify=chartsChanged)
    def comparisonWarnings(self) -> list[str]:
        return self._comparison_warnings

    @property
    def current_frame(self) -> ChartFrame | None:
        return self._frame

    @Slot(QObject, QObject, QObject)
    def bindPlots(
        self,
        candle_plot: QObject | None,
        equity_plot: QObject | None,
        drawdown_plot: QObject | None,
    ) -> None:
        self._candle_plot = candle_plot if isinstance(candle_plot, FinancialPlotItem) else None
        self._equity_plot = equity_plot if isinstance(equity_plot, FinancialPlotItem) else None
        self._drawdown_plot = (
            drawdown_plot if isinstance(drawdown_plot, FinancialPlotItem) else None
        )
        self._push_frame()

    _MAX_RETAINED_RUNS = 16

    def register_run(self, output: BacktestRunOutput) -> None:
        """Register completed BacktestRunOutput, update comparison table, and plot."""
        self._runs[output.run_id] = output
        if output.run_id not in self._run_order:
            self._run_order.append(output.run_id)
        while len(self._run_order) > self._MAX_RETAINED_RUNS:
            evicted_id = self._run_order.pop(0)
            if evicted_id != output.run_id:
                self._runs.pop(evicted_id, None)
        ordered_runs = [self._runs[rid] for rid in self._run_order]
        rows, warns = build_strategy_comparison_rows(ordered_runs)
        self._comparison_rows = rows
        self._comparison_warnings = warns
        self._active_run_id = output.run_id
        self._window_start = None
        self._window_end = None
        self._rebuild_frame()

    def _rebuild_frame(self) -> None:
        output = self._runs.get(self._active_run_id)
        if output is None:
            self._frame = None
        else:
            self._frame = frame_from_backtest_output(
                output,
                window_start=self._window_start,
                window_end=self._window_end,
                max_bars=self._max_bars,
            )
            self._window_start = self._frame.window_start
            self._window_end = self._frame.window_end
        self._push_frame()
        self.chartsChanged.emit()

    def _push_frame(self) -> None:
        for plot in (self._candle_plot, self._equity_plot, self._drawdown_plot):
            if plot is not None:
                plot.set_frame(self._frame)

    @Slot(str)
    def selectRun(self, run_id: str) -> None:
        if run_id in self._runs and run_id != self._active_run_id:
            self._active_run_id = run_id
            self._window_start = None
            self._window_end = None
            self._rebuild_frame()

    @Slot(int)
    def panBars(self, delta: int) -> None:
        output = self._runs.get(self._active_run_id)
        if output is None or self._frame is None:
            return
        total = len(output.candles)
        span = max(2, self._frame.window_end - self._frame.window_start)
        new_start = max(0, min(total - span, self._frame.window_start + delta))
        self._window_start = new_start
        self._window_end = min(total, new_start + span)
        self._rebuild_frame()

    @Slot(float)
    def zoomFactor(self, factor: float) -> None:
        output = self._runs.get(self._active_run_id)
        if output is None or self._frame is None or factor <= 0:
            return
        total = len(output.candles)
        cur_span = max(2, self._frame.window_end - self._frame.window_start)
        new_span = max(8, min(total, round(cur_span * factor)))
        self._window_end = self._frame.window_end
        self._window_start = max(0, self._window_end - new_span)
        self._max_bars = max(120, min(600, new_span))
        self._rebuild_frame()

    @Slot()
    def resetZoom(self) -> None:
        self._window_start = None
        self._window_end = None
        self._max_bars = 240
        self._rebuild_frame()


class ResearchController(QObject):
    """QML controller for experiments, evidence ledger, scenarios, revisions & export (P8-E)."""

    researchChanged = Signal()

    def __init__(self, app_controller: ResearchAppController) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._vm = ResearchViewModel(app_controller._config.data_dir)
        self._experiments: list[dict[str, object]] = self._vm.list_experiments()
        self._active_experiment_id = ""
        self._active_experiment_detail: dict[str, object] = {}
        self._evidence_rows: list[dict[str, object]] = []
        self._scenario_rows: list[dict[str, object]] = []
        self._revision_rows: list[dict[str, object]] = []
        self._analyst_status_text = "아직 시나리오 분석을 실행하지 않았습니다"
        self._active_forecast_id = ""
        self._last_export_paths: dict[str, str] = {}
        self._evidence_seq = 0
        self._forecast_ids: list[str] = []

    @property
    def view_model(self) -> ResearchViewModel:
        return self._vm

    @Property("QVariantList", notify=researchChanged)
    def experiments(self) -> list[dict[str, object]]:
        return self._experiments

    @Property(str, notify=researchChanged)
    def activeExperimentId(self) -> str:
        return self._active_experiment_id

    @Property("QVariantMap", notify=researchChanged)
    def activeExperimentDetail(self) -> dict[str, object]:
        return self._active_experiment_detail

    @Property("QVariantList", notify=researchChanged)
    def evidenceRows(self) -> list[dict[str, object]]:
        return self._evidence_rows

    @Property("QVariantList", notify=researchChanged)
    def factEvidenceRows(self) -> list[dict[str, object]]:
        """Admissible verified facts usable for probability/scenario reasoning."""
        return [r for r in self._evidence_rows if r.get("admissible")]

    @Property("QVariantList", notify=researchChanged)
    def rumorEvidenceRows(self) -> list[dict[str, object]]:
        """Excluded rumors / future-dated items (never feed into probabilities)."""
        return [r for r in self._evidence_rows if not r.get("admissible")]

    @Property(str, notify=researchChanged)
    def suggestedForecastId(self) -> str:
        return f"예측_{len(self._forecast_ids) + 1:02d}"

    @Property(str, notify=researchChanged)
    def suggestedExperimentName(self) -> str:
        latest = self._app.backtest.latest_output
        base = latest.strategy_id if latest is not None else "전략실험"
        return f"{base}_실험{len(self._experiments) + 1:02d}"

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(UTC).isoformat(timespec="microseconds")

    def _refresh_evidence(self, as_of: datetime) -> None:
        adm, exc = self._vm.inspect_evidence(as_of)
        self._evidence_rows = [*adm, *exc]

    @Slot(str, str, bool, str)
    def addQuickEvidence(self, summary: str, source_name: str, is_fact: bool, source_url: str = "") -> None:
        """Register one evidence item observed now with an auto id (fact vs. rumor)."""
        if not summary.strip():
            self._app.reportError("근거 내용 필요", "근거 요약을 한 줄 이상 입력해 주세요.")
            return
        self._evidence_seq += 1
        prefix = "사실" if is_fact else "루머"
        now = datetime.now(UTC)
        try:
            self._vm.add_evidence_record(
                evidence_id=f"{prefix}-{now.strftime('%H%M%S')}-{self._evidence_seq:03d}",
                category=(
                    LedgerClaimCategory.VERIFIED_FACT if is_fact else LedgerClaimCategory.UNCONFIRMED_RUMOR
                ),
                source_name=source_name.strip() or ("직접 확인" if is_fact else "출처 미상"),
                summary=summary,
                source_url=source_url,
                snapshot_id=self._app.catalog.selectedSnapshotId or None,
                published_at=now,
                observed_at=now,
            )
        except (ValueError, ValidationError) as exc:
            self._app.reportError("근거 항목 형식 오류", str(exc))
            return
        self._refresh_evidence(now)
        self.researchChanged.emit()

    @Slot(str, str)
    def runScenarioAnalysisNow(self, forecast_id: str, trend_direction: str = "neutral") -> None:
        """Run analysis at the current UTC instant using all evidence observed so far."""
        fid = forecast_id.strip() or self.suggestedForecastId
        self.runScenarioAnalysis(fid, self._now_iso(), "BTCUSDT", trend_direction)

    @Slot(str, str, str)
    def reviseActiveForecastNow(self, reason: str, decision_kind: str, weight_text: str = "0") -> None:
        if not reason.strip():
            self._app.reportError("수정 사유 필요", "예측을 수정하는 이유를 입력해 주세요.")
            return
        self.reviseActiveForecast(reason, decision_kind, "", weight_text or "0", self._now_iso())

    @Property("QVariantList", notify=researchChanged)
    def scenarioTriadRows(self) -> list[dict[str, object]]:
        return self._scenario_rows

    @Property("QVariantList", notify=researchChanged)
    def revisionHistoryRows(self) -> list[dict[str, object]]:
        return self._revision_rows

    @Property(str, notify=researchChanged)
    def analystStatusText(self) -> str:
        return self._analyst_status_text

    @Property(str, notify=researchChanged)
    def activeForecastId(self) -> str:
        return self._active_forecast_id

    @Property("QVariantMap", notify=researchChanged)
    def lastExportPaths(self) -> dict[str, str]:
        return self._last_export_paths

    @Slot()
    def refreshExperiments(self) -> None:
        self._experiments = self._vm.list_experiments()
        if self._experiments and not self._active_experiment_id:
            first_id = str(self._experiments[0]["experiment_id"])
            self._active_experiment_id = first_id
            self._active_experiment_detail = self._vm.get_experiment_detail(first_id)
        self.researchChanged.emit()

    @Slot(str)
    def selectExperiment(self, experiment_id: str) -> None:
        try:
            detail = self._vm.get_experiment_detail(experiment_id)
        except StorageError as exc:
            self._app.reportError("실험 불러오기 실패", str(exc))
            return
        self._active_experiment_id = experiment_id
        self._active_experiment_detail = detail
        self.researchChanged.emit()

    @Slot(str, str, str)
    def archiveLatestBacktest(
        self,
        experiment_name: str,
        model_version: str = "rule-v1",
        prompt_version: str = "prompt-v1",
    ) -> None:
        latest = self._app.backtest.latest_output
        if latest is None:
            self._app.reportError(
                "저장할 백테스트 없음",
                "실험 기록을 남기려면 먼저 '전략 백테스트' 탭에서 백테스트를 1회 실행해 주세요.",
            )
            return
        name_clean = experiment_name.strip() or self.suggestedExperimentName

        def _run(token, report):
            return self._vm.record_backtest_experiment(
                latest,
                experiment_name=name_clean,
                model_version=model_version,
                prompt_version=prompt_version,
                token=token,
                progress_cb=report,
            )

        def _done(detail: dict[str, object]) -> None:
            self._active_experiment_id = str(detail["experiment_id"])
            self._active_experiment_detail = detail
            self._experiments = self._vm.list_experiments()
            self.researchChanged.emit()

        self._app.run_async_task(f"실험 저장 ({name_clean})", _run, on_success=_done)

    @Slot(str, str, str, str, str, str, str, str)
    def addEvidenceItem(
        self,
        evidence_id: str,
        category_str: str,
        source_name: str,
        summary: str,
        source_url: str,
        snapshot_id: str,
        published_at_iso: str,
        observed_at_iso: str,
    ) -> None:
        try:
            category = LedgerClaimCategory(category_str.strip().lower())
            pub_dt = parse_utc_timestamp(published_at_iso) if published_at_iso.strip() else None
            obs_dt = parse_utc_timestamp(observed_at_iso) if observed_at_iso.strip() else None
            self._vm.add_evidence_record(
                evidence_id=evidence_id,
                category=category,
                source_name=source_name,
                summary=summary,
                source_url=source_url,
                snapshot_id=snapshot_id,
                published_at=pub_dt,
                observed_at=obs_dt,
            )
            ref_as_of = obs_dt or pub_dt or datetime.now(UTC)
            self._refresh_evidence(ref_as_of)
            self.researchChanged.emit()
        except (ValueError, ValidationError) as exc:
            self._app.reportError("근거 항목 형식 오류", str(exc))

    @Slot(str, str, str, str)
    def runScenarioAnalysis(
        self,
        forecast_id: str,
        as_of_iso: str,
        symbol: str = "BTCUSDT",
        trend_direction: str = "bullish",
    ) -> None:
        if not forecast_id.strip():
            self._app.reportError("예측 ID 필요", "비어 있지 않은 예측 ID를 입력해 주세요.")
            return

        def _run(token, report):
            return self._vm.run_thesis_analysis(
                forecast_id=forecast_id,
                as_of_text=as_of_iso,
                symbol=symbol,
                trend_direction=trend_direction,
                token=token,
                progress_cb=report,
            )

        def _done(res: AnalysisRunResult) -> None:
            self._active_forecast_id = res.outcome.forecast.forecast_id
            if self._active_forecast_id not in self._forecast_ids:
                self._forecast_ids.append(self._active_forecast_id)
            status_val = res.outcome.status.value
            status_labels = {
                "accepted": "분석 수용됨",
                "abstained_on_timeout": "시간 초과로 안전 보류(WAIT)",
                "rejected_no_evidence": "검증 근거 부족으로 보류",
            }
            decision_val = res.outcome.forecast.decision.kind.value
            decision_labels = {
                "WAIT": "관망 대기(WAIT)",
                "NO_TRADE": "매매 안 함(NO_TRADE)",
                "BUY": "매수 검토",
                "SELL": "매도 검토",
                "SELECT_STRATEGY": "전략 선택",
            }
            status_ko = status_labels.get(status_val, status_val)
            decision_ko = decision_labels.get(decision_val, decision_val)
            reason = res.outcome.rejection_reason
            self._analyst_status_text = (
                f"{status_ko} · 판단: {decision_ko}"
                if not reason
                else f"{status_ko} ({reason}) · 판단: {decision_ko}"
            )
            self._evidence_rows = [*res.admissible_rows, *res.excluded_rows]
            self._scenario_rows = list(res.scenario_rows)
            self._revision_rows = list(res.revision_rows)
            self.researchChanged.emit()

        self._app.run_async_task(f"AI 시나리오 분석 ({forecast_id})", _run, on_success=_done)

    @Slot(str, str, str, str, str)
    def reviseActiveForecast(
        self,
        reason: str,
        decision_kind: str,
        strategy_id: str,
        weight_text: str,
        revised_at_iso: str,
    ) -> None:
        if not self._active_forecast_id:
            self._app.reportError("선택된 예측 없음", "먼저 시나리오 분석을 실행한 뒤 예측을 수정해 주세요.")
            return
        try:
            rev_rows = self._vm.append_forecast_revision(
                forecast_id=self._active_forecast_id,
                reason=reason,
                revised_at_text=revised_at_iso,
                decision_kind_text=decision_kind,
                selected_strategy_id=strategy_id,
                target_weight_text=weight_text,
            )
        except (ValueError, ValidationError, SimulationError) as exc:
            self._app.reportError("예측 수정 거부됨", str(exc))
            return
        self._revision_rows = list(rev_rows)
        self.researchChanged.emit()

    @Slot(str, str)
    def exportLatestReports(self, output_dir: str, prefix: str = "report") -> None:
        latest = self._app.backtest.latest_output
        if latest is None:
            self._app.reportError(
                "내보낼 백테스트 없음",
                "보고서를 생성하려면 먼저 '전략 백테스트' 탭에서 백테스트를 1회 실행해 주세요.",
            )
            return
        target_dir = Path(output_dir.strip()) if output_dir.strip() else (self._app._config.data_dir / "exports")

        def _run(token, report):
            return self._vm.export_output_reports(
                latest,
                target_dir,
                prefix=prefix or "report",
                token=token,
                progress_cb=report,
            )

        def _done(paths: dict[str, str]) -> None:
            self._last_export_paths = paths
            self.researchChanged.emit()

        self._app.run_async_task("분석 보고서 내보내기", _run, on_success=_done)


class BlindReplayController(QObject):
    """QML controller for P8-F blind replay with isolated causal GPU plot bounds."""

    replayChanged = Signal()

    def __init__(self, app_controller: ResearchAppController) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._vm = BlindReplayViewModel(app_controller._config.data_dir)
        self._state: BlindReplayFrameState | None = None
        self._plot: FinancialPlotItem | None = None

    @property
    def current_state(self) -> BlindReplayFrameState | None:
        return self._state

    @Property(str, notify=replayChanged)
    def phase(self) -> str:
        return self._state.phase if self._state is not None else "initial"

    @Property("QVariantMap", notify=replayChanged)
    def maskedDisplay(self) -> dict[str, object]:
        return dict(self._state.masked_display) if self._state is not None else {}

    @Property(str, notify=replayChanged)
    def smaFastText(self) -> str:
        return self._state.sma_fast_text if self._state is not None else "n/a"

    @Property(str, notify=replayChanged)
    def smaSlowText(self) -> str:
        return self._state.sma_slow_text if self._state is not None else "n/a"

    @Property("QVariantList", notify=replayChanged)
    def predictions(self) -> list[dict[str, object]]:
        if self._state is None:
            return []
        out: list[dict[str, object]] = []
        for p in self._state.predictions:
            row = dict(p)
            rev = p.get("revealed_outcome")
            if isinstance(rev, dict):
                row["realized_outcome"] = str(rev.get("realized_outcome", ""))
                row["realized_return"] = str(rev.get("realized_return", ""))
            else:
                row["realized_outcome"] = "PENDING"
                row["realized_return"] = "-"
            out.append(row)
        return out

    @Property("QVariantMap", notify=replayChanged)
    def scorecard(self) -> dict[str, object]:
        return dict(self._state.scorecard) if self._state is not None else {}

    @Slot(QObject)
    def bindPlot(self, plot_item: QObject | None) -> None:
        self._plot = plot_item if isinstance(plot_item, FinancialPlotItem) else None
        if self._plot is not None:
            self._plot.set_frame(self._state.chart_frame if self._state is not None else None)

    def _apply_state(self, state: BlindReplayFrameState) -> None:
        self._state = state
        if self._plot is not None:
            self._plot.set_frame(state.chart_frame)
        self.replayChanged.emit()

    @Slot(str, int, bool, str)
    def startReplay(
        self,
        snapshot_id: str,
        initial_bars: int = 4,
        blind_mode: bool = True,
        blind_label: str = "BLIND-ASSET-01",
    ) -> None:
        if not snapshot_id.strip():
            self._app.reportError(
                "스냅샷 미선택",
                "블라인드 훈련을 시작하려면 먼저 스냅샷 ID를 선택하거나 입력해 주세요.",
            )
            return

        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, f"블라인드 훈련 세션 초기화 중 ({snapshot_id})...")
            return self._vm.start_session(
                snapshot_id=snapshot_id,
                initial_revealed_bars=int(initial_bars),
                blind_mode=bool(blind_mode),
                blind_label=blind_label,
                require_prediction_before_reveal=True,
            )

        self._app.run_async_task("블라인드 훈련 시작", _run, on_success=self._apply_state)

    @Slot(str, str, str, str, str, str)
    def lockPrediction(
        self,
        forecast_id: str,
        up_prob: str,
        down_prob: str,
        flat_prob: str,
        invalidation: str,
        rationale: str,
    ) -> None:
        try:
            state = self._vm.lock_prediction(
                forecast_id=forecast_id,
                up_prob_text=up_prob,
                down_prob_text=down_prob,
                flat_prob_text=flat_prob,
                invalidation=invalidation,
                rationale=rationale,
            )
        except (ValueError, ValidationError, SimulationError) as exc:
            self._app.reportError("예측 잠금 거부됨", str(exc))
            return
        self._apply_state(state)

    @Slot()
    def revealNextBar(self) -> None:
        try:
            state = self._vm.reveal_next_bar()
        except (ValidationError, SimulationError) as exc:
            self._app.reportError("예측 잠금 전 다음 봉 공개 차단", str(exc))
            return
        self._apply_state(state)


class PaperRiskController(QObject):
    """QML controller for P8-G simulation paper wallet, Coordinator mode & RiskGate monitor."""

    paperChanged = Signal()

    def __init__(self, app_controller: ResearchAppController) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._vm = PaperRiskViewModel(app_controller._config.data_dir)

    @property
    def view_model(self) -> PaperRiskViewModel:
        return self._vm

    @Property("QVariantMap", notify=paperChanged)
    def wallet(self) -> dict[str, object]:
        return self._vm.wallet_snapshot()

    @Property("QVariantMap", notify=paperChanged)
    def health(self) -> dict[str, object]:
        return self._vm.health_snapshot()

    @Property("QVariantList", notify=paperChanged)
    def decisionHistory(self) -> list[dict[str, object]]:
        return self._vm.decision_history()

    @Property("QVariantList", notify=paperChanged)
    def auditRecords(self) -> list[dict[str, object]]:
        return self._vm.risk_audit_rows()

    @Property(str, notify=paperChanged)
    def coordinatorMode(self) -> str:
        return self._vm.coordinator_mode.value

    @Property(bool, notify=paperChanged)
    def emergencyStopActive(self) -> bool:
        return self._vm.risk_gate.is_emergency_stop_active

    @Property(bool, constant=True)
    def liveOrderControlsPresent(self) -> bool:
        return False

    @Property("QVariantList", notify=paperChanged)
    def modeCards(self) -> list[dict[str, object]]:
        """Korean decision-mode cards (no raw enum codes shown to the user)."""
        current = self._vm.coordinator_mode.value
        specs = (
            ("rule_only", "규칙 기반 전용", "검증된 전략 규칙만으로 판단합니다. AI는 관여하지 않습니다."),
            ("hybrid", "규칙 + AI 검수", "규칙 신호를 AI가 검토해 위험하면 보류(WAIT)로 낮춥니다."),
            ("ai_advisory", "AI 참고 + 위험한도 강제", "AI 의견을 참고하되 위험 한도(RiskGate)는 항상 강제 적용됩니다."),
        )
        return [
            {"mode": code, "title": title, "description": desc, "selected": code == current}
            for code, title, desc in specs
        ]

    @Property(str, notify=paperChanged)
    def emergencyStatusText(self) -> str:
        if self._vm.risk_gate.is_emergency_stop_active:
            return "비상 정지 중 · 모든 모의 주문이 차단됩니다 (해제는 담당자 확인 후 가능)"
        return "정상 운영 · 위험 한도 안에서만 모의 체결됩니다"

    @Slot(str)
    def setCoordinatorMode(self, mode_text: str) -> None:
        try:
            self._vm.set_coordinator_mode(mode_text)
        except ValidationError as exc:
            self._app.reportError("잘못된 코디네이터 모드", str(exc))
            return
        self.paperChanged.emit()

    @Slot(str)
    def triggerEmergencyStop(self, reason: str = "관리자 수동 비상 정지") -> None:
        try:
            self._vm.trigger_emergency_stop(reason)
        except ValidationError as exc:
            self._app.reportError("비상 정지 오류", str(exc))
            return
        self.paperChanged.emit()

    @Slot(str)
    def clearEmergencyStop(self, operator_id: str = "human_risk_owner") -> None:
        try:
            self._vm.clear_emergency_stop(operator_id)
        except (ValidationError, SimulationError) as exc:
            self._app.reportError("비상 정지 해제 거부됨", str(exc))
            return
        self.paperChanged.emit()

    @Slot(str, int, int)
    def stepSnapshot(
        self,
        snapshot_id: str,
        max_steps: int = 1,
        simulated_lag_seconds: int = 0,
    ) -> None:
        if not snapshot_id.strip():
            self._app.reportError("스냅샷 미선택", "모의투자를 진행하려면 먼저 스냅샷 ID를 선택하거나 입력해 주세요.")
            return

        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, f"위험 통제(RiskGate) 점검 및 모의 체결 중 ({snapshot_id})...")
            return self._vm.step_snapshot_cycles(
                snapshot_id=snapshot_id,
                max_steps=int(max_steps),
                simulated_data_lag_seconds=int(simulated_lag_seconds),
            )

        def _done(_rows: list[dict[str, object]]) -> None:
            self.paperChanged.emit()

        self._app.run_async_task("모의투자 1봉 진행", _run, on_success=_done)

    @Slot(str, str)
    def simulateOutage(self, source_name: str, reason: str) -> None:
        self._vm.record_outage_event(source_name=source_name, reason=reason)
        self.paperChanged.emit()

    @Slot()
    def refreshState(self) -> None:
        self.paperChanged.emit()


class MacroCockpitController(QObject):
    """QML controller bridging MacroCockpitViewModel (OpenBB + TradingView + Koyfin)."""

    cockpitChanged = Signal()

    def __init__(self, app_controller: ResearchAppController, paper_ctrl: PaperRiskController) -> None:
        super().__init__(app_controller)
        self._app = app_controller
        self._paper_ctrl = paper_ctrl
        self._vm = MacroCockpitViewModel(
            app_controller._config.data_dir,
            paper_ctrl.view_model,
        )
        self._feed_filter = "all"
        self._plot_item: FinancialPlotItem | None = None

    @property
    def view_model(self) -> MacroCockpitViewModel:
        return self._vm

    @Property("QVariantMap", notify=cockpitChanged)
    def summary(self) -> dict[str, object]:
        return self._vm.summary_payload()

    @Property("QVariantList", notify=cockpitChanged)
    def feedRows(self) -> list[dict[str, object]]:
        return self._vm.feed_rows(self._feed_filter)

    @Property(str, notify=cockpitChanged)
    def feedFilter(self) -> str:
        return self._feed_filter

    @Property("QVariantList", notify=cockpitChanged)
    def copilotHistory(self) -> list[dict[str, str]]:
        return self._vm.copilot_history()

    @Property("QVariantList", notify=cockpitChanged)
    def auditLogs(self) -> list[dict[str, str]]:
        return self._vm.audit_rows()

    @Property("QVariantList", notify=cockpitChanged)
    def macroPins(self) -> list[dict[str, object]]:
        return self._vm.macro_pins()

    @Property(float, notify=cockpitChanged)
    def chartAxisMin(self) -> float:
        return self._vm.chart_frame.min_price

    @Property(float, notify=cockpitChanged)
    def chartAxisMax(self) -> float:
        return self._vm.chart_frame.max_price

    @Slot(QObject)
    def bindPlot(self, plot_item: QObject | None) -> None:
        self._plot_item = plot_item if isinstance(plot_item, FinancialPlotItem) else None
        self._push_chart()

    def _push_chart(self) -> None:
        if self._plot_item is not None:
            self._plot_item.set_frame(self._vm.chart_frame)

    @Slot(str, str)
    def setGlobalContext(self, symbol: str, timeframe: str) -> None:
        try:
            self._vm.set_global_context(symbol, timeframe)
        except ValidationError as exc:
            self._app.reportError("종목/봉 설정 오류", str(exc))
            return
        self._push_chart()
        self.cockpitChanged.emit()

    @Slot(str)
    def setFeedFilter(self, domain_filter: str) -> None:
        self._feed_filter = domain_filter.strip().lower() or "all"
        self.cockpitChanged.emit()

    @Slot(int, int, int, int)
    def setWeights(self, liquidity: int, diplomacy: int, news: int, market: int) -> None:
        try:
            self._vm.set_weights(liquidity, diplomacy, news, market)
        except ValidationError as exc:
            self._app.reportError("가중치 설정 오류", str(exc))
            return
        self.cockpitChanged.emit()

    @Slot(bool)
    def setAutoWeightMode(self, enabled: bool) -> None:
        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, "가중치 모드 전환 및 AI 맥락 재계산 중...")
            return self._vm.set_auto_weight_mode(bool(enabled))

        def _done(_v) -> None:
            self.cockpitChanged.emit()

        self._app.run_async_task("매크로 가중치 모드 전환", _run, on_success=_done)

    @Slot()
    def refreshAutoFeeds(self) -> None:
        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 2, "무료 공개 RSS · FRED 유동성 지표 수집 중...")
            snap = self._vm.collect_macro_feeds()
            report(2, 2, "AI 맥락 재해석 완료")
            return len(snap.items)

        def _done(_count: int) -> None:
            self._push_chart()
            self.cockpitChanged.emit()

        self._app.run_async_task("매크로 RSS·유동성 자동 수집", _run, on_success=_done)

    @Slot()
    def fetchLiveCandles(self) -> None:
        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, f"Bybit에서 {self._vm.symbol} 최신 시세 불러오는 중...")
            return self._vm.fetch_live_candles()

        def _done(_count: int) -> None:
            self._push_chart()
            self.cockpitChanged.emit()

        self._app.run_async_task(f"{self._vm.symbol} 실시간 캔들 갱신", _run, on_success=_done)

    @Slot(str, str, bool, str)
    def addQuickIntel(self, summary: str, domain: str, is_rumor: bool, direction: str) -> None:
        clean = summary.strip()
        if not clean:
            self._app.reportError("내용 없음", "첩보 또는 뉴스 문장을 입력해 주세요.")
            return

        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, "새 정보·첩보 반영 및 AI 맥락 판독 중...")
            return self._vm.add_user_intel(
                summary=clean,
                domain_text=domain,
                is_rumor=bool(is_rumor),
                direction_text=direction,
            )

        def _done(_item) -> None:
            self._push_chart()
            self.cockpitChanged.emit()

        self._app.run_async_task("첩보 등록 및 AI 재분석", _run, on_success=_done)

    @Slot(str, str, str, str)
    def configureLlm(self, provider: str, model_name: str, endpoint_url: str, llm_secret: str) -> None:
        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, f"AI 엔진({provider}) 설정 저장 및 맥락 재분석 중...")
            return self._vm.configure_llm(
                provider_text=provider,
                model_name=model_name,
                endpoint_url=endpoint_url,
                llm_secret=llm_secret,
            )

        def _done(_cfg) -> None:
            self.cockpitChanged.emit()

        self._app.run_async_task("AI 모델 · API 키 적용", _run, on_success=_done)

    @Slot(str)
    def askCopilot(self, question: str) -> None:
        clean = question.strip()
        if not clean:
            return

        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, "AI 참모가 매크로 맥락을 답변하는 중...")
            return self._vm.ask_copilot(clean)

        def _done(_answer: str) -> None:
            self.cockpitChanged.emit()

        self._app.run_async_task("AI 참모 질문", _run, on_success=_done)

    @Slot()
    def recomputeVerdict(self) -> None:
        def _run(token, report):
            token.raise_if_cancelled()
            report(1, 1, "AI 매크로 맥락 재해석 중...")
            return self._vm.recompute_verdict(use_llm=True)

        def _done(_v) -> None:
            self.cockpitChanged.emit()

        self._app.run_async_task("AI 맥락 판단 생성", _run, on_success=_done)

    @Slot()
    def applyRecommendedWeight(self) -> None:
        self._vm.apply_recommended_weight()
        self.cockpitChanged.emit()

    @Slot()
    def stepSimulatedBar(self) -> None:
        self._vm.step_simulated_bar()
        self.cockpitChanged.emit()

    @Slot()
    def toggleEmergencyStop(self) -> None:
        if self._paper_ctrl.emergencyStopActive:
            self._paper_ctrl.clearEmergencyStop("human_risk_owner")
        else:
            self._paper_ctrl.triggerEmergencyStop("상황실 수동 비상 정지")
        self.cockpitChanged.emit()


class ResearchAppController(QObject):
    """QML-facing controller separating view state from background compute/storage."""

    activeTabChanged = Signal()
    cockpitModeChanged = Signal()
    settingsChanged = Signal()
    statusChanged = Signal()
    workerStateChanged = Signal()
    settingsDialogRequested = Signal()

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        settings_store: UISettingsStore | None = None,
        task_runner: BackgroundTaskRunner | None = None,
        catalog_source_factory: SourceFactory | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config if config is not None else AppConfig.from_env()
        self._settings_store = (
            settings_store
            if settings_store is not None
            else UISettingsStore(self._config.data_dir)
        )
        self._runner = (
            task_runner if task_runner is not None else BackgroundTaskRunner(max_workers=2)
        )
        loaded, load_warning = self._settings_store.load_or_default()
        self._settings: UISettings = loaded
        self._status: UIStatusState = (
            UIStatusState.error(
                "Loaded default UI settings after read warning",
                detail=load_warning,
            )
            if load_warning is not None
            else UIStatusState.ready()
        )
        self._busy = False
        self._progress_percent = 0
        self._active_task_label = ""
        self._active_task_id: str | None = None
        self._settings_dirty = False
        self._closed = False

        self._dispatcher = _WorkerDispatcher(self)
        self._dispatcher.progressReceived.connect(self._on_worker_progress)
        self._dispatcher.resultReceived.connect(self._on_worker_result)
        self._catalog_ctrl = DataCatalogController(self, source_factory=catalog_source_factory)
        self._backtest_ctrl = BacktestController(self)
        self._charts_ctrl = ChartsController(self)
        self._research_ctrl = ResearchController(self)
        self._blind_replay_ctrl = BlindReplayController(self)
        self._paper_ctrl = PaperRiskController(self)
        self._cockpit_ctrl = MacroCockpitController(self, self._paper_ctrl)
        self._cockpit_mode = True
        self._advanced_mode = False
        self._backtest_ctrl.runCompleted.connect(self._charts_ctrl.register_run)

    @Property(QObject, constant=True)
    def cockpit(self) -> MacroCockpitController:
        return self._cockpit_ctrl

    @Property(bool, notify=cockpitModeChanged)
    def cockpitMode(self) -> bool:
        return self._cockpit_mode

    @Property(bool, notify=cockpitModeChanged)
    def advancedMode(self) -> bool:
        return self._advanced_mode

    @Slot(bool)
    def setCockpitMode(self, enabled: bool) -> None:
        next_val = bool(enabled)
        if self._cockpit_mode != next_val:
            self._cockpit_mode = next_val
            self.cockpitModeChanged.emit()

    @Slot(bool)
    def setAdvancedMode(self, enabled: bool) -> None:
        next_val = bool(enabled)
        if self._advanced_mode != next_val:
            self._advanced_mode = next_val
            self.cockpitModeChanged.emit()

    @Property(QObject, constant=True)
    def catalog(self) -> DataCatalogController:
        return self._catalog_ctrl

    @Property(QObject, constant=True)
    def backtest(self) -> BacktestController:
        return self._backtest_ctrl

    @Property(QObject, constant=True)
    def charts(self) -> ChartsController:
        return self._charts_ctrl

    @Property(QObject, constant=True)
    def research(self) -> ResearchController:
        return self._research_ctrl

    @Property(QObject, constant=True)
    def blindReplay(self) -> BlindReplayController:
        return self._blind_replay_ctrl

    @Property(QObject, constant=True)
    def paper(self) -> PaperRiskController:
        return self._paper_ctrl

    # ---- Immutable Safety Properties ----
    @Property(bool, constant=True)
    def liveTradingEnabled(self) -> bool:
        return False

    @Property(str, constant=True)
    def simulationBannerText(self) -> str:
        return "모의투자 전용 · 읽기 전용 시세 · 실거래 주문 차단"

    @Property(str, constant=True)
    def dataDirPath(self) -> str:
        return str(self._config.data_dir)

    # ---- Navigation & Workspace Tabs ----
    @Property(int, notify=activeTabChanged)
    def activeTabIndex(self) -> int:
        return self._settings.active_tab.index

    @Property(str, notify=activeTabChanged)
    def activeTabId(self) -> str:
        return self._settings.active_tab.value

    @Property("QVariantList", constant=True)
    def workspaceTabs(self) -> list[dict[str, object]]:
        step_badges = ("①", "②", "③", "④", "⑤", "⑥")
        short_labels = ("데이터", "백테스트", "차트·비교", "AI 리서치", "블라인드", "모의투자")
        return [
            {
                "id": tab.value,
                "index": tab.index,
                "stepBadge": step_badges[tab.index],
                "shortLabel": short_labels[tab.index],
                "label": tab.label,
                "shortcut": tab.shortcut,
                "description": tab.description,
                "iconName": tab.icon_name,
            }
            for tab in WorkspaceTab
        ]

    @Property("QVariantList", constant=True)
    def shortcutHints(self) -> list[dict[str, str]]:
        return [s.as_dict() for s in DEFAULT_KEYBOARD_SHORTCUTS]

    # ---- Theme & Accessibility ----
    @Property(str, notify=settingsChanged)
    def themeVariant(self) -> str:
        return self._settings.theme_variant.value

    @Property(bool, notify=settingsChanged)
    def highContrast(self) -> bool:
        return self._settings.high_contrast

    @Property(float, notify=settingsChanged)
    def fontScale(self) -> float:
        return self._settings.font_scale

    @Property(bool, notify=settingsChanged)
    def reduceMotion(self) -> bool:
        return self._settings.reduce_motion

    @Property(bool, notify=settingsChanged)
    def sidebarCollapsed(self) -> bool:
        return self._settings.sidebar_collapsed

    @Property("QVariantMap", notify=settingsChanged)
    def themeTokens(self) -> dict[str, object]:
        return theme_for_variant(
            self._settings.theme_variant,
            font_scale=self._settings.font_scale,
        ).as_dict()

    # ---- Status & Async Worker Progress ----
    @Property(str, notify=statusChanged)
    def statusKind(self) -> str:
        return self._status.kind.value

    @Property(str, notify=statusChanged)
    def statusMessage(self) -> str:
        return self._status.message

    @Property(str, notify=statusChanged)
    def statusDetail(self) -> str:
        return self._status.detail

    @Property(bool, notify=statusChanged)
    def statusRecoverable(self) -> bool:
        return self._status.recoverable

    @Property(bool, notify=workerStateChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(int, notify=workerStateChanged)
    def progressPercent(self) -> int:
        return self._progress_percent

    @Property(str, notify=workerStateChanged)
    def activeTaskLabel(self) -> str:
        return self._active_task_label

    @Property(bool, notify=workerStateChanged)
    def hasError(self) -> bool:
        return self._status.kind is UIStatusKind.ERROR

    # ---- Slots Exposed to QML ----
    def _update_settings(self, updated: UISettings, *, persist: bool = True) -> None:
        self._settings = updated
        if persist:
            try:
                self._settings_store.save(updated)
                self._settings_dirty = False
            except StorageError as exc:
                self._settings_dirty = True
                self._set_status(UIStatusState.error("Failed saving UI settings", detail=str(exc)))
        self.settingsChanged.emit()

    def _set_status(self, state: UIStatusState) -> None:
        self._status = state
        self.statusChanged.emit()

    @Slot(int)
    def selectTab(self, tab_index: int) -> None:
        try:
            tab = WorkspaceTab.from_index(int(tab_index))
        except ValidationError as exc:
            self._set_status(UIStatusState.error("Invalid workspace tab", detail=str(exc)))
            return
        if self._cockpit_mode:
            self._cockpit_mode = False
            self.cockpitModeChanged.emit()
        if tab is self._settings.active_tab:
            return
        self._update_settings(
            UISettings(
                theme_variant=self._settings.theme_variant,
                font_scale=self._settings.font_scale,
                high_contrast=self._settings.high_contrast,
                reduce_motion=self._settings.reduce_motion,
                active_tab=tab,
                sidebar_collapsed=self._settings.sidebar_collapsed,
                simulation_only=True,
            ),
            persist=True,
        )
        self.activeTabChanged.emit()

    @Slot(str)
    def selectTabById(self, tab_id: str) -> None:
        try:
            tab = WorkspaceTab(tab_id)
        except ValueError as exc:
            self._set_status(UIStatusState.error("Unknown workspace tab", detail=str(exc)))
            return
        self.selectTab(tab.index)

    @Slot(int, str)
    def navigateWithSnapshot(self, tab_index: int, snapshot_id: str) -> None:
        clean_id = snapshot_id.strip()
        if clean_id:
            self._catalog_ctrl.selectSnapshot(clean_id)
        self.selectTab(tab_index)

    @Slot(str)
    def setThemeVariant(self, variant_name: str) -> None:
        try:
            variant = ThemeVariant(variant_name)
        except ValueError as exc:
            self._set_status(UIStatusState.error("지원하지 않는 테마", detail=str(exc)))
            return
        self._update_settings(
            UISettings(
                theme_variant=variant,
                font_scale=self._settings.font_scale,
                high_contrast=variant is ThemeVariant.HIGH_CONTRAST,
                reduce_motion=self._settings.reduce_motion,
                active_tab=self._settings.active_tab,
                sidebar_collapsed=self._settings.sidebar_collapsed,
                simulation_only=True,
            ),
            persist=True,
        )

    @Slot()
    def toggleHighContrast(self) -> None:
        next_variant = (
            ThemeVariant.DARK_SLATE
            if self._settings.high_contrast
            else ThemeVariant.HIGH_CONTRAST
        )
        self.setThemeVariant(next_variant.value)

    @Slot(float)
    def adjustFontScale(self, delta: float) -> None:
        target = max(MIN_FONT_SCALE, min(MAX_FONT_SCALE, round(self._settings.font_scale + delta, 2)))
        self.setFontScale(target)

    @Slot(float)
    def setFontScale(self, scale: float) -> None:
        try:
            updated = UISettings(
                theme_variant=self._settings.theme_variant,
                font_scale=float(scale),
                high_contrast=self._settings.high_contrast,
                reduce_motion=self._settings.reduce_motion,
                active_tab=self._settings.active_tab,
                sidebar_collapsed=self._settings.sidebar_collapsed,
                simulation_only=True,
            )
        except ValidationError as exc:
            self._set_status(UIStatusState.error("잘못된 글자 배율", detail=str(exc)))
            return
        self._update_settings(updated, persist=True)

    @Slot(bool)
    def setReduceMotion(self, enabled: bool) -> None:
        self._update_settings(
            UISettings(
                theme_variant=self._settings.theme_variant,
                font_scale=self._settings.font_scale,
                high_contrast=self._settings.high_contrast,
                reduce_motion=bool(enabled),
                active_tab=self._settings.active_tab,
                sidebar_collapsed=self._settings.sidebar_collapsed,
                simulation_only=True,
            ),
            persist=True,
        )

    @Slot(bool)
    def setSidebarCollapsed(self, collapsed: bool) -> None:
        self._update_settings(
            UISettings(
                theme_variant=self._settings.theme_variant,
                font_scale=self._settings.font_scale,
                high_contrast=self._settings.high_contrast,
                reduce_motion=self._settings.reduce_motion,
                active_tab=self._settings.active_tab,
                sidebar_collapsed=bool(collapsed),
                simulation_only=True,
            ),
            persist=True,
        )

    @Slot(str, str)
    def reportError(self, message: str, detail: str = "") -> None:
        self._set_status(UIStatusState.error(message, detail=detail))

    @Slot()
    def clearStatus(self) -> None:
        self._set_status(UIStatusState.ready())

    @Slot()
    def cancelActiveTask(self) -> None:
        if self._active_task_id is not None and self._runner.cancel(self._active_task_id):
            self._set_status(UIStatusState.loading("작업을 안전하게 중단하는 중...", detail=""))
        elif self._status.kind is UIStatusKind.ERROR:
            self.clearStatus()

    def run_async_task(
        self,
        label: str,
        fn: WorkerTaskFn,
        *,
        on_success: Callable[[Any], None] | None = None,
        on_error: Callable[[WorkerResult], None] | None = None,
    ) -> str:
        """Schedule heavy work off the GUI thread and return `task_id`."""
        self._busy = True
        self._progress_percent = 0
        self._active_task_label = label
        self._set_status(UIStatusState.loading(label))
        self.workerStateChanged.emit()

        def _relay_progress(prog: WorkerProgress) -> None:
            self._dispatcher.progressReceived.emit(prog)

        def _relay_done(result: WorkerResult) -> None:
            self._dispatcher.resultReceived.emit(result, on_success, on_error)

        task_id = self._runner.submit(
            label,
            fn,
            on_progress=_relay_progress,
            on_done=_relay_done,
        )
        self._active_task_id = task_id
        return task_id

    @Slot(object)
    def _on_worker_progress(self, progress: WorkerProgress) -> None:
        if progress.task_id != self._active_task_id:
            return
        self._progress_percent = progress.percent
        detail = progress.message or f"{progress.completed}/{progress.total}"
        self._set_status(UIStatusState.loading(progress.label, detail=detail))
        self.workerStateChanged.emit()

    @Slot(object, object, object)
    def _on_worker_result(
        self,
        result: WorkerResult,
        on_success: Callable[[Any], None] | None,
        on_error: Callable[[WorkerResult], None] | None,
    ) -> None:
        self._busy = False
        self._active_task_id = None
        self._active_task_label = ""
        if result.status is WorkerStatus.SUCCEEDED:
            self._progress_percent = 100
            self._set_status(UIStatusState.ready(f"{result.label} 완료"))
            self.workerStateChanged.emit()
            if on_success is not None:
                on_success(result.value)
            return

        self._progress_percent = 0
        if result.status is WorkerStatus.CANCELLED:
            self._set_status(UIStatusState.cancelled(f"{result.label} 취소됨"))
        else:
            self._set_status(
                UIStatusState.error(
                    f"{result.label} 실패",
                    detail=result.error_message or result.error_code or "알 수 없는 오류",
                )
            )
        self.workerStateChanged.emit()
        if on_error is not None:
            on_error(result)

    @Slot()
    def shutdown(self) -> None:
        """Idempotently drain active worker tasks cleanly on exit."""
        if self._closed:
            return
        self._closed = True
        self._runner.shutdown(wait=True, cancel_running=True)


def create_qml_engine(
    *,
    config: AppConfig | None = None,
    settings_store: UISettingsStore | None = None,
    controller: ResearchAppController | None = None,
) -> tuple[QQmlApplicationEngine, ResearchAppController]:
    """Instantiate QQmlApplicationEngine with Basic style and strict warning verification."""
    if QGuiApplication.instance() is None:
        raise ValidationError("QGuiApplication must be initialized before create_qml_engine")

    QQuickStyle.setStyle("Basic")
    ensure_chart_qml_registered()
    ctrl = (
        controller
        if controller is not None
        else ResearchAppController(config=config, settings_store=settings_store)
    )
    engine = QQmlApplicationEngine()
    qml_errors: list[str] = []
    engine.warnings.connect(lambda errs: qml_errors.extend(e.toString() for e in errs))
    engine.rootContext().setContextProperty("appController", ctrl)

    main_qml = QML_DIR / "Main.qml"
    if not main_qml.exists():
        ctrl.shutdown()
        raise ValidationError(f"QML entry file missing: {main_qml}")
    engine.load(QUrl.fromLocalFile(str(main_qml)))

    if qml_errors or not engine.rootObjects():
        ctrl.shutdown()
        detail = "; ".join(qml_errors) if qml_errors else "rootObjects is empty"
        raise RuntimeError(f"Failed loading QML UI: {detail}")

    return engine, ctrl


def launch_ui(config: AppConfig | None = None, *, smoke_test: bool = False) -> int:
    """Launch desktop Qt Quick / QML workstation or execute headless smoke check."""
    app = QGuiApplication.instance()
    owns_app = False
    if app is None:
        app = QGuiApplication(["cryptoquanttrading-ui"])
        owns_app = True

    engine, ctrl = create_qml_engine(config=config)
    app.aboutToQuit.connect(ctrl.shutdown)

    if smoke_test:
        QCoreApplication.processEvents()
        ctrl.shutdown()
        del engine
        return 0

    root_window = engine.rootObjects()[0]
    try:
        # Main.qml keeps visible=false so headless tests and smoke checks do not pop windows;
        # reveal and focus the desktop window only for interactive runs.
        if hasattr(root_window, "show"):
            root_window.show()
        root_window.setProperty("visible", True)
        if hasattr(root_window, "raise_"):
            root_window.raise_()
        if hasattr(root_window, "requestActivate"):
            root_window.requestActivate()
        QCoreApplication.processEvents()
        if owns_app:
            return int(app.exec())
        return 0
    finally:
        if hasattr(root_window, "close"):
            root_window.close()
        ctrl.shutdown()
        del engine
