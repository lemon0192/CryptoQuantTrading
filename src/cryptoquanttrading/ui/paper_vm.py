"""Paper wallet, AIStrategyCoordinator, RiskGate & outage health monitor view-model (P8-G)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.core.backtest import ExecutionRule, LiveMarketClock
from cryptoquanttrading.core.paper import (
    AIStrategyCoordinator,
    ApprovedStrategyCatalog,
    CoordinatorMode,
    FailureAuditRecord,
    FailureCategory,
    ForwardPaperEngine,
    ForwardStalenessPolicy,
    ObservationGate,
    PaperAccountConfig,
    PortfolioRiskState,
    RiskGate,
    RiskPolicyConfig,
    evaluate_resilient_paper_cycle,
)
from cryptoquanttrading.core.research import AIContextAnalyst, EvidenceLedger
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.paper_store import PaperStore
from cryptoquanttrading.storage.snapshots import load_snapshot_candles

_DEFAULT_PAPER_MARKET = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")


class PaperRiskViewModel:
    """View-model wiring ForwardPaperEngine, PaperStore, AIStrategyCoordinator, and RiskGate."""

    def __init__(
        self,
        data_dir: Path,
        *,
        account_id: str = "paper-main",
        market: Market = _DEFAULT_PAPER_MARKET,
        timeframe: Timeframe = Timeframe.HOUR_1,
        initial_cash: Decimal = Decimal("10000"),
        policy: RiskPolicyConfig | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._store = PaperStore(self._data_dir)
        self._account_id = account_id.strip() or "paper-main"
        self._config = PaperAccountConfig(
            account_id=self._account_id,
            market=market,
            timeframe=timeframe,
            initial_cash=initial_cash,
            execution_rule=ExecutionRule(),
            availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
            live_trading_enabled=False,
            exchange_api_key_configured=False,
            live_order_endpoint=None,
        )
        self._risk_gate = RiskGate(policy)
        self._mode = CoordinatorMode.HYBRID
        self._restored_from_checkpoint = self._store.has_checkpoint(self._account_id)
        existing_audits = self._store.list_audits(self._account_id)
        if self._restored_from_checkpoint:
            cp = self._store.load_checkpoint(self._account_id)
            self._engine = ForwardPaperEngine.restore(
                cp,
                staleness_policy=ForwardStalenessPolicy(),
                market_clock=LiveMarketClock(),
                risk_gate=self._risk_gate,
            )
            self._peak_equity = max(
                initial_cash,
                self._engine.peak_equity,
                *(
                    Decimal(str(a["equity_point"]["equity"]))
                    for a in existing_audits
                    if isinstance(a.get("equity_point"), dict)
                ),
            )
        else:
            self._engine = ForwardPaperEngine(
                self._config,
                opened_at=datetime(2025, 1, 1, tzinfo=UTC),
                staleness_policy=ForwardStalenessPolicy(),
                market_clock=LiveMarketClock(),
                risk_gate=self._risk_gate,
            )
            self._peak_equity = initial_cash

        self._last_mark_price: Decimal | None = None
        if self._engine.paper_session.audits:
            self._last_mark_price = self._engine.paper_session.audits[-1].bar.close

        self._decision_history: list[dict[str, object]] = [
            {
                "cycle_id": f"restored-{a.get('step_index')}",
                "as_of": str(a.get("as_of", "")),
                "mode": self._mode.value,
                "decision_kind": "SELECT_STRATEGY" if Decimal(str(a.get("requested_weight", "0"))) > Decimal("0") else "WAIT",
                "strategy_id": str(a.get("requested_strategy_id", "paper_wait")),
                "approved_weight": str(a.get("requested_weight", "0")),
                "risk_status": "restored",
                "failure_category": FailureCategory.NONE.value,
                "reason": str(a.get("reason", "")),
            }
            for a in existing_audits
        ]
        self._audit_records: list[dict[str, object]] = []
        self._exchange_feed_status = "OK"
        self._ai_status = "OK"
        self._last_staleness_seconds = 0
        self._cycle_seq = len(self._decision_history)

    @property
    def engine(self) -> ForwardPaperEngine:
        return self._engine

    @property
    def risk_gate(self) -> RiskGate:
        return self._risk_gate

    @property
    def coordinator_mode(self) -> CoordinatorMode:
        return self._mode

    @property
    def restored_from_checkpoint(self) -> bool:
        return self._restored_from_checkpoint

    def wallet_snapshot(self) -> dict[str, object]:
        ps = self._engine.paper_session
        mark = self._last_mark_price if self._last_mark_price is not None else Decimal("0")
        eq = ps.current_equity(mark) if mark > Decimal("0") else ps.cash
        return {
            "account_id": self._account_id,
            "symbol": self._config.market.symbol,
            "timeframe": self._config.timeframe.value,
            "cash": str(ps.cash),
            "position_qty": str(ps.position.quantity),
            "equity": str(eq),
            "cumulative_fees": str(ps.cumulative_fees),
            "history_count": ps.history_count,
            "state_digest": self._engine.state_digest()[:16],
            "restored_from_checkpoint": self._restored_from_checkpoint,
            "live_trading_enabled": self._config.live_trading_enabled,
            "simulation_only": True,
        }

    def health_snapshot(self) -> dict[str, object]:
        return {
            "exchange_feed_status": self._exchange_feed_status,
            "ai_coordinator_status": self._ai_status,
            "staleness_seconds": self._last_staleness_seconds,
            "emergency_stop_active": self._risk_gate.is_emergency_stop_active,
            "coordinator_mode": self._mode.value,
            "policy_version": self._risk_gate.policy.policy_version,
            "live_trading_enabled": False,
        }

    def decision_history(self) -> list[dict[str, object]]:
        return list(self._decision_history)

    def risk_audit_rows(self) -> list[dict[str, object]]:
        return list(self._audit_records)

    def set_coordinator_mode(self, mode_text: str) -> CoordinatorMode:
        """Switch CoordinatorMode cleanly while preserving all prior decision & audit logs."""
        try:
            mode = CoordinatorMode(mode_text.strip().lower())
        except ValueError as exc:
            raise ValidationError(
                f"unsupported coordinator mode '{mode_text}' (expected rule_only, hybrid, ai_advisory)"
            ) from exc
        self._mode = mode
        return self._mode

    def trigger_emergency_stop(self, reason: str) -> None:
        self._risk_gate.trigger_emergency_stop(reason=reason.strip() or "Operator emergency stop")

    def clear_emergency_stop(self, operator_id: str = "human_risk_owner") -> None:
        self._risk_gate.clear_emergency_stop(operator_id=operator_id, is_human=True)

    def step_snapshot_cycles(
        self,
        *,
        snapshot_id: str,
        max_steps: int = 1,
        analyst: AIContextAnalyst | None = None,
        evidence_ledger: EvidenceLedger | None = None,
        simulated_data_lag_seconds: int = 0,
        requested_policy_override: object | None = None,
    ) -> list[dict[str, object]]:
        """Advance paper engine step-by-step on unseen closed snapshot bars through RiskGate."""
        if max_steps < 1:
            raise ValidationError("max_steps must be >= 1")
        if simulated_data_lag_seconds < 0:
            raise ValidationError("simulated_data_lag_seconds cannot be negative")

        catalog = SQLiteCatalog(self._data_dir)
        record, candles, observed_by_open = load_snapshot_candles(catalog, snapshot_id.strip())
        market = Market(
            Exchange(str(record["exchange"])),
            MarketKind(str(record["kind"])),
            str(record["symbol"]),
        )
        timeframe = Timeframe(str(record["timeframe"]))
        if market != self._config.market or timeframe != self._config.timeframe:
            raise ValidationError("snapshot market/timeframe mismatches paper account configuration")

        gate = ObservationGate(
            candles,
            market=market,
            timeframe=timeframe,
            evidence_ledger=evidence_ledger,
            availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
            observed_at_by_open_time=observed_by_open,
            snapshot_id=str(record["id"]),
        )
        strat_catalog = ApprovedStrategyCatalog.from_registered_ids(
            ("sma_cross", "buy_and_hold"),
            availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        )
        coordinator = AIStrategyCoordinator(
            strat_catalog,
            analyst=analyst,
            mode=self._mode,
            default_rule_strategy_id="sma_cross",
            policy_version=self._risk_gate.policy.policy_version,
        )

        new_rows: list[dict[str, object]] = []
        processed = 0
        last_open = self._engine.last_processed_open_time

        while gate.has_next and processed < max_steps:
            view = gate.advance_next()
            bar = view.latest_bar
            if bar is None or not view.current_bar_observed:
                continue
            if last_open is not None and bar.open_time <= last_open:
                continue

            self._cycle_seq += 1
            cycle_id = f"cycle-{self._cycle_seq:04d}"
            eval_as_of = view.as_of + timedelta(seconds=simulated_data_lag_seconds)
            self._last_staleness_seconds = max(0, int((eval_as_of - bar.close_time).total_seconds()))

            ps = self._engine.paper_session
            eq = ps.current_equity(bar.close)
            self._peak_equity = max(self._peak_equity, eq)
            daily_start = self._engine.daily_start_equity_for(eval_as_of, current_equity=eq)
            cur_weight = (
                (ps.position.quantity * bar.close) / eq if eq > Decimal("0") else Decimal("0")
            )
            state = PortfolioRiskState(
                as_of=eval_as_of,
                equity=eq,
                peak_equity=self._peak_equity,
                daily_start_equity=daily_start,
                cash=ps.cash,
                current_position_weight=cur_weight,
                latest_data_at=bar.close_time,
            )
            outcome = evaluate_resilient_paper_cycle(
                view,
                coordinator,
                self._risk_gate,
                state,
                cycle_id=cycle_id,
                requested_policy_override=requested_policy_override,
            )

            audit_dict = outcome.audit.as_dict()
            risk_status = audit_dict.get("risk_verdict_status") or "n/a"
            fail_cat = outcome.audit.failure_category
            if fail_cat in {
                FailureCategory.AI_TIMEOUT,
                FailureCategory.ADAPTER_ERROR,
                FailureCategory.MALFORMED_JSON_SCHEMA,
                FailureCategory.PROMPT_INJECTION,
            }:
                self._ai_status = f"DEGRADED ({fail_cat.value})"
            else:
                self._ai_status = "OK"

            if risk_status == "rejected_stale_data":
                self._exchange_feed_status = "STALE"
            else:
                self._exchange_feed_status = "OK"

            target_w = outcome.approved_weight
            strat_id = outcome.approved_strategy_id or "paper_wait"
            reason = outcome.audit.refusal_reason

            # ForwardPaperEngine freshness checks against polled_at; pass bar.close_time unless stale test
            res = self._engine.poll_and_step(
                [bar],
                decision_fn=lambda _h, _b, _t, w=target_w, s=strat_id, r=reason: (w, s, r),
                polled_at=view.as_of,
                approved_risk_decision=outcome.risk_decision,
            )
            self._store.save_audits(self._account_id, res.audits)
            self._store.save_checkpoint(res.checkpoint, saved_at=view.as_of)
            last_open = self._engine.last_processed_open_time
            self._last_mark_price = bar.close
            processed += 1

            row = {
                "cycle_id": cycle_id,
                "as_of": eval_as_of.isoformat(),
                "mode": self._mode.value,
                "decision_kind": outcome.decision_kind.value,
                "strategy_id": outcome.approved_strategy_id or "WAIT",
                "approved_weight": str(outcome.approved_weight),
                "risk_status": str(risk_status),
                "failure_category": fail_cat.value,
                "reason": outcome.audit.refusal_reason,
                "fallback_wait": outcome.fallback_wait_applied,
            }
            self._decision_history.append(row)
            self._audit_records.append(audit_dict)
            new_rows.append(row)

        if processed == 0:
            raise SimulationError("no unseen closed candles left in snapshot to advance")
        return new_rows

    def record_outage_event(self, *, source_name: str, reason: str) -> dict[str, object]:
        """Log read-only feed/adapter outage with zero orders & safe WAIT indicator."""
        now = datetime.now(UTC)
        self._cycle_seq += 1
        cycle_id = f"outage-{self._cycle_seq:04d}"
        self._exchange_feed_status = "OFFLINE"
        audit = FailureAuditRecord(
            cycle_id=cycle_id,
            as_of=now,
            failure_category=FailureCategory.ADAPTER_ERROR,
            fallback_executed=True,
            refusal_reason=f"{source_name}: {reason}",
        )
        d = audit.as_dict()
        self._audit_records.append(d)
        self._decision_history.append(
            {
                "cycle_id": cycle_id,
                "as_of": now.isoformat(),
                "mode": self._mode.value,
                "decision_kind": "WAIT",
                "strategy_id": "WAIT",
                "approved_weight": "0",
                "risk_status": "outage_wait_fallback",
                "failure_category": FailureCategory.ADAPTER_ERROR.value,
                "reason": audit.refusal_reason,
                "fallback_wait": True,
            }
        )
        return d
