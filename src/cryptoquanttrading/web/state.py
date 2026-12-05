"""Headless session state holding pure-Python ViewModels without Qt."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research import LedgerClaimCategory
from cryptoquanttrading.errors import SimulationError, StorageError, ValidationError
from cryptoquanttrading.storage.phase16_store import Phase16Store
from cryptoquanttrading.storage.theme_store import ThemeStore
from cryptoquanttrading.ui.backtest_vm import BacktestRunOutput, BacktestViewModel
from cryptoquanttrading.ui.blind_replay_vm import BlindReplayFrameState, BlindReplayViewModel
from cryptoquanttrading.ui.catalog_vm import (
    DataCatalogViewModel,
    SourceFactory,
    parse_utc_timestamp,
)
from cryptoquanttrading.ui.chart_viewport import (
    ChartFrame,
    build_strategy_comparison_rows,
    frame_from_backtest_output,
)
from cryptoquanttrading.ui.design_system import (
    DEFAULT_KEYBOARD_SHORTCUTS,
    ThemeVariant,
    WorkspaceTab,
    theme_for_variant,
)
from cryptoquanttrading.ui.macro_vm import MacroCockpitViewModel
from cryptoquanttrading.ui.paper_vm import PaperRiskViewModel
from cryptoquanttrading.ui.phase16 import Phase16
from cryptoquanttrading.ui.research_vm import AnalysisRunResult, ResearchViewModel
from cryptoquanttrading.ui.settings import UISettings, UISettingsStore
from cryptoquanttrading.ui.situation_vm import SituationRoomViewModel
from cryptoquanttrading.ui.theme_desk import ThemeDesk
from cryptoquanttrading.web.errors import ApiError
from cryptoquanttrading.web.tasks import TaskManager

_MAX_RETAINED_RUNS = 16


def serialize_chart_frame(frame: ChartFrame | None) -> dict[str, object] | None:
    """Serialize ChartFrame into JSON-safe plain dicts/lists."""
    if frame is None:
        return None
    return {
        "total_bars_available": frame.total_bars_available,
        "window_start": frame.window_start,
        "window_end": frame.window_end,
        "candles": [
            {
                "open_ms": c.open_ms,
                "open": c.open_f,
                "high": c.high_f,
                "low": c.low_f,
                "close": c.close_f,
                "bullish": c.bullish,
            }
            for c in frame.candles
        ],
        "markers": [
            {
                "bar_pos": m.bar_pos,
                "timestamp_ms": m.timestamp_ms,
                "price": m.price_f,
                "is_buy": m.is_buy,
                "fill_id": m.fill_id,
                "qty_text": m.qty_text,
                "price_text": m.price_text,
                "fee_text": m.fee_text,
            }
            for m in frame.markers
        ],
        "equity_points": [
            {
                "x_pos": p.x_pos,
                "timestamp_ms": p.timestamp_ms,
                "value": p.value_f,
                "exact_text": p.exact_text,
            }
            for p in frame.equity_points
        ],
        "drawdown_points": [
            {
                "x_pos": p.x_pos,
                "timestamp_ms": p.timestamp_ms,
                "value": p.value_f,
                "exact_text": p.exact_text,
            }
            for p in frame.drawdown_points
        ],
        "min_price": frame.min_price,
        "max_price": frame.max_price,
        "min_equity": frame.min_equity,
        "max_equity": frame.max_equity,
        "max_drawdown_pct": frame.max_drawdown_pct,
        "latest_equity_text": frame.latest_equity_text,
        "max_drawdown_text": frame.max_drawdown_text,
        "cumulative_return_text": frame.cumulative_return_text,
        "blind_cutoff_applied": frame.blind_cutoff_applied,
        "visible_until_iso": frame.visible_until_iso,
    }


class WebSession:
    """Per-process application state wiring all 6+1 ViewModels and task runner."""

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        settings_store: UISettingsStore | None = None,
        catalog_source_factory: SourceFactory | None = None,
        task_manager: TaskManager | None = None,
        allow_live_market: bool = False,
    ) -> None:
        self.config = config if config is not None else AppConfig.from_env()
        self.settings_store = (
            settings_store if settings_store is not None else UISettingsStore(self.config.data_dir)
        )
        loaded, load_warning = self.settings_store.load_or_default()
        self.settings: UISettings = loaded
        self.settings_load_warning: str | None = load_warning
        self.tasks = task_manager if task_manager is not None else TaskManager()
        self.lock = threading.RLock()

        # ViewModels
        self.catalog_vm = DataCatalogViewModel(
            self.config.data_dir,
            source_factory=catalog_source_factory,
        )
        self.backtest_vm = BacktestViewModel(self.config.data_dir)
        self.research_vm = ResearchViewModel(self.config.data_dir)
        self.blind_vm = BlindReplayViewModel(self.config.data_dir)
        self.paper_vm = PaperRiskViewModel(self.config.data_dir)
        self.cockpit_vm = MacroCockpitViewModel(self.config.data_dir, self.paper_vm)
        phase16_store = Phase16Store(self.config.data_dir)
        ai = SituationGatewayAI(usage=phase16_store.ai_usage)
        self.situation_vm = SituationRoomViewModel(
            self.config.data_dir,
            ai=ai,
            allow_live_market=allow_live_market,
        )
        self.phase16 = Phase16(phase16_store, ai, collect_news=allow_live_market)
        self.theme_desk = ThemeDesk(ThemeStore(self.config.data_dir), allow_live_market)

        # Shared workspace selection
        initial_snapshots = self.catalog_vm.list_snapshots()
        self.selected_snapshot_id: str = (
            str(initial_snapshots[0]["snapshot_id"]) if initial_snapshots else ""
        )
        self.last_quality_summary: dict[str, object] | None = None
        self.last_quality_text: str = "아직 시세 품질 점검이나 스냅샷 조회를 실행하지 않았습니다."
        self.cockpit_mode: bool = False

        # Backtest / Charts shared state
        self.runs: dict[str, BacktestRunOutput] = {}
        self.run_order: list[str] = []
        self.active_run_id: str = ""
        self.latest_output: BacktestRunOutput | None = None

        # Research tab transient state
        self.active_experiment_id: str = ""
        self.active_experiment_detail: dict[str, object] = {}
        exps = self.research_vm.list_experiments()
        if exps:
            self.active_experiment_id = str(exps[0]["experiment_id"])
            self.active_experiment_detail = self.research_vm.get_experiment_detail(
                self.active_experiment_id
            )
        self.evidence_rows: list[dict[str, object]] = []
        self.scenario_rows: list[dict[str, object]] = []
        self.revision_rows: list[dict[str, object]] = []
        self.analyst_status_text: str = "아직 시나리오 분석을 실행하지 않았습니다"
        self.active_forecast_id: str = ""
        self.forecast_ids: list[str] = []
        self.evidence_seq: int = 0
        self.last_export_files: dict[str, dict[str, str]] = {}
        self.allowed_exports: dict[str, Path] = {}

        # Blind replay state
        self.blind_state: BlindReplayFrameState | None = None

        # Macro cockpit filter
        self.cockpit_feed_filter: str = "all"

    # ---- App / Settings ----
    def app_metadata(self) -> dict[str, object]:
        step_badges = ("①", "②", "③", "④", "⑤", "⑥")
        short_labels = ("데이터", "백테스트", "차트·비교", "AI 리서치", "블라인드", "모의투자")
        tabs = [
            {
                "id": tab.value,
                "index": tab.index,
                "step_badge": step_badges[tab.index],
                "short_label": short_labels[tab.index],
                "label": tab.label,
                "shortcut": tab.shortcut,
                "description": tab.description,
                "icon_name": tab.icon_name,
            }
            for tab in WorkspaceTab
        ]
        return {
            "live_trading_enabled": False,
            "simulation_only": True,
            "simulation_banner_text": "모의투자 전용 · 읽기 전용 시세 · 실거래 주문 차단",
            "data_dir_path": str(self.config.data_dir),
            "workspace_tabs": tabs,
            "shortcut_hints": [s.as_dict() for s in DEFAULT_KEYBOARD_SHORTCUTS],
            "settings_load_warning": self.settings_load_warning,
        }

    def settings_payload(self) -> dict[str, object]:
        return {
            **self.settings.as_dict(),
            "theme_tokens": theme_for_variant(
                self.settings.theme_variant,
                font_scale=self.settings.font_scale,
            ).as_dict(),
        }

    def update_settings(
        self,
        *,
        theme_variant: str | None = None,
        font_scale: float | None = None,
        high_contrast: bool | None = None,
        reduce_motion: bool | None = None,
        active_tab: str | None = None,
        sidebar_collapsed: bool | None = None,
    ) -> dict[str, object]:
        with self.lock:
            cur = self.settings
            variant = cur.theme_variant
            if theme_variant is not None:
                try:
                    variant = ThemeVariant(theme_variant)
                except ValueError as exc:
                    raise ValidationError(f"지원하지 않는 테마예요: {theme_variant}") from exc
            if high_contrast is True:
                variant = ThemeVariant.HIGH_CONTRAST
            elif high_contrast is False and variant is ThemeVariant.HIGH_CONTRAST:
                variant = ThemeVariant.DARK_SLATE

            tab = cur.active_tab
            if active_tab is not None:
                try:
                    tab = WorkspaceTab(active_tab)
                except ValueError as exc:
                    raise ValidationError(f"존재하지 않는 탭이에요: {active_tab}") from exc

            updated = UISettings(
                theme_variant=variant,
                font_scale=cur.font_scale if font_scale is None else float(font_scale),
                high_contrast=variant is ThemeVariant.HIGH_CONTRAST,
                reduce_motion=cur.reduce_motion if reduce_motion is None else bool(reduce_motion),
                active_tab=tab,
                sidebar_collapsed=(
                    cur.sidebar_collapsed if sidebar_collapsed is None else bool(sidebar_collapsed)
                ),
                simulation_only=True,
            )
            self.settings_store.save(updated)
            self.settings = updated
            return self.settings_payload()

    def selection_payload(self) -> dict[str, object]:
        return {
            "selected_snapshot_id": self.selected_snapshot_id,
            "active_tab": self.settings.active_tab.value,
            "active_tab_index": self.settings.active_tab.index,
            "active_run_id": self.active_run_id,
            "cockpit_mode": self.cockpit_mode,
        }

    def update_selection(
        self,
        *,
        selected_snapshot_id: str | None = None,
        active_tab: str | None = None,
        active_tab_index: int | None = None,
        cockpit_mode: bool | None = None,
    ) -> dict[str, object]:
        with self.lock:
            if selected_snapshot_id is not None:
                self.selected_snapshot_id = selected_snapshot_id.strip()
            target_tab: str | None = None
            if active_tab is not None:
                target_tab = active_tab
            elif active_tab_index is not None:
                target_tab = WorkspaceTab.from_index(int(active_tab_index)).value
            if target_tab is not None:
                self.update_settings(active_tab=target_tab)
            if cockpit_mode is not None:
                self.cockpit_mode = bool(cockpit_mode)
            return self.selection_payload()

    # ---- Catalog helpers ----
    def snapshot_choices(self) -> list[dict[str, object]]:
        tf_labels = {
            "1m": "1분봉",
            "5m": "5분봉",
            "15m": "15분봉",
            "1h": "1시간봉",
            "4h": "4시간봉",
            "1d": "일봉",
        }
        snapshots = self.catalog_vm.list_snapshots()
        choices: list[dict[str, object]] = []
        for row in snapshots:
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

    # ---- Backtest & Charts helpers ----
    def register_backtest_output(self, output: BacktestRunOutput) -> dict[str, object]:
        with self.lock:
            self.latest_output = output
            self.runs[output.run_id] = output
            if output.run_id not in self.run_order:
                self.run_order.append(output.run_id)
            while len(self.run_order) > _MAX_RETAINED_RUNS:
                evicted_id = self.run_order.pop(0)
                if evicted_id != output.run_id:
                    self.runs.pop(evicted_id, None)
            self.active_run_id = output.run_id
            return {
                "run_id": output.run_id,
                "summary": output.summary_dict(),
                "trades": output.trades_rows(),
            }

    def list_runs(self) -> list[dict[str, object]]:
        with self.lock:
            return [self.runs[rid].summary_dict() for rid in self.run_order if rid in self.runs]

    def get_run(self, run_id: str) -> BacktestRunOutput:
        with self.lock:
            out = self.runs.get(run_id)
        if out is None:
            raise ApiError(404, "실행 기록을 찾을 수 없어요", "먼저 ② 백테스트 탭에서 실행해 주세요.")
        return out

    def chart_payload(
        self,
        run_id: str,
        *,
        window_start: int | None = None,
        window_end: int | None = None,
        max_bars: int = 240,
    ) -> dict[str, object]:
        out = self.get_run(run_id)
        frame = frame_from_backtest_output(
            out,
            window_start=window_start,
            window_end=window_end,
            max_bars=max(20, min(2000, int(max_bars))),
        )
        return {
            "run_id": out.run_id,
            "summary": out.summary_dict(),
            "frame": serialize_chart_frame(frame),
        }

    def comparison_payload(self, run_ids: list[str] | None = None) -> dict[str, object]:
        with self.lock:
            if run_ids:
                selected = [self.runs[rid] for rid in run_ids if rid in self.runs]
            else:
                selected = [self.runs[rid] for rid in self.run_order if rid in self.runs]
        rows, warnings = build_strategy_comparison_rows(selected)
        return {"rows": rows, "warnings": warnings}

    # ---- Research helpers ----
    def research_state_payload(self) -> dict[str, object]:
        with self.lock:
            base = self.latest_output.strategy_id if self.latest_output is not None else "전략실험"
            suggested_name = f"{base}_실험{len(self.research_vm.list_experiments()) + 1:02d}"
            suggested_forecast = f"예측_{len(self.forecast_ids) + 1:02d}"
            return {
                "active_experiment_id": self.active_experiment_id,
                "active_experiment_detail": self.active_experiment_detail,
                "fact_evidence": [r for r in self.evidence_rows if r.get("admissible")],
                "rumor_evidence": [r for r in self.evidence_rows if not r.get("admissible")],
                "scenario_rows": self.scenario_rows,
                "revision_rows": self.revision_rows,
                "analyst_status_text": self.analyst_status_text,
                "active_forecast_id": self.active_forecast_id,
                "suggested_forecast_id": suggested_forecast,
                "suggested_experiment_name": suggested_name,
                "last_export_files": self.last_export_files,
            }

    def apply_analysis_result(self, res: AnalysisRunResult) -> dict[str, object]:
        with self.lock:
            self.active_forecast_id = res.outcome.forecast.forecast_id
            if self.active_forecast_id not in self.forecast_ids:
                self.forecast_ids.append(self.active_forecast_id)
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
            self.analyst_status_text = (
                f"{status_ko} · 판단: {decision_ko}"
                if not reason
                else f"{status_ko} ({reason}) · 판단: {decision_ko}"
            )
            self.evidence_rows = [*res.admissible_rows, *res.excluded_rows]
            self.scenario_rows = list(res.scenario_rows)
            self.revision_rows = list(res.revision_rows)
            return self.research_state_payload()

    def add_evidence(
        self,
        *,
        summary: str,
        source_name: str,
        is_fact: bool | None = None,
        category_str: str | None = None,
        source_url: str = "",
        snapshot_id: str | None = None,
        evidence_id: str | None = None,
        published_at_iso: str | None = None,
        observed_at_iso: str | None = None,
    ) -> dict[str, object]:
        if not summary.strip():
            raise ValidationError("근거 요약을 한 줄 이상 입력해 주세요.")
        with self.lock:
            now = datetime.now(UTC)
            if category_str and category_str.strip():
                category = LedgerClaimCategory(category_str.strip().lower())
                fact_flag = category is LedgerClaimCategory.VERIFIED_FACT
            else:
                fact_flag = True if is_fact is None else bool(is_fact)
                category = (
                    LedgerClaimCategory.VERIFIED_FACT
                    if fact_flag
                    else LedgerClaimCategory.UNCONFIRMED_RUMOR
                )
            self.evidence_seq += 1
            prefix = "사실" if fact_flag else "루머"
            eid = (
                evidence_id.strip()
                if evidence_id and evidence_id.strip()
                else f"{prefix}-{now.strftime('%H%M%S')}-{self.evidence_seq:03d}"
            )
            src = source_name.strip() or ("직접 확인" if fact_flag else "출처 미상")
            pub_dt = (
                parse_utc_timestamp(published_at_iso)
                if published_at_iso and published_at_iso.strip()
                else now
            )
            obs_dt = (
                parse_utc_timestamp(observed_at_iso)
                if observed_at_iso and observed_at_iso.strip()
                else now
            )
            snap = (
                snapshot_id.strip()
                if snapshot_id and snapshot_id.strip()
                else (self.selected_snapshot_id or None)
            )
            self.research_vm.add_evidence_record(
                evidence_id=eid,
                category=category,
                source_name=src,
                summary=summary.strip(),
                source_url=source_url.strip(),
                snapshot_id=snap,
                published_at=pub_dt,
                observed_at=obs_dt,
            )
            adm, exc = self.research_vm.inspect_evidence(max(now, obs_dt, pub_dt))
            self.evidence_rows = [*adm, *exc]
            return self.research_state_payload()

    def register_exports(self, paths: dict[str, str]) -> dict[str, object]:
        with self.lock:
            files: dict[str, dict[str, str]] = {}
            for kind, raw_path in paths.items():
                p = Path(raw_path).resolve()
                self.allowed_exports[p.name] = p
                files[kind] = {
                    "filename": p.name,
                    "download_url": f"/api/research/exports/{p.name}",
                }
            self.last_export_files = files
            return self.research_state_payload()

    def resolve_export_file(self, filename: str) -> Path:
        if "/" in filename or "\\" in filename or ".." in filename:
            raise ApiError(400, "잘못된 파일 이름이에요", "허용된 보고서 파일만 내려받을 수 있어요.")
        with self.lock:
            target = self.allowed_exports.get(filename)
        if target is None or not target.is_file():
            raise ApiError(404, "보고서 파일을 찾을 수 없어요", "먼저 보고서 내보내기를 실행해 주세요.")
        return target

    # ---- Blind replay helpers ----
    def serialize_blind_state(self, state: BlindReplayFrameState | None = None) -> dict[str, object]:
        st = state if state is not None else self.blind_state
        if st is None:
            return {
                "started": False,
                "phase": "initial",
                "masked_display": {},
                "chart_frame": None,
                "sma_fast_text": "n/a",
                "sma_slow_text": "n/a",
                "predictions": [],
                "scorecard": {},
            }
        preds: list[dict[str, object]] = []
        for p in st.predictions:
            row = dict(p)
            rev = p.get("revealed_outcome")
            if isinstance(rev, dict):
                row["realized_outcome"] = str(rev.get("realized_outcome", ""))
                row["realized_return"] = str(rev.get("realized_return", ""))
            else:
                row["realized_outcome"] = "PENDING"
                row["realized_return"] = "-"
            preds.append(row)
        return {
            "started": True,
            "phase": st.phase,
            "masked_display": dict(st.masked_display),
            "chart_frame": serialize_chart_frame(st.chart_frame),
            "sma_fast_text": st.sma_fast_text,
            "sma_slow_text": st.sma_slow_text,
            "predictions": preds,
            "scorecard": dict(st.scorecard),
        }

    # ---- Paper helpers ----
    def paper_state_payload(self) -> dict[str, object]:
        current = self.paper_vm.coordinator_mode.value
        specs = (
            ("rule_only", "규칙 기반 전용", "검증된 전략 규칙만으로 판단합니다. AI는 관여하지 않습니다."),
            ("hybrid", "규칙 + AI 검수", "규칙 신호를 AI가 검토해 위험하면 보류(WAIT)로 낮춥니다."),
            (
                "ai_advisory",
                "AI 참고 + 위험한도 강제",
                "AI 의견을 참고하되 위험 한도(RiskGate)는 항상 강제 적용됩니다.",
            ),
        )
        emergency_active = self.paper_vm.risk_gate.is_emergency_stop_active
        emergency_text = (
            "비상 정지 중 · 모든 모의 주문이 차단됩니다 (해제는 담당자 확인 후 가능)"
            if emergency_active
            else "정상 운영 · 위험 한도 안에서만 모의 체결됩니다"
        )
        return {
            "wallet": self.paper_vm.wallet_snapshot(),
            "health": self.paper_vm.health_snapshot(),
            "decision_history": self.paper_vm.decision_history(),
            "audit_records": self.paper_vm.risk_audit_rows(),
            "coordinator_mode": current,
            "mode_cards": [
                {"mode": code, "title": title, "description": desc, "selected": code == current}
                for code, title, desc in specs
            ],
            "emergency_stop_active": emergency_active,
            "emergency_status_text": emergency_text,
            "live_order_controls_present": False,
        }

    # ---- Macro cockpit helpers ----
    def cockpit_payload(self) -> dict[str, object]:
        return {
            "summary": self.cockpit_vm.summary_payload(),
            "feed_filter": self.cockpit_feed_filter,
            "feed_rows": self.cockpit_vm.feed_rows(self.cockpit_feed_filter),
            "copilot_history": self.cockpit_vm.copilot_history(),
            "audit_logs": self.cockpit_vm.audit_rows(),
            "macro_pins": self.cockpit_vm.macro_pins(),
            "chart_frame": serialize_chart_frame(self.cockpit_vm.chart_frame),
            "live_trading_enabled": False,
        }

    # ---- White House Situation Room helpers ----
    def situation_payload(self) -> dict[str, object]:
        with self.lock:
            return self.situation_vm.payload()

    # ---- Unified dashboard helper ----
    def dashboard_payload(self) -> dict[str, object]:
        with self.lock:
            choices = self.snapshot_choices()
            active_id = self.selected_snapshot_id or (
                str(choices[0]["snapshot_id"]) if choices else ""
            )
            active_choice = next(
                (c for c in choices if str(c["snapshot_id"]) == active_id),
                choices[0] if choices else None,
            )
            snapshot_preview: dict[str, object] | None = None
            if active_choice is not None:
                try:
                    q = self.catalog_vm.query_snapshot(str(active_choice["snapshot_id"]), limit=120)
                    rows = list(q["rows"])
                    if rows:
                        first_close = float(rows[0]["close"])
                        last_close = float(rows[-1]["close"])
                        pct = (
                            ((last_close - first_close) / first_close) * 100.0
                            if first_close > 0
                            else 0.0
                        )
                    else:
                        last_close = 0.0
                        pct = 0.0
                    snapshot_preview = {
                        **active_choice,
                        "latest_close": last_close,
                        "change_pct": round(pct, 2),
                        "candles": [
                            {
                                "open_ms": int(r["open_ms"]),
                                "open": float(r["open"]),
                                "high": float(r["high"]),
                                "low": float(r["low"]),
                                "close": float(r["close"]),
                                "bullish": float(r["close"]) >= float(r["open"]),
                            }
                            for r in rows
                        ],
                    }
                except Exception:
                    snapshot_preview = {**active_choice, "candles": []}

            runs = self.list_runs()
            latest_run = self.latest_output.summary_dict() if self.latest_output is not None else None
            latest_chart = (
                serialize_chart_frame(
                    frame_from_backtest_output(self.latest_output, max_bars=240)
                )
                if self.latest_output is not None
                else None
            )
            experiments = self.research_vm.list_experiments()
            fact_count = sum(1 for r in self.evidence_rows if r.get("admissible"))
            rumor_count = sum(1 for r in self.evidence_rows if not r.get("admissible"))
            blind_state = self.serialize_blind_state()
            paper_state = self.paper_state_payload()
            cockpit_summary = self.cockpit_vm.summary_payload()
            cockpit_feeds = self.cockpit_vm.feed_rows("all")[:4]

            return {
                "live_trading_enabled": False,
                "simulation_only": True,
                "snapshot_count": len(choices),
                "active_snapshot": snapshot_preview,
                "run_count": len(runs),
                "latest_run": latest_run,
                "recent_runs": list(reversed(runs[-5:])),
                "latest_chart_frame": latest_chart,
                "research": {
                    "experiment_count": len(experiments),
                    "fact_count": fact_count,
                    "rumor_count": rumor_count,
                    "analyst_status_text": self.analyst_status_text,
                    "active_forecast_id": self.active_forecast_id,
                },
                "blind": {
                    "started": blind_state["started"],
                    "phase": blind_state["phase"],
                    "prediction_count": len(blind_state["predictions"]),  # type: ignore[arg-type]
                    "scorecard": blind_state["scorecard"],
                },
                "paper": {
                    "wallet": paper_state["wallet"],
                    "health": paper_state["health"],
                    "coordinator_mode": paper_state["coordinator_mode"],
                    "emergency_stop_active": paper_state["emergency_stop_active"],
                    "emergency_status_text": paper_state["emergency_status_text"],
                    "recent_decisions": list(paper_state["decision_history"])[-4:],  # type: ignore[arg-type]
                    "audit_count": len(paper_state["audit_records"]),  # type: ignore[arg-type]
                },
                "cockpit": {
                    "summary": cockpit_summary,
                    "recent_feeds": cockpit_feeds,
                },
            }

    def close(self) -> None:
        self.theme_desk.close()
        self.tasks.shutdown()


def safe_call(fn: Any, error_title: str) -> Any:
    """Invoke a ViewModel helper and translate domain exceptions to ApiError."""
    from cryptoquanttrading.web.errors import from_domain_error

    try:
        return fn()
    except ApiError:
        raise
    except (
        ValidationError,
        StorageError,
        SimulationError,
        ValueError,
    ) as exc:
        raise from_domain_error(exc, error_title) from exc
    except Exception as exc:  # noqa: BLE001
        raise from_domain_error(exc, error_title) from exc
