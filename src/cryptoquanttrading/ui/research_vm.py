"""Research experiment provenance, evidence ledger, scenarios, and export view-model (P8-E)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from cryptoquanttrading.core.forecasts import DecisionKind, Scenario
from cryptoquanttrading.core.research import (
    AIContextAnalyst,
    AnalysisRequest,
    AnalystOutcome,
    EvidenceLedger,
    EvidenceRecord,
    ExperimentRecord,
    ExperimentSpec,
    ForecastRevisionLog,
    LedgerClaimCategory,
    RevisionEntry,
    RuleBasedContextAnalyst,
    ScenarioPlanner,
    ScenarioTriad,
    compute_candles_digest,
    compute_result_digest,
    evaluate_context_safely,
)
from cryptoquanttrading.data.analytics import export_report_files
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.storage.research_store import ResearchStore
from cryptoquanttrading.ui.backtest_vm import BacktestRunOutput
from cryptoquanttrading.ui.catalog_vm import parse_utc_timestamp
from cryptoquanttrading.ui.workers import CancellationToken

ProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True, slots=True)
class AnalysisRunResult:
    """Structured result emitted after running thesis synthesis and locking initial forecast."""

    outcome: AnalystOutcome
    admissible_rows: tuple[dict[str, object], ...]
    excluded_rows: tuple[dict[str, object], ...]
    scenario_rows: tuple[dict[str, object], ...]
    revision_rows: tuple[dict[str, object], ...]


def _parse_market_symbol(symbol_text: str) -> Market:
    sym = symbol_text.strip().upper()
    if not sym:
        raise ValidationError("symbol cannot be empty")
    return Market(exchange=Exchange.BYBIT, kind=MarketKind.SPOT, symbol=sym)


def _format_evidence_rows(
    ledger: EvidenceLedger,
    as_of: datetime,
    *,
    mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
) -> tuple[tuple[dict[str, object], ...], tuple[dict[str, object], ...]]:
    admissible_rows: list[dict[str, object]] = []
    excluded_rows: list[dict[str, object]] = []
    admissible_ids = {rec.evidence_id for rec in ledger.admissible_for(as_of, mode=mode)}
    excluded_by_id = {ex.record.evidence_id: ex.reason for ex in ledger.excluded_for(as_of, mode=mode)}

    for rec in ledger.records:
        base = rec.as_dict()
        is_adm = rec.evidence_id in admissible_ids
        row: dict[str, object] = {
            **base,
            "admissible": is_adm,
            "status_badge": "ADMISSIBLE" if is_adm else "EXCLUDED",
            "exclusion_reason": "" if is_adm else excluded_by_id.get(rec.evidence_id, "blocked"),
        }
        if is_adm:
            admissible_rows.append(row)
        else:
            excluded_rows.append(row)
    return tuple(admissible_rows), tuple(excluded_rows)


def _format_scenario_rows(triad_or_scenarios: tuple[Scenario, ...]) -> tuple[dict[str, object], ...]:
    return tuple(sc.as_dict() for sc in triad_or_scenarios)


def _format_revision_rows(chain: tuple[RevisionEntry, ...]) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for entry in chain:
        d = dict(entry.as_dict())
        d["digest_short"] = entry.content_digest[:12]
        d["previous_digest_short"] = entry.previous_digest[:12] if entry.previous_digest else "-"
        rows.append(d)
    return tuple(rows)


class ResearchViewModel:
    """View-model wiring ResearchStore, EvidenceLedger, ScenarioPlanner, and report export."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._store = ResearchStore(self._data_dir)
        self._ledger = EvidenceLedger()
        self._revision_log = ForecastRevisionLog()
        self._latest_forecasts: dict[str, object] = {}

    @property
    def store(self) -> ResearchStore:
        return self._store

    @property
    def evidence_ledger(self) -> EvidenceLedger:
        return self._ledger

    @property
    def revision_log(self) -> ForecastRevisionLog:
        return self._revision_log

    def list_experiments(self, *, limit: int = 50) -> list[dict[str, object]]:
        rows = self._store.list_experiments(limit=limit)
        for row in rows:
            spec_short = str(row["spec_hash"])[:10]
            res_short = str(row["result_digest"])[:10]
            row["summary_line"] = (
                f"{row['experiment_id']} · {row['strategy_id']} · "
                f"spec:{spec_short} · res:{res_short}"
            )
        return rows

    def get_experiment_detail(self, experiment_id: str) -> dict[str, object]:
        return self._store.get_experiment(experiment_id)

    def record_backtest_experiment(
        self,
        output: BacktestRunOutput,
        *,
        experiment_name: str,
        model_version: str | None = None,
        prompt_version: str | None = None,
        notes: str = "",
        tags: tuple[str, ...] = ("ui", "research"),
        token: CancellationToken | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> dict[str, object]:
        """Convert BacktestRunOutput into reproducible ExperimentRecord and persist idempotently."""
        if token is not None:
            token.raise_if_cancelled()
        if progress_cb is not None:
            progress_cb(1, 3, f"Hashing deterministic experiment {experiment_name}...")

        bt = output.backtest
        spec = ExperimentSpec(
            experiment_name=experiment_name.strip(),
            market=bt.market,
            timeframe=bt.timeframe,
            data_digest=compute_candles_digest(output.candles),
            strategy_id=bt.strategy_id,
            strategy_version=bt.strategy_version,
            strategy_config_hash=bt.config_hash,
            parameters=bt.parameters,
            initial_cash=bt.initial_cash,
            execution_rule=bt.execution_rule,
            availability_mode=bt.availability_mode,
            snapshot_id=bt.snapshot_id or output.snapshot_id,
            snapshot_sha256=bt.snapshot_sha256,
            model_version=model_version.strip() if model_version and model_version.strip() else None,
            prompt_version=prompt_version.strip() if prompt_version and prompt_version.strip() else None,
            seed=0,
        )
        record = ExperimentRecord(
            spec=spec,
            report=output.report,
            result_digest=compute_result_digest(output.report, bt),
            recorded_at=datetime.now(UTC),
            tags=tags,
            notes=notes,
        )
        if token is not None:
            token.raise_if_cancelled()
        if progress_cb is not None:
            progress_cb(2, 3, f"Saving {record.experiment_id} to research ledger...")
        self._store.save_experiment(record, include_series=True)
        if progress_cb is not None:
            progress_cb(3, 3, f"Saved {record.experiment_id}")
        return self._store.get_experiment(record.experiment_id)

    def add_evidence_record(
        self,
        *,
        evidence_id: str,
        category: LedgerClaimCategory,
        source_name: str,
        summary: str,
        source_url: str | None = None,
        snapshot_id: str | None = None,
        published_at: datetime | None = None,
        observed_at: datetime | None = None,
        quantitative_data: dict[str, object] | None = None,
    ) -> EvidenceRecord:
        rec = EvidenceRecord(
            evidence_id=evidence_id.strip(),
            category=category,
            source_name=source_name.strip(),
            summary=summary.strip(),
            source_url=source_url.strip() if source_url and source_url.strip() else None,
            snapshot_id=snapshot_id.strip() if snapshot_id and snapshot_id.strip() else None,
            published_at=published_at,
            observed_at=observed_at,
            quantitative_data=MappingProxyType(quantitative_data or {}),
        )
        self._ledger.append(rec)
        return rec

    def inspect_evidence(
        self,
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> tuple[tuple[dict[str, object], ...], tuple[dict[str, object], ...]]:
        return _format_evidence_rows(self._ledger, as_of, mode=mode)

    def run_thesis_analysis(
        self,
        *,
        forecast_id: str,
        as_of_text: str,
        symbol: str = "BTCUSDT",
        trend_direction: str = "bullish",
        analyst: AIContextAnalyst | None = None,
        horizon_hours: int = 24,
        token: CancellationToken | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> AnalysisRunResult:
        """Filter evidence at `as_of`, evaluate analyst thesis safely, and lock revision 1."""
        if token is not None:
            token.raise_if_cancelled()
        as_of = parse_utc_timestamp(as_of_text) if as_of_text.strip() else datetime(2026, 1, 5, tzinfo=UTC)
        market = _parse_market_symbol(symbol)
        trend_clean = trend_direction.strip().lower() or "neutral"
        if trend_clean not in {"bullish", "bearish", "neutral", "sideways"}:
            raise ValidationError("trend_direction must be bullish, bearish, neutral, or sideways")

        request = AnalysisRequest(
            forecast_id=forecast_id.strip(),
            as_of=as_of,
            market=market,
            timeframe=Timeframe.HOUR_1,
            horizon=timedelta(hours=horizon_hours),
            thresholds={"up": Decimal("0.02"), "down": Decimal("-0.02")},
            quantitative_snapshot={
                "trend_direction": trend_clean,
                "allow_risk_on": trend_clean != "bearish",
                "drawdown_halted": False,
                "recommended_strategy_id": "sma_cross",
                "target_weight": Decimal("0.40") if trend_clean == "bullish" else Decimal("0.20"),
            },
            evidence_ledger=self._ledger,
            allowed_strategy_ids=None,
        )
        if progress_cb is not None:
            progress_cb(1, 2, f"Evaluating filtered context for {forecast_id}...")

        active_analyst = analyst if analyst is not None else RuleBasedContextAnalyst()
        outcome = evaluate_context_safely(request, active_analyst)
        if token is not None:
            token.raise_if_cancelled()

        # Append initial lock idempotently if revision 1 hasn't been recorded yet
        existing = self._latest_forecasts.get(outcome.forecast.forecast_id)
        if existing is None:
            self._revision_log.lock_initial(outcome.forecast, locked_at=as_of)
            self._latest_forecasts[outcome.forecast.forecast_id] = outcome.forecast

        adm_rows, exc_rows = _format_evidence_rows(self._ledger, as_of)
        sc_rows = _format_scenario_rows(outcome.forecast.scenarios)
        rev_rows = _format_revision_rows(self._revision_log.revisions(outcome.forecast.forecast_id))

        if progress_cb is not None:
            progress_cb(2, 2, f"Forecast {forecast_id} evaluated ({outcome.status.value})")
        return AnalysisRunResult(
            outcome=outcome,
            admissible_rows=adm_rows,
            excluded_rows=exc_rows,
            scenario_rows=sc_rows,
            revision_rows=rev_rows,
        )

    def append_forecast_revision(
        self,
        *,
        forecast_id: str,
        reason: str,
        revised_at_text: str,
        decision_kind_text: str = "WAIT",
        selected_strategy_id: str = "",
        target_weight_text: str = "0",
        triad: ScenarioTriad | None = None,
    ) -> tuple[dict[str, object], ...]:
        """Append immutable next revision without altering earlier locked entries."""
        prev = self._latest_forecasts.get(forecast_id.strip())
        if prev is None:
            raise ValidationError(f"no locked forecast found for '{forecast_id}'; run analysis first")
        revised_at = parse_utc_timestamp(revised_at_text)
        decision_kind = DecisionKind(decision_kind_text.strip().upper())
        weight = Decimal(target_weight_text.strip() or "0")
        strat = selected_strategy_id.strip() or None
        from cryptoquanttrading.core.forecasts import Forecast

        assert isinstance(prev, Forecast)
        revised = ScenarioPlanner.create_revision(
            prev,
            revised_at=revised_at,
            reason=reason.strip(),
            decision_kind=decision_kind,
            selected_strategy_id=strat,
            target_weight=weight,
            triad=triad,
            revision_log=self._revision_log,
        )
        self._latest_forecasts[forecast_id.strip()] = revised
        return _format_revision_rows(self._revision_log.revisions(forecast_id.strip()))

    def export_output_reports(
        self,
        output: BacktestRunOutput,
        output_dir: Path,
        *,
        prefix: str = "report",
        token: CancellationToken | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> dict[str, str]:
        """Export JSON and CSV performance reports using worker-safe cooperative checks."""
        if token is not None:
            token.raise_if_cancelled()
        clean_prefix = prefix.strip()
        if not clean_prefix:
            raise ValidationError("export prefix cannot be empty")
        if progress_cb is not None:
            progress_cb(1, 2, f"Exporting JSON/CSV reports to {output_dir}...")
        written = export_report_files(output.report, Path(output_dir), prefix=clean_prefix)
        if progress_cb is not None:
            progress_cb(2, 2, f"Exported {len(written)} report files")
        return {k: str(v) for k, v in written.items()}
