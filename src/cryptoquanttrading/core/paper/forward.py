"""Pure forward paper trading state machine with deduplication, staleness & restart recovery (P7-D)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from cryptoquanttrading.core.backtest import (
    ExecutionRule,
    LiveMarketClock,
    MarketClock,
)
from cryptoquanttrading.core.forecasts import (
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.core.paper.coordinator import CoordinatorMode, DecisionProposal
from cryptoquanttrading.core.paper.risk_gate import PortfolioRiskState, RiskDecision, RiskGate
from cryptoquanttrading.core.paper.wallet_runner import (
    PaperAccountConfig,
    PaperExecutionSession,
    PaperStepAudit,
)
from cryptoquanttrading.core.research.analyst import AnalystOutcomeStatus
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.core.strategies import Observation, PureStrategy
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
    _utc_aware,
    effective_available_at,
)
from cryptoquanttrading.errors import SimulationError, StorageError, ValidationError

_ZERO = Decimal("0")

ForwardDecisionFn = Callable[
    [tuple[Candle, ...], Candle, datetime],
    tuple[Decimal, str, str],
]


def _parse_dt(raw: object, name: str) -> datetime:
    if not isinstance(raw, str):
        raise StorageError(f"invalid serialized timestamp for {name}")
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    _utc_aware(dt, name)
    return dt


def _candle_to_dict(c: Candle) -> dict[str, object]:
    return {
        "exchange": c.market.exchange.value,
        "kind": c.market.kind.value,
        "symbol": c.market.symbol,
        "timeframe": c.timeframe.value,
        "open_time": c.open_time.isoformat(),
        "open": str(c.open),
        "high": str(c.high),
        "low": str(c.low),
        "close": str(c.close),
        "volume": str(c.volume),
        "available_at": c.available_at.isoformat() if c.available_at else None,
    }


def _candle_from_dict(raw: Mapping[str, object]) -> Candle:
    avail_raw = raw.get("available_at")
    return Candle(
        market=Market(
            Exchange(str(raw["exchange"])),
            MarketKind(str(raw["kind"])),
            str(raw["symbol"]),
        ),
        timeframe=Timeframe(str(raw["timeframe"])),
        open_time=_parse_dt(raw["open_time"], "open_time"),
        open=Decimal(str(raw["open"])),
        high=Decimal(str(raw["high"])),
        low=Decimal(str(raw["low"])),
        close=Decimal(str(raw["close"])),
        volume=Decimal(str(raw["volume"])),
        available_at=_parse_dt(avail_raw, "available_at") if avail_raw else None,
    )


@dataclass(frozen=True, slots=True)
class ForwardStalenessPolicy:
    """Data freshness and duplicate bar guards for live-polled paper trading."""

    max_bar_age: timedelta | None = None
    duplicate_policy: Literal["ignore", "reject"] = "ignore"

    def __post_init__(self) -> None:
        if self.max_bar_age is not None and (
            not isinstance(self.max_bar_age, timedelta) or self.max_bar_age <= timedelta(0)
        ):
            raise ValidationError("max_bar_age must be a positive timedelta")
        if self.duplicate_policy not in {"ignore", "reject"}:
            raise ValidationError("duplicate_policy must be 'ignore' or 'reject'")

    def resolve_max_age(self, timeframe: Timeframe) -> timedelta:
        return self.max_bar_age if self.max_bar_age is not None else timeframe.duration * 2

    def as_dict(self) -> dict[str, object]:
        return {
            "max_bar_age_seconds": (
                int(self.max_bar_age.total_seconds())
                if self.max_bar_age is not None
                else None
            ),
            "duplicate_policy": self.duplicate_policy,
        }


@dataclass(frozen=True, slots=True)
class ForwardDecisionRecord:
    """Immutable bar-level decision trace enabling deterministic zero-drift recovery."""

    bar: Candle
    target_weight: Decimal
    strategy_id: str
    reason: str
    observed_at: datetime | None = None
    decision_at: datetime | None = None
    risk_managed: bool = True
    risk_status: str = "approved"

    def as_dict(self) -> dict[str, object]:
        return {
            "bar": _candle_to_dict(self.bar),
            "target_weight": str(self.target_weight),
            "strategy_id": self.strategy_id,
            "reason": self.reason,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "decision_at": self.decision_at.isoformat() if self.decision_at else None,
            "risk_managed": self.risk_managed,
            "risk_status": self.risk_status,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ForwardDecisionRecord:
        bar_map = raw.get("bar")
        if not isinstance(bar_map, Mapping):
            raise StorageError("invalid serialized ForwardDecisionRecord.bar")
        obs_raw = raw.get("observed_at")
        dec_raw = raw.get("decision_at")
        return cls(
            bar=_candle_from_dict(bar_map),
            target_weight=Decimal(str(raw["target_weight"])),
            strategy_id=str(raw["strategy_id"]),
            reason=str(raw["reason"]),
            observed_at=_parse_dt(obs_raw, "observed_at") if obs_raw else None,
            decision_at=_parse_dt(dec_raw, "decision_at") if dec_raw else None,
            risk_managed=bool(raw.get("risk_managed", True)),
            risk_status=str(raw.get("risk_status", "approved")),
        )


@dataclass(frozen=True, slots=True)
class ForwardPaperCheckpoint:
    """Serializable restart checkpoint pairing event history with wallet integrity digest."""

    account_config: PaperAccountConfig
    opened_at: datetime
    last_processed_open_time: datetime | None
    last_poll_at: datetime | None
    history: tuple[ForwardDecisionRecord, ...]
    state_digest: str
    daily_start_date: str | None = None
    daily_start_equity: Decimal | None = None
    peak_equity: Decimal | None = None

    def as_dict(self) -> dict[str, object]:
        cfg = self.account_config
        return {
            "account_config": {
                "account_id": cfg.account_id,
                "exchange": cfg.market.exchange.value,
                "kind": cfg.market.kind.value,
                "symbol": cfg.market.symbol,
                "timeframe": cfg.timeframe.value,
                "initial_cash": str(cfg.initial_cash),
                "execution_rule": cfg.execution_rule.as_dict(),
                "availability_mode": cfg.availability_mode.value,
                "snapshot_id": cfg.snapshot_id,
                "snapshot_sha256": cfg.snapshot_sha256,
            },
            "opened_at": self.opened_at.isoformat(),
            "last_processed_open_time": (
                self.last_processed_open_time.isoformat()
                if self.last_processed_open_time is not None
                else None
            ),
            "last_poll_at": self.last_poll_at.isoformat() if self.last_poll_at else None,
            "history": [rec.as_dict() for rec in self.history],
            "state_digest": self.state_digest,
            "daily_start_date": self.daily_start_date,
            "daily_start_equity": (
                str(self.daily_start_equity) if self.daily_start_equity is not None else None
            ),
            "peak_equity": str(self.peak_equity) if self.peak_equity is not None else None,
            "simulation_only": True,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> ForwardPaperCheckpoint:
        cfg_map = raw.get("account_config")
        if not isinstance(cfg_map, Mapping):
            raise StorageError("invalid checkpoint account_config")
        rule_map = cfg_map.get("execution_rule")
        if not isinstance(rule_map, Mapping):
            raise StorageError("invalid checkpoint execution_rule")

        cfg = PaperAccountConfig(
            account_id=str(cfg_map["account_id"]),
            market=Market(
                Exchange(str(cfg_map["exchange"])),
                MarketKind(str(cfg_map["kind"])),
                str(cfg_map["symbol"]),
            ),
            timeframe=Timeframe(str(cfg_map["timeframe"])),
            initial_cash=Decimal(str(cfg_map["initial_cash"])),
            execution_rule=ExecutionRule(
                fee_bps=Decimal(str(rule_map["fee_bps"])),
                slippage_bps=Decimal(str(rule_map["slippage_bps"])),
                qty_step=Decimal(str(rule_map["qty_step"])),
                min_order_notional=Decimal(str(rule_map["min_order_notional"])),
                min_weight_delta=Decimal(str(rule_map["min_weight_delta"])),
            ),
            availability_mode=AvailabilityMode(str(cfg_map["availability_mode"])),
            snapshot_id=(
                str(cfg_map["snapshot_id"]) if cfg_map.get("snapshot_id") else None
            ),
            snapshot_sha256=(
                str(cfg_map["snapshot_sha256"]) if cfg_map.get("snapshot_sha256") else None
            ),
            live_trading_enabled=False,
            exchange_api_key_configured=False,
            live_order_endpoint=None,
        )
        raw_hist = raw.get("history")
        if not isinstance(raw_hist, list):
            raise StorageError("invalid checkpoint history")
        history = tuple(ForwardDecisionRecord.from_dict(item) for item in raw_hist)
        last_proc = raw.get("last_processed_open_time")
        last_poll = raw.get("last_poll_at")
        daily_date_raw = raw.get("daily_start_date")
        daily_eq_raw = raw.get("daily_start_equity")
        peak_eq_raw = raw.get("peak_equity")
        return cls(
            account_config=cfg,
            opened_at=_parse_dt(raw["opened_at"], "opened_at"),
            last_processed_open_time=(
                _parse_dt(last_proc, "last_processed_open_time") if last_proc else None
            ),
            last_poll_at=_parse_dt(last_poll, "last_poll_at") if last_poll else None,
            history=history,
            state_digest=str(raw["state_digest"]),
            daily_start_date=str(daily_date_raw) if daily_date_raw else None,
            daily_start_equity=Decimal(str(daily_eq_raw)) if daily_eq_raw is not None else None,
            peak_equity=Decimal(str(peak_eq_raw)) if peak_eq_raw is not None else None,
        )


@dataclass(frozen=True, slots=True)
class ForwardPollResult:
    """Outcome summary for a single forward market-data polling cycle."""

    polled_at: datetime
    processed_count: int
    duplicate_skipped_count: int
    stale_rejected_count: int
    audits: tuple[PaperStepAudit, ...]
    skipped_reasons: tuple[str, ...]
    rejected_reasons: tuple[str, ...]
    checkpoint: ForwardPaperCheckpoint


class ForwardPaperEngine:
    """Deduplicating, freshness-checked forward paper trading coordinator."""

    def __init__(
        self,
        config: PaperAccountConfig,
        *,
        opened_at: datetime,
        staleness_policy: ForwardStalenessPolicy | None = None,
        market_clock: MarketClock | None = None,
        risk_gate: RiskGate | None = None,
    ) -> None:
        _utc_aware(opened_at, "opened_at")
        self._config = config
        self._opened_at = opened_at
        self._policy = (
            staleness_policy if staleness_policy is not None else ForwardStalenessPolicy()
        )
        self._clock: MarketClock = (
            market_clock if market_clock is not None else LiveMarketClock()
        )
        self._risk_gate: RiskGate = risk_gate if risk_gate is not None else RiskGate()
        if not isinstance(self._risk_gate, RiskGate):
            raise ValidationError("risk_gate must be a RiskGate")
        self._paper_clock_now: list[datetime] = [opened_at]
        self._paper = PaperExecutionSession(
            config,
            opened_at=opened_at,
            market_clock=LiveMarketClock(clock_fn=lambda: self._paper_clock_now[0]),
        )
        self._history_candles: list[Candle] = []
        self._observed_history: dict[datetime, datetime] = {}
        self._records: list[ForwardDecisionRecord] = []
        self._last_processed_open_time: datetime | None = None
        self._last_poll_at: datetime | None = None
        self._peak_equity: Decimal = config.initial_cash
        self._current_day: date | None = None
        self._daily_start_equity: Decimal = config.initial_cash

    @property
    def paper_session(self) -> PaperExecutionSession:
        return self._paper

    @property
    def risk_gate(self) -> RiskGate:
        return self._risk_gate

    @property
    def peak_equity(self) -> Decimal:
        return self._peak_equity

    @property
    def current_day(self) -> date | None:
        return self._current_day

    @property
    def daily_start_equity(self) -> Decimal:
        return self._daily_start_equity

    def daily_start_equity_for(self, as_of: datetime, *, current_equity: Decimal) -> Decimal:
        """Return UTC-day starting equity baseline without resetting mid-day."""
        day = as_of.astimezone(UTC).date()
        if self._current_day is None or day > self._current_day:
            return current_equity
        return self._daily_start_equity

    def _update_equity_baselines(self, as_of: datetime, mark_price: Decimal) -> Decimal:
        mark_eq = self._paper.current_equity(mark_price)
        if mark_eq > self._peak_equity:
            self._peak_equity = mark_eq
        day = as_of.astimezone(UTC).date()
        if self._current_day is None or day > self._current_day:
            self._current_day = day
            self._daily_start_equity = mark_eq
        return mark_eq

    @property
    def last_processed_open_time(self) -> datetime | None:
        return self._last_processed_open_time

    def state_digest(self) -> str:
        """Deterministic cryptographic fingerprint of virtual wallet & order history."""
        payload = {
            "account_id": self._config.account_id,
            "cash": self._paper.cash,
            "position_qty": self._paper.position.quantity,
            "position_avg_cost": self._paper.position.avg_cost,
            "cumulative_fees": self._paper.cumulative_fees,
            "orders": [o.as_dict() for o in self._paper.orders],
            "fills": [f.as_dict() for f in self._paper.fills],
            "last_processed_open_time": (
                self._last_processed_open_time.isoformat()
                if self._last_processed_open_time
                else None
            ),
        }
        return canonical_sha256(payload)

    def checkpoint(self) -> ForwardPaperCheckpoint:
        return ForwardPaperCheckpoint(
            account_config=self._config,
            opened_at=self._opened_at,
            last_processed_open_time=self._last_processed_open_time,
            last_poll_at=self._last_poll_at,
            history=tuple(self._records),
            state_digest=self.state_digest(),
            daily_start_date=self._current_day.isoformat() if self._current_day else None,
            daily_start_equity=self._daily_start_equity,
            peak_equity=self._peak_equity,
        )

    @classmethod
    def restore(
        cls,
        checkpoint: ForwardPaperCheckpoint,
        *,
        staleness_policy: ForwardStalenessPolicy | None = None,
        market_clock: MarketClock | None = None,
        risk_gate: RiskGate | None = None,
    ) -> ForwardPaperEngine:
        """Rehydrate paper session deterministically from checkpoint and verify digest."""
        engine = cls(
            checkpoint.account_config,
            opened_at=checkpoint.opened_at,
            staleness_policy=staleness_policy,
            market_clock=market_clock,
            risk_gate=risk_gate,
        )
        for rec in checkpoint.history:
            rec_eval = (
                max(rec.observed_at, rec.bar.close_time)
                if rec.observed_at is not None
                else rec.bar.close_time
            )
            rec_decision = (
                max(rec_eval, rec.decision_at) if rec.decision_at is not None else rec_eval
            )
            if rec_decision > engine._paper_clock_now[0]:
                engine._paper_clock_now[0] = rec_decision
            engine._update_equity_baselines(rec_decision, rec.bar.close)
            engine._paper.step_bar(
                rec.bar,
                target_weight=rec.target_weight,
                strategy_id=rec.strategy_id,
                reason=rec.reason,
                observed_at=rec.observed_at,
                decision_at=rec.decision_at,
                risk_managed=rec.risk_managed,
                risk_status=rec.risk_status,
            )
            engine._history_candles.append(rec.bar)
            if rec.observed_at is not None:
                engine._observed_history[rec.bar.open_time] = rec.observed_at
            engine._records.append(rec)
            engine._last_processed_open_time = rec.bar.open_time
        engine._last_poll_at = checkpoint.last_poll_at
        if checkpoint.daily_start_date is not None and checkpoint.daily_start_equity is not None:
            engine._current_day = date.fromisoformat(checkpoint.daily_start_date)
            engine._daily_start_equity = checkpoint.daily_start_equity
        if checkpoint.peak_equity is not None:
            engine._peak_equity = max(engine._peak_equity, checkpoint.peak_equity)

        actual_digest = engine.state_digest()
        if actual_digest != checkpoint.state_digest:
            raise StorageError(
                f"checkpoint state digest mismatch on recovery: {actual_digest} != {checkpoint.state_digest}"
            )
        return engine

    def _apply_risk_gate(
        self,
        *,
        bar: Candle,
        decision_at: datetime,
        proposed_weight: Decimal,
        strategy_id: str,
        reason: str,
        mark_eq: Decimal,
        approved_risk_decision: RiskDecision | None,
    ) -> tuple[Decimal, str, str, str]:
        if approved_risk_decision is not None:
            if not isinstance(approved_risk_decision, RiskDecision):
                raise ValidationError("approved_risk_decision must be a RiskDecision")
            if approved_risk_decision.policy_version != self._risk_gate.policy.policy_version:
                raise SimulationError(
                    "approved_risk_decision policy_version mismatches active RiskGate"
                )
            if approved_risk_decision.blocked:
                return (
                    _ZERO,
                    "paper_wait",
                    f"{reason} [RiskGate:{approved_risk_decision.status.value}]",
                    approved_risk_decision.status.value,
                )
            capped = min(proposed_weight, approved_risk_decision.approved_weight)
            chosen_strat = strategy_id if capped > _ZERO else "paper_wait"
            return capped, chosen_strat, reason, approved_risk_decision.status.value

        cur_val = self._paper.position.quantity * bar.close
        cur_weight = cur_val / mark_eq if mark_eq > _ZERO else _ZERO
        policy_ver = self._risk_gate.policy.policy_version
        fc_id = f"fwd-{self._config.account_id}-{int(bar.open_time.timestamp())}"
        dec_kind = DecisionKind.SELECT_STRATEGY if proposed_weight > _ZERO else DecisionKind.WAIT
        dec = Decision(
            decision_id=f"dec-{fc_id}",
            forecast_id=fc_id,
            as_of=decision_at,
            kind=dec_kind,
            selected_strategy_id=strategy_id if dec_kind is DecisionKind.SELECT_STRATEGY else None,
            target_weight=proposed_weight,
            rationale=reason or "Forward paper decision",
            risk_policy_version=policy_ver,
        )
        fc = Forecast(
            forecast_id=fc_id,
            as_of=decision_at,
            market=self._config.market,
            horizon=self._config.timeframe.duration,
            target="return_class",
            thresholds={"down_below": Decimal("-0.005"), "up_above": Decimal("0.005")},
            probabilities={"up": Decimal("0.4"), "flat": Decimal("0.2"), "down": Decimal("0.4")},
            evidence_refs=(
                Evidence(
                    evidence_id=f"ev-{fc_id}",
                    kind=EvidenceKind.VERIFIED_MARKET_DATA,
                    source="forward_paper_engine",
                    summary=f"Closed bar {bar.open_time.isoformat()} close={bar.close}",
                    available_at=bar.close_time,
                    observed_at=decision_at,
                ),
            ),
            scenarios=(
                Scenario("bull", "Uptrend continues", "Break below stop", "bullish"),
                Scenario("bear", "Downtrend continues", "Break above stop", "bearish"),
                Scenario("sideways", "Range bound", "Volatility breakout", "neutral"),
            ),
            invalidation="RiskGate or strategy invalidation triggered",
            decision=dec,
            model_version=f"forward:{strategy_id}",
            risk_policy_version=policy_ver,
        )
        proposal = DecisionProposal(
            cycle_id=fc_id,
            as_of=decision_at,
            mode=CoordinatorMode.RULE_ONLY,
            decision_kind=dec_kind,
            selected_strategy_id=dec.selected_strategy_id,
            proposed_weight=proposed_weight,
            rationale=dec.rationale,
            forecast=fc,
            analyst_status=AnalystOutcomeStatus.ACCEPTED,
            input_snapshot_digest=fc_id,
            model_version=fc.model_version,
            prompt_version=None,
            policy_version=policy_ver,
            latest_data_at=bar.close_time,
            requires_risk_gate=True,
        )
        state = PortfolioRiskState(
            as_of=decision_at,
            equity=mark_eq,
            peak_equity=self._peak_equity,
            daily_start_equity=self._daily_start_equity,
            cash=self._paper.cash,
            current_position_weight=cur_weight,
            latest_data_at=bar.close_time,
        )
        risk_decision = self._risk_gate.evaluate(proposal, state)
        if risk_decision.trigger_emergency_stop and not self._risk_gate.is_emergency_stop_active:
            self._risk_gate.trigger_emergency_stop(
                reason=risk_decision.reasons[0] if risk_decision.reasons else "RiskGate halt"
            )
        final_w = risk_decision.approved_weight
        final_strat = (
            (risk_decision.approved_strategy_id or strategy_id) if final_w > _ZERO else "paper_wait"
        )
        final_reason = reason
        if risk_decision.blocked or final_w < proposed_weight:
            gate_msg = risk_decision.reasons[0] if risk_decision.reasons else risk_decision.status.value
            final_reason = f"{reason} [{risk_decision.status.value}: {gate_msg}]"
        return final_w, final_strat, final_reason, risk_decision.status.value

    def poll_and_step(
        self,
        candles: Sequence[Candle],
        *,
        decision_fn: ForwardDecisionFn | None = None,
        strategy: PureStrategy | None = None,
        observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
        polled_at: datetime | None = None,
        approved_risk_decision: RiskDecision | None = None,
    ) -> ForwardPollResult:
        """Process unseen fresh closed candles once while blocking duplicates and stale bars."""
        now = polled_at if polled_at is not None else self._clock.now
        _utc_aware(now, "polled_at")
        self._clock.ensure_reachable(now)
        self._last_poll_at = now

        ordered = sorted(candles, key=lambda c: c.open_time)
        max_age = self._policy.resolve_max_age(self._config.timeframe)

        audits: list[PaperStepAudit] = []
        skipped_reasons: list[str] = []
        rejected_reasons: list[str] = []
        dup_count = 0
        stale_count = 0

        for bar in ordered:
            if bar.market != self._config.market or bar.timeframe != self._config.timeframe:
                raise ValidationError("polled candle market/timeframe mismatches ForwardPaperEngine")

            if (
                self._last_processed_open_time is not None
                and bar.open_time <= self._last_processed_open_time
            ):
                msg = f"duplicate_bar_skipped:{bar.open_time.isoformat()}"
                if self._policy.duplicate_policy == "reject":
                    raise SimulationError(msg)
                dup_count += 1
                skipped_reasons.append(msg)
                continue

            obs_t = (
                observed_at_by_open_time.get(bar.open_time)
                if observed_at_by_open_time is not None
                else None
            )
            avail = effective_available_at(
                bar, mode=self._config.availability_mode, observed_at=obs_t
            )
            if avail is None:
                stale_count += 1
                rejected_reasons.append(
                    f"missing_availability_timestamp:{bar.open_time.isoformat()}"
                )
                continue

            if bar.close_time > now or avail > now:
                stale_count += 1
                rejected_reasons.append(
                    f"unclosed_or_future_bar_blocked:{bar.open_time.isoformat()}"
                )
                continue

            age = now - bar.close_time
            if age > max_age:
                stale_count += 1
                rejected_reasons.append(
                    f"stale_data_rejected:{bar.open_time.isoformat()}:age={int(age.total_seconds())}s"
                )
                continue

            prior_history = tuple(self._history_candles)
            if obs_t is not None:
                self._observed_history[bar.open_time] = obs_t
            decision_at = max(avail, bar.close_time, now)

            if decision_fn is not None:
                weight, strat_id, reason = decision_fn(prior_history, bar, now)
            elif strategy is not None:
                obs_slice = tuple([*prior_history, bar])
                obs = Observation.slice_available(
                    market=self._config.market,
                    timeframe=self._config.timeframe,
                    as_of=decision_at,
                    candles=obs_slice,
                    availability_mode=self._config.availability_mode,
                    observed_at_by_open_time=(
                        dict(self._observed_history) if self._observed_history else None
                    ),
                )
                sig = strategy.evaluate(obs)
                weight = sig.target_weight
                strat_id = sig.strategy_id
                reason = sig.reason
            else:
                weight = _ZERO
                strat_id = "paper_wait"
                reason = "Forward paper default WAIT"

            if decision_at > self._paper_clock_now[0]:
                self._paper_clock_now[0] = decision_at
            mark_eq = self._update_equity_baselines(decision_at, bar.close)
            weight, strat_id, reason, risk_status = self._apply_risk_gate(
                bar=bar,
                decision_at=decision_at,
                proposed_weight=weight,
                strategy_id=strat_id,
                reason=reason,
                mark_eq=mark_eq,
                approved_risk_decision=approved_risk_decision,
            )
            audit = self._paper.step_bar(
                bar,
                target_weight=weight,
                strategy_id=strat_id,
                reason=reason,
                observed_at=obs_t,
                decision_at=decision_at,
                risk_managed=True,
                risk_status=risk_status,
            )
            audits.append(audit)
            self._history_candles.append(bar)
            self._records.append(
                ForwardDecisionRecord(
                    bar=bar,
                    target_weight=weight,
                    strategy_id=strat_id,
                    reason=reason,
                    observed_at=obs_t,
                    decision_at=decision_at,
                    risk_managed=True,
                    risk_status=risk_status,
                )
            )
            self._last_processed_open_time = bar.open_time

        cp = self.checkpoint()
        return ForwardPollResult(
            polled_at=now,
            processed_count=len(audits),
            duplicate_skipped_count=dup_count,
            stale_rejected_count=stale_count,
            audits=tuple(audits),
            skipped_reasons=tuple(skipped_reasons),
            rejected_reasons=tuple(rejected_reasons),
            checkpoint=cp,
        )


def utc_now_default() -> datetime:
    return datetime.now(UTC)
