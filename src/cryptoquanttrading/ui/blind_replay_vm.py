"""Blind replay view-model enforcing ObservationGate and zero future axis leak (P8-F)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cryptoquanttrading.core.forecasts import (
    ActionPlan,
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.core.paper import (
    BlindReplaySession,
    BlindTargetMask,
    GateStepView,
    ObservationGate,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import load_snapshot_candles
from cryptoquanttrading.ui.chart_viewport import ChartFrame, build_chart_frame


def _parse_dec(raw: str, name: str) -> Decimal:
    text = raw.strip()
    if not text:
        raise ValidationError(f"{name} cannot be empty")
    try:
        d = Decimal(text)
    except InvalidOperation as exc:
        raise ValidationError(f"invalid Decimal for {name}: {raw!r}") from exc
    if not d.is_finite():
        raise ValidationError(f"{name} must be finite")
    return d


@dataclass(frozen=True, slots=True)
class BlindReplayFrameState:
    """Strictly causal snapshot rendered by BlindReplayController and GPU FinancialPlotItem."""

    phase: str
    masked_display: dict[str, object]
    chart_frame: ChartFrame
    sma_fast_text: str
    sma_slow_text: str
    predictions: tuple[dict[str, object], ...]
    scorecard: dict[str, object]


class BlindReplayViewModel:
    """View-model wiring ObservationGate, BlindReplaySession, and causal ChartFrame slicing."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._gate: ObservationGate | None = None
        self._session: BlindReplaySession | None = None
        self._snapshot_id: str = ""
        self._timeframe: Timeframe = Timeframe.HOUR_1
        self._market: Market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")

    @property
    def session(self) -> BlindReplaySession | None:
        return self._session

    @property
    def gate(self) -> ObservationGate | None:
        return self._gate

    def _build_state(self) -> BlindReplayFrameState:
        if self._session is None or self._gate is None or self._session.current_view is None:
            raise SimulationError("blind replay session has not started")

        view: GateStepView = self._session.current_view
        masked = self._session.current_masked_display()

        # Pass strictly revealed observation candles clipped at view.as_of so min_price/max_price
        # and PlotItem axis bounds CANNOT inspect any future bar!
        frame = build_chart_frame(
            view.observation.candles,
            visible_until=view.as_of,
            max_bars=max(2, len(view.observation.candles)),
        )
        sma3 = self._gate.cached_sma(3, as_of=view.as_of)
        sma5 = self._gate.cached_sma(5, as_of=view.as_of)

        preds = tuple(p.as_dict() for p in self._session.locked_predictions)
        score_raw = self._session.evaluation_report()
        score_summary = {
            "evaluated_count": score_raw.evaluated_count,
            "pending_count": score_raw.pending_count,
            "directional_accuracy": score_raw.directional_accuracy.display,
            "brier_score": score_raw.brier_score.display,
            "ece": score_raw.expected_calibration_error.display,
            "abstention_rate": score_raw.abstention_rate.display,
            "session_digest": self._session.session_digest,
        }
        return BlindReplayFrameState(
            phase=self._session.phase.value,
            masked_display=masked,
            chart_frame=frame,
            sma_fast_text=f"{sma3:.4f}" if sma3 is not None else "n/a",
            sma_slow_text=f"{sma5:.4f}" if sma5 is not None else "n/a",
            predictions=preds,
            scorecard=score_summary,
        )

    def start_session(
        self,
        *,
        snapshot_id: str,
        initial_revealed_bars: int = 4,
        blind_mode: bool = True,
        blind_label: str = "BLIND-ASSET-01",
        require_prediction_before_reveal: bool = True,
    ) -> BlindReplayFrameState:
        """Load verified snapshot behind ObservationGate and reveal `initial_revealed_bars` cleanly."""
        if initial_revealed_bars < 1:
            raise ValidationError("initial_revealed_bars must be >= 1")
        catalog = SQLiteCatalog(self._data_dir)
        record, candles, observed_by_open = load_snapshot_candles(catalog, snapshot_id.strip())
        if len(candles) < 2:
            raise ValidationError("blind replay requires at least 2 candles in snapshot")

        market = Market(
            Exchange(str(record["exchange"])),
            MarketKind(str(record["kind"])),
            str(record["symbol"]),
        )
        timeframe = Timeframe(str(record["timeframe"]))
        progressive_strict = bool(observed_by_open) and all(
            (obs_t := observed_by_open.get(c.open_time)) is not None
            and (idx == len(candles) - 1 or obs_t <= candles[idx + 1].close_time)
            for idx, c in enumerate(candles)
        )
        mode = (
            AvailabilityMode.STRICT_OBSERVED
            if progressive_strict
            else AvailabilityMode.THEORETICAL_RECONSTRUCTION
        )
        gate = ObservationGate(
            candles,
            market=market,
            timeframe=timeframe,
            availability_mode=mode,
            observed_at_by_open_time=observed_by_open if progressive_strict else None,
            snapshot_id=str(record["id"]),
        )
        warmup = min(initial_revealed_bars, max(1, len(candles) - 1))
        for _ in range(warmup - 1):
            gate.advance_next()

        mask = BlindTargetMask(
            enabled=bool(blind_mode),
            blind_asset_label=blind_label.strip() or "BLIND-ASSET-01",
            prior_knowledge_risk_flagged=True,
        )
        session = BlindReplaySession(
            gate,
            blind_mask=mask,
            require_prediction_before_reveal=require_prediction_before_reveal,
        )
        session.start()

        self._gate = gate
        self._session = session
        self._snapshot_id = str(record["id"])
        self._market = market
        self._timeframe = timeframe
        return self._build_state()

    def lock_prediction(
        self,
        *,
        forecast_id: str,
        up_prob_text: str,
        down_prob_text: str,
        flat_prob_text: str = "0",
        invalidation: str = "Break beyond causal stop level",
        rationale: str = "Blind step forecast locked pre-reveal",
        decision_kind_text: str = "WAIT",
        selected_strategy_id: str = "",
        target_weight_text: str = "0",
        horizon_bars: int = 1,
    ) -> BlindReplayFrameState:
        """Build point-in-time Forecast at current revealed `as_of` and immutably lock it."""
        if self._session is None or self._session.current_view is None:
            raise SimulationError("start a blind replay session first")
        if horizon_bars < 1:
            raise ValidationError("horizon_bars must be >= 1")

        view = self._session.current_view
        if view.latest_bar is None or not view.current_bar_observed:
            raise SimulationError("cannot lock prediction before current bar is observed")
        p_up = _parse_dec(up_prob_text, "up_prob")
        p_down = _parse_dec(down_prob_text, "down_prob")
        p_flat = _parse_dec(flat_prob_text, "flat_prob")
        if p_flat > Decimal("0"):
            probs = {"up": p_up, "down": p_down, "flat": p_flat}
            thresholds = {"down_below": Decimal("-0.005"), "up_above": Decimal("0.005")}
        else:
            probs = {"up": p_up, "down": p_down}
            thresholds = {"down_below": Decimal("0"), "up_above": Decimal("0")}

        dec_kind = DecisionKind(decision_kind_text.strip().upper())
        weight = _parse_dec(target_weight_text or "0", "target_weight")
        strat = selected_strategy_id.strip() or None
        if dec_kind in (DecisionKind.WAIT, DecisionKind.NO_TRADE):
            strat = None
            weight = Decimal("0")

        fid = forecast_id.strip()
        if not fid:
            fid = f"blind-fc-s{view.step_index}"

        # Reject tampering with any previously sealed ID via session guard
        self._session.update_locked_prediction_forbidden_check(fid)

        inv = invalidation.strip() or "Price breaks causal support/resistance invalidation"
        rat = rationale.strip() or "Blind step pre-reveal prediction"
        decision = Decision(
            decision_id=f"dec-{fid}",
            forecast_id=fid,
            as_of=view.as_of,
            kind=dec_kind,
            selected_strategy_id=strat,
            target_weight=weight,
            rationale=rat,
            risk_policy_version="policy-v1",
        )
        action_plan = ActionPlan(
            plan_id=f"plan-{fid}",
            forecast_id=fid,
            decision=decision,
            market=self._market,
            timeframe=self._timeframe,
            entry_trigger="Causal bar-close evaluation",
            invalidation_condition=inv,
            max_target_weight=weight,
            recommended_strategy_id=strat,
            simulation_only=True,
        )
        ev_refs = (
            Evidence(
                evidence_id=f"blind-bar-{view.step_index}",
                kind=EvidenceKind.VERIFIED_MARKET_DATA,
                source="observation_gate",
                summary=f"Revealed bar {view.step_index} close={view.latest_bar.close}",
                available_at=view.as_of,
                observed_at=view.as_of,
                snapshot_id=self._snapshot_id,
            ),
        )
        scenarios = (
            Scenario(name="bull", trigger_condition="Breakout higher", invalidation=inv, implied_bias="bullish"),
            Scenario(name="bear", trigger_condition="Breakdown lower", invalidation=inv, implied_bias="bearish"),
            Scenario(name="sideways", trigger_condition="Range holds", invalidation=inv, implied_bias="neutral"),
        )
        forecast = Forecast(
            forecast_id=fid,
            as_of=view.as_of,
            market=self._market,
            horizon=timedelta(seconds=int(self._timeframe.duration.total_seconds()) * horizon_bars),
            target="return_class",
            thresholds=thresholds,
            probabilities=probs,
            evidence_refs=ev_refs,
            scenarios=scenarios,
            invalidation=inv,
            decision=decision,
            model_version="human-blind-operator-v1",
            risk_policy_version="policy-v1",
            prompt_version="blind-replay-ui-v1",
            revision=1,
            action_plan=action_plan,
        )
        self._session.lock_prediction(forecast)
        return self._build_state()

    def reveal_next_bar(self) -> BlindReplayFrameState:
        """Advance ObservationGate by one closed bar after prediction lock and seal matured items."""
        if self._session is None:
            raise SimulationError("start a blind replay session first")
        self._session.reveal_next_bar_and_evaluate()
        return self._build_state()

    def verify_sealed_immutable(self, forecast_id: str) -> None:
        """Explicitly confirm attempts to mutate a post-reveal forecast raise SimulationError."""
        if self._session is None:
            raise SimulationError("start a blind replay session first")
        self._session.update_locked_prediction_forbidden_check(forecast_id)
