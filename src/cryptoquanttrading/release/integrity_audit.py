"""Full-pipeline regression, lookahead, reproducibility, and AST invariant audit (P9-A)."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.analytics import build_performance_report
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.paper import (
    ApprovedStrategyCatalog,
    CoordinatorMode,
    ForwardPaperEngine,
    PaperAccountConfig,
    run_controlled_replay_comparison,
)
from cryptoquanttrading.core.research import (
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
    RuleBasedContextAnalyst,
    run_reproducible_experiment,
)
from cryptoquanttrading.core.strategies import SignalSide, default_strategy_registry
from cryptoquanttrading.data.analytics import run_snapshot_report
from cryptoquanttrading.data.backtest import run_snapshot_backtest
from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.data.signals import run_snapshot_signals
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.paper_store import PaperStore
from cryptoquanttrading.storage.research_store import ResearchStore
from cryptoquanttrading.storage.snapshots import create_snapshot, query_snapshot
from cryptoquanttrading.ui.backtest_vm import BacktestRunConfig, BacktestViewModel
from cryptoquanttrading.ui.blind_replay_vm import BlindReplayViewModel
from cryptoquanttrading.ui.catalog_vm import DataCatalogViewModel
from cryptoquanttrading.ui.chart_viewport import frame_from_backtest_output
from cryptoquanttrading.ui.paper_vm import PaperRiskViewModel
from cryptoquanttrading.ui.settings import UISettings

_FORBIDDEN_CORE_TOP_LEVEL = frozenset(
    {
        "sqlite3",
        "duckdb",
        "pyarrow",
        "urllib",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "PySide6",
        "PyQt5",
        "PyQt6",
        "fastapi",
        "starlette",
        "uvicorn",
        "websockets",
        "socket",
        "subprocess",
    }
)
_FORBIDDEN_CORE_INTERNAL_PREFIXES = (
    "cryptoquanttrading.adapters",
    "cryptoquanttrading.storage",
    "cryptoquanttrading.ui",
    "cryptoquanttrading.web",
    "cryptoquanttrading.cli",
    "cryptoquanttrading.release",
)
_FORBIDDEN_ORDER_ENDPOINTS = (
    "/v5/order/create",
    "/v5/order/cancel",
    "/v5/order/amend",
    "/api/v3/order",
    "/v5/execution/list",
)


@dataclass(frozen=True, slots=True)
class CodebaseAuditFinding:
    """Single static invariant violation detected by AST or literal inspection."""

    file_path: str
    category: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {
            "file_path": self.file_path,
            "category": self.category,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class CodebaseAuditReport:
    """Summary of AST purity, live-order prohibition, and safety settings checks."""

    checked_files: int
    findings: tuple[CodebaseAuditFinding, ...]
    simulation_safety_verified: bool

    @property
    def passed(self) -> bool:
        return self.simulation_safety_verified and len(self.findings) == 0

    def as_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "checked_files": self.checked_files,
            "simulation_safety_verified": self.simulation_safety_verified,
            "findings": [f.as_dict() for f in self.findings],
        }


@dataclass(frozen=True, slots=True)
class EndToEndAuditResult:
    """Structured result proving full-stack Phase 1->8 integration, parity, and anti-leak."""

    snapshot_id: str
    tampered_future_snapshot_id: str
    bar_count: int
    backtest_final_equity: str
    report_cumulative_return: str
    experiment_digest: str
    lookahead_past_signals_identical: bool
    strict_vs_theoretical_checked: bool
    blind_replay_lock_verified: bool
    paper_restart_dedup_verified: bool
    ui_vm_parity_verified: bool
    live_trading_enabled: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.snapshot_id,
            "tampered_future_snapshot_id": self.tampered_future_snapshot_id,
            "bar_count": self.bar_count,
            "backtest_final_equity": self.backtest_final_equity,
            "report_cumulative_return": self.report_cumulative_return,
            "experiment_digest": self.experiment_digest,
            "lookahead_past_signals_identical": self.lookahead_past_signals_identical,
            "strict_vs_theoretical_checked": self.strict_vs_theoretical_checked,
            "blind_replay_lock_verified": self.blind_replay_lock_verified,
            "paper_restart_dedup_verified": self.paper_restart_dedup_verified,
            "ui_vm_parity_verified": self.ui_vm_parity_verified,
            "live_trading_enabled": self.live_trading_enabled,
        }


def _default_src_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _check_core_imports(
    file_path: Path,
    tree: ast.AST,
    rel: str,
    findings: list[CodebaseAuditFinding],
) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                top = mod.split(".")[0]
                if top in _FORBIDDEN_CORE_TOP_LEVEL or mod.startswith(
                    _FORBIDDEN_CORE_INTERNAL_PREFIXES
                ):
                    findings.append(
                        CodebaseAuditFinding(
                            file_path=rel,
                            category="core_purity_import",
                            detail=f"forbidden import in core: {mod}",
                        )
                    )
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            mod = node.module
            top = mod.split(".")[0]
            if top in _FORBIDDEN_CORE_TOP_LEVEL or mod.startswith(
                _FORBIDDEN_CORE_INTERNAL_PREFIXES
            ):
                findings.append(
                    CodebaseAuditFinding(
                        file_path=rel,
                        category="core_purity_import",
                        detail=f"forbidden from-import in core: {mod}",
                    )
                )


def _check_live_order_prohibition(
    tree: ast.AST,
    rel: str,
    findings: list[CodebaseAuditFinding],
) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            lower = node.value.lower()
            for endpoint in _FORBIDDEN_ORDER_ENDPOINTS:
                if endpoint in lower:
                    findings.append(
                        CodebaseAuditFinding(
                            file_path=rel,
                            category="forbidden_order_endpoint",
                            detail=f"disallowed exchange order endpoint literal: {endpoint}",
                        )
                    )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "Request":
                for kw in node.keywords:
                    if (
                        kw.arg == "method"
                        and isinstance(kw.value, ast.Constant)
                        and str(kw.value.value).upper() in {"POST", "DELETE", "PUT"}
                    ):
                        findings.append(
                            CodebaseAuditFinding(
                                file_path=rel,
                                category="forbidden_http_write",
                                detail=f"non-GET HTTP request method forbidden: {kw.value.value}",
                            )
                        )


def audit_codebase_invariants(src_root: Path | None = None) -> CodebaseAuditReport:
    """Run static AST purity checks on `core/` and live-order prohibition across `src/`."""
    root = _default_src_root() if src_root is None else Path(src_root)
    if not root.is_dir():
        raise ValidationError(f"source root not found: {root}")

    self_resolved = Path(__file__).resolve()
    core_dir = (root / "core").resolve()
    findings: list[CodebaseAuditFinding] = []
    checked = 0

    for py_file in sorted(root.rglob("*.py")):
        resolved = py_file.resolve()
        if resolved == self_resolved:
            continue
        checked += 1
        rel = str(py_file.relative_to(root)).replace("\\", "/")
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        if resolved.is_relative_to(core_dir):
            _check_core_imports(py_file, tree, rel, findings)
        _check_live_order_prohibition(tree, rel, findings)

    safety_ok = UISettings().simulation_only is True
    _ = AppConfig.from_env({"CQT_DATA_DIR": str(root)})

    return CodebaseAuditReport(
        checked_files=checked,
        findings=tuple(findings),
        simulation_safety_verified=safety_ok,
    )


class DeterministicBatchSource:
    """In-memory deterministic Bybit-compatible source for E2E regression & benchmark checks."""

    def __init__(self, candles: tuple[Candle, ...], *, observed_lag: timedelta | None = None) -> None:
        self._candles = candles
        self._observed_lag = observed_lag

    def fetch_batch(
        self, market: Market, timeframe: Timeframe, start: datetime, end: datetime
    ) -> KlineBatch:
        window = tuple(c for c in self._candles if start <= c.open_time < end)
        if not window:
            return KlineBatch(candles=(), pages=())
        if self._observed_lag is not None:
            adjusted = tuple(
                Candle(
                    market=c.market,
                    timeframe=c.timeframe,
                    open_time=c.open_time,
                    open=c.open,
                    high=c.high,
                    low=c.low,
                    close=c.close,
                    volume=c.volume,
                    available_at=c.close_time + self._observed_lag,
                )
                for c in window
            )
            obs_at = adjusted[-1].available_at
        else:
            adjusted = window
            obs_at = window[-1].close_time
        page = RawPage(
            start=start,
            end=end,
            observed_at=obs_at,
            request_url="https://api.bybit.com/v5/market/kline?mock=deterministic",
            payload={"retCode": 0, "result": {"list": [[str(c.close)] for c in adjusted]}},
        )
        return KlineBatch(candles=adjusted, pages=(page,))


_DeterministicBatchSource = DeterministicBatchSource


def build_deterministic_candles(
    *,
    symbol: str = "BTCUSDT",
    timeframe: Timeframe = Timeframe.HOUR_1,
    count: int = 30,
    start: datetime | None = None,
    spike_from_index: int | None = None,
) -> tuple[Candle, ...]:
    """Build deterministic trending/oscillating OHLCV candles with optional future spike."""
    market = Market(Exchange.BYBIT, MarketKind.SPOT, symbol)
    t0 = start or datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    closes = [
        Decimal("100"), Decimal("99"), Decimal("98"), Decimal("97"), Decimal("98"),
        Decimal("100"), Decimal("102"), Decimal("105"), Decimal("108"), Decimal("112"),
        Decimal("115"), Decimal("117"), Decimal("114"), Decimal("111"), Decimal("108"),
        Decimal("104"), Decimal("101"), Decimal("99"), Decimal("102"), Decimal("106"),
        Decimal("111"), Decimal("116"), Decimal("120"), Decimal("123"), Decimal("119"),
        Decimal("121"), Decimal("125"), Decimal("128"), Decimal("131"), Decimal("135"),
    ]
    out: list[Candle] = []
    for idx in range(count):
        base = closes[idx % len(closes)] + Decimal(idx // len(closes)) * Decimal("3")
        if spike_from_index is not None and idx >= spike_from_index:
            base = base * Decimal("50")
        open_time = t0 + idx * timeframe.duration
        prev = out[-1].close if out else base
        open_p = prev
        high_p = max(open_p, base) + Decimal("2")
        low_p = max(Decimal("1"), min(open_p, base) - Decimal("2"))
        out.append(
            Candle(
                market=market,
                timeframe=timeframe,
                open_time=open_time,
                open=open_p,
                high=high_p,
                low=low_p,
                close=base,
                volume=Decimal("25") + Decimal(idx % 5),
                available_at=open_time + timeframe.duration,
            )
        )
    return tuple(out)


def run_end_to_end_pipeline_audit(
    data_dir: Path,
    *,
    include_ui_vms: bool = True,
) -> EndToEndAuditResult:
    """Execute full Phase 1->8 end-to-end audit verifying parity, reproducibility, and zero leakage."""
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    timeframe = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    count = 30
    end = t0 + count * timeframe.duration

    candles = build_deterministic_candles(symbol="BTCUSDT", timeframe=timeframe, count=count, start=t0)
    catalog = SQLiteCatalog(root)
    src = _DeterministicBatchSource(candles)
    first_ingest = collect(src, catalog, market, timeframe, t0, end)
    second_ingest = collect(src, catalog, market, timeframe, t0, end)
    if first_ingest.inserted_candles != count or second_ingest.inserted_candles != 0:
        raise SimulationError("ingest idempotency check failed")

    snap, quality = create_snapshot(catalog, market, timeframe, t0, end)
    if not quality.complete:
        raise SimulationError("expected complete synthetic snapshot")
    snap_id = str(snap["id"])
    queried = query_snapshot(catalog, snap_id, limit=count)
    if len(queried["rows"]) != count:
        raise SimulationError("DuckDB snapshot row count mismatch")

    # Lookahead invariance: spike bars >= 22 in a separate root and compare signals <= bar 21
    cutoff_idx = 21
    cutoff_as_of = candles[cutoff_idx].close_time
    sig_clean = run_snapshot_signals(
        catalog,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    tampered_dir = root / "_lookahead_probe"
    tampered_cat = SQLiteCatalog(tampered_dir)
    tampered_candles = build_deterministic_candles(
        symbol="BTCUSDT",
        timeframe=timeframe,
        count=count,
        start=t0,
        spike_from_index=cutoff_idx + 1,
    )
    collect(_DeterministicBatchSource(tampered_candles), tampered_cat, market, timeframe, t0, end)
    tampered_snap, _ = create_snapshot(tampered_cat, market, timeframe, t0, end)
    tampered_id = str(tampered_snap["id"])
    sig_tampered = run_snapshot_signals(
        tampered_cat,
        tampered_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    prefix_clean = [s.as_dict() for s in sig_clean.signals if s.observation_as_of <= cutoff_as_of]
    prefix_tamp = [
        s.as_dict() for s in sig_tampered.signals if s.observation_as_of <= cutoff_as_of
    ]
    lookahead_ok = len(prefix_clean) == cutoff_idx + 1 and prefix_clean == prefix_tamp

    # Also verify STRICT_OBSERVED vs THEORETICAL_RECONSTRUCTION boundary when bar observed_at lags
    strict_dir = root / "_strict_probe"
    strict_cat = SQLiteCatalog(strict_dir)
    collect(
        _DeterministicBatchSource(candles, observed_lag=timedelta(hours=2)),
        strict_cat,
        market,
        timeframe,
        t0,
        end,
    )
    strict_snap, _ = create_snapshot(strict_cat, market, timeframe, t0, end)
    sig_strict_point = run_snapshot_signals(
        strict_cat,
        str(strict_snap["id"]),
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        as_of=candles[5].close_time,
    )
    strict_checked = (
        len(sig_strict_point.signals) == 1
        and sig_strict_point.signals[0].side is SignalSide.FLAT
    )

    # Backtest + Analytics + Reproducible ResearchStore parity
    rule = ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5"))
    bt_res = run_snapshot_backtest(
        catalog,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    expected_final = bt_res.final_cash + bt_res.final_position.quantity * candles[-1].close
    if bt_res.final_equity != expected_final:
        raise SimulationError("ledger accounting invariant failed in E2E backtest")

    perf_rep = run_snapshot_report(
        catalog,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    direct_rep = build_performance_report(bt_res)
    if perf_rep.returns.cumulative_return != direct_rep.returns.cumulative_return:
        raise SimulationError("report parity mismatch")

    exp_strategy = default_strategy_registry().build(
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    rec1 = run_reproducible_experiment(
        candles,
        exp_strategy,
        market,
        timeframe,
        experiment_name="p9a-e2e-baseline",
        initial_cash=Decimal("10000"),
        execution_rule=rule,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        snapshot_id=snap_id,
        snapshot_sha256=str(snap["parquet_sha256"]),
        seed=42,
    )
    rec2 = run_reproducible_experiment(
        candles,
        exp_strategy,
        market,
        timeframe,
        experiment_name="p9a-e2e-baseline",
        initial_cash=Decimal("10000"),
        execution_rule=rule,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        snapshot_id=snap_id,
        snapshot_sha256=str(snap["parquet_sha256"]),
        seed=42,
    )
    if rec1.result_digest != rec2.result_digest or rec1.spec.spec_hash != rec2.spec.spec_hash:
        raise SimulationError("non-deterministic experiment digest")
    rstore = ResearchStore(root)
    rstore.save_experiment(rec1)
    if rstore.save_experiment(rec2) is not False:
        raise SimulationError("expected idempotent ResearchStore insert")

    # Blind replay anti-leak check (pre-lock reveal must be blocked!)
    br_vm = BlindReplayViewModel(root)
    br_state = br_vm.start_session(snapshot_id=snap_id, initial_revealed_bars=4)
    reveal_blocked_before_lock = False
    try:
        br_vm.reveal_next_bar()
    except SimulationError:
        reveal_blocked_before_lock = True
    if not reveal_blocked_before_lock:
        raise SimulationError("blind replay failed to block reveal prior to prediction lock")
    locked_state = br_vm.lock_prediction(
        forecast_id="p9a-fc-1",
        up_prob_text="0.5",
        down_prob_text="0.2",
        flat_prob_text="0.3",
        decision_kind_text="WAIT",
        rationale="P9-A causal check",
    )
    revealed_state = br_vm.reveal_next_bar()
    blind_ok = (
        br_state.chart_frame.total_bars_available == 4
        and locked_state.phase == "locked_ready_to_reveal"
        and revealed_state.chart_frame.total_bars_available == 5
        and revealed_state.scorecard["evaluated_count"] == 1
    )

    # Forward paper + checkpoint restart + duplicate bar deduplication + 3-Arm benchmark
    paper_dir = root / "_paper_e2e"
    pstore = PaperStore(paper_dir)
    pconf = PaperAccountConfig(
        account_id="p9a-paper",
        market=market,
        timeframe=timeframe,
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    engine = ForwardPaperEngine(pconf, opened_at=t0)
    obs_map = {bar.open_time: bar.close_time for bar in candles}
    paper_strat = default_strategy_registry().build(
        "sma_cross",
        parameters={"fast_period": 3, "slow_period": 6},
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
    )
    for bar in candles[:10]:
        engine.poll_and_step(
            [bar],
            strategy=paper_strat,
            observed_at_by_open_time=obs_map,
            polled_at=bar.close_time,
        )
    pstore.save_checkpoint(engine.checkpoint())
    pstore.save_audits("p9a-paper", engine.paper_session.audits)

    restored = ForwardPaperEngine.restore(pstore.load_checkpoint("p9a-paper"))
    # Re-feeding bar 9 must be ignored (deduplicated)
    res_dup = restored.poll_and_step(
        [candles[9]],
        strategy=paper_strat,
        observed_at_by_open_time=obs_map,
        polled_at=candles[9].close_time,
    )
    if (
        res_dup.processed_count != 0
        or res_dup.duplicate_skipped_count != 1
        or restored.state_digest() != engine.state_digest()
    ):
        raise SimulationError("paper restart duplicate-bar deduplication failed")
    res_next = restored.poll_and_step(
        [candles[10]],
        strategy=paper_strat,
        observed_at_by_open_time=obs_map,
        polled_at=candles[10].close_time,
    )
    if res_next.processed_count != 1:
        raise SimulationError("paper restart continuation failed")

    strat_cat = ApprovedStrategyCatalog.from_registered_ids(
        ("sma_cross", "buy_and_hold"),
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    bench = run_controlled_replay_comparison(
        candles,
        market=market,
        timeframe=timeframe,
        catalog=strat_cat,
        rule_strategy_id="sma_cross",
        analyst=RuleBasedContextAnalyst(),
        ai_mode=CoordinatorMode.HYBRID,
        evidence_ledger=EvidenceLedger(
            (
                EvidenceRecord(
                    evidence_id="p9a-ev",
                    category=LedgerClaimCategory.VERIFIED_FACT,
                    summary="P9-A baseline market snapshot",
                    source_name="snapshot",
                    snapshot_id=snap_id,
                    published_at=t0,
                    observed_at=t0,
                ),
            )
        ),
        initial_cash=Decimal("10000"),
        execution_rule=rule,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    if not bench.shared_conditions_verified or len(bench.arms) != 3:
        raise SimulationError("controlled 3-arm benchmark invariant failed")

    ui_ok = True
    if include_ui_vms:
        cat_vm = DataCatalogViewModel(root)
        if not any(r["snapshot_id"] == snap_id for r in cat_vm.list_snapshots()):
            raise SimulationError("CatalogViewModel snapshot parity failed")
        bt_vm = BacktestViewModel(root)
        bt_out = bt_vm.run_backtest(
            BacktestRunConfig.from_strings(
                snapshot_id=snap_id,
                strategy_id="sma_cross",
                parameters_text="fast_period=3, slow_period=6",
                initial_cash="10000",
                fee_bps="10",
                slippage_bps="5",
            )
        )
        if bt_out.backtest.final_equity != bt_res.final_equity:
            raise SimulationError("BacktestViewModel parity mismatch vs CLI/data.backtest")
        frame = frame_from_backtest_output(bt_out, max_bars=120)
        if frame.latest_equity_text != str(bt_res.final_equity):
            raise SimulationError("ChartFrame equity parity mismatch")
        br_vm = BlindReplayViewModel(root)
        br_state = br_vm.start_session(snapshot_id=snap_id, initial_revealed_bars=4)
        if br_state.chart_frame.total_bars_available != 4:
            raise SimulationError("BlindReplayViewModel anti-leak window mismatch")
        pr_vm = PaperRiskViewModel(paper_dir, account_id="p9a-paper")
        if pr_vm.wallet_snapshot()["live_trading_enabled"] is not False:
            raise SimulationError("PaperRiskViewModel live_trading_enabled violation")

    return EndToEndAuditResult(
        snapshot_id=snap_id,
        tampered_future_snapshot_id=tampered_id,
        bar_count=count,
        backtest_final_equity=str(bt_res.final_equity),
        report_cumulative_return=str(perf_rep.returns.cumulative_return),
        experiment_digest=rec1.result_digest,
        lookahead_past_signals_identical=lookahead_ok,
        strict_vs_theoretical_checked=strict_checked,
        blind_replay_lock_verified=blind_ok,
        paper_restart_dedup_verified=True,
        ui_vm_parity_verified=ui_ok,
        live_trading_enabled=False,
    )
