"""Blind step-by-step replay: pre-outcome prediction lock -> bar reveal -> sealed evaluation (P7-B)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.analytics import (
    ForecastEvaluationReport,
    ForecastOutcome,
    evaluate_forecasts,
    resolve_forecast_outcome,
)
from cryptoquanttrading.core.forecasts import Forecast
from cryptoquanttrading.core.paper.gate import GateStepView, ObservationGate
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.core.research.scenarios import ForecastRevisionLog, RevisionEntry
from cryptoquanttrading.domain.models import Market
from cryptoquanttrading.errors import SimulationError, ValidationError


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value.strip()


@dataclass(frozen=True, slots=True)
class BlindTargetMask:
    """Optional timestamp & asset anonymization reducing hindsight/memory bias in replay."""

    enabled: bool = False
    blind_asset_label: str = "BLIND-ASSET-01"
    anchor_epoch: datetime = datetime(2000, 1, 1, 0, tzinfo=UTC)
    prior_knowledge_risk_flagged: bool = True

    def __post_init__(self) -> None:
        _non_empty(self.blind_asset_label, "blind_asset_label")
        if self.anchor_epoch.tzinfo is None or self.anchor_epoch.utcoffset() != timedelta(0):
            raise ValidationError("anchor_epoch must be timezone-aware UTC")

    def mask_view(
        self,
        view: GateStepView,
        *,
        origin_as_of: datetime,
    ) -> dict[str, object]:
        """Return safe display dictionary hiding ticker & historical calendar year when enabled."""
        base = view.ui_safe_summary()
        if not self.enabled:
            base["blind_mode"] = False
            base["prior_knowledge_risk_flagged"] = self.prior_knowledge_risk_flagged
            return base

        shifted = self.anchor_epoch + (view.as_of - origin_as_of)
        shifted_close = (
            self.anchor_epoch + (view.latest_bar.close_time - origin_as_of)
            if view.latest_bar is not None
            else None
        )
        return {
            "blind_mode": True,
            "step_index": view.step_index,
            "as_of": shifted.isoformat(),
            "symbol": self.blind_asset_label,
            "timeframe": view.observation.timeframe.value,
            "availability_mode": view.observation.availability_mode.value,
            "current_bar_observed": view.current_bar_observed,
            "has_observed_bar": view.latest_bar is not None,
            "visible_candle_count": len(view.observation.candles),
            "latest_close": str(view.latest_bar.close) if view.latest_bar is not None else None,
            "latest_close_time": shifted_close.isoformat() if shifted_close is not None else None,
            "visible_evidence_ids": [rec.evidence_id for rec in view.admissible_evidence],
            "excluded_evidence_count": view.excluded_evidence_count,
            "remaining_steps": view.remaining_steps,
            "prior_knowledge_risk_flagged": self.prior_knowledge_risk_flagged,
        }


class BlindReplayPhase(StrEnum):
    """Strict state progression preventing prediction tampering once next bar reveals."""

    INITIAL = "initial"
    AWAITING_PREDICTION_LOCK = "awaiting_prediction_lock"
    LOCKED_READY_TO_REVEAL = "locked_ready_to_reveal"
    COMPLETED = "completed"


@dataclass(frozen=True, slots=True)
class LockedStepPrediction:
    """Immutable locked forecast bound to step anchor price and sealed upon outcome reveal."""

    cycle_index: int
    forecast: Forecast
    revision_entry: RevisionEntry
    anchor_price: Decimal
    locked_at: datetime
    prior_knowledge_risk_flagged: bool
    revealed_outcome: ForecastOutcome | None = None
    outcome_revealed_at: datetime | None = None

    @property
    def sealed(self) -> bool:
        return self.revealed_outcome is not None

    def as_dict(self) -> dict[str, object]:
        return {
            "cycle_index": self.cycle_index,
            "forecast_id": self.forecast.forecast_id,
            "revision": self.forecast.revision,
            "content_digest": self.revision_entry.content_digest,
            "anchor_price": str(self.anchor_price),
            "locked_at": self.locked_at.isoformat(),
            "sealed": self.sealed,
            "prior_knowledge_risk_flagged": self.prior_knowledge_risk_flagged,
            "revealed_outcome": (
                self.revealed_outcome.as_dict() if self.revealed_outcome else None
            ),
            "outcome_revealed_at": (
                self.outcome_revealed_at.isoformat() if self.outcome_revealed_at else None
            ),
        }


@dataclass(frozen=True, slots=True)
class RevealStepResult:
    """Result emitted when next bar is disclosed after a locked prediction step."""

    revealed_view: GateStepView
    masked_display: dict[str, object]
    resolved_outcomes: tuple[ForecastOutcome, ...]
    phase: BlindReplayPhase


class BlindReplaySession:
    """Enforces Lock Prediction -> Reveal Next Bar -> Sealed Outcome Evaluation."""

    def __init__(
        self,
        gate: ObservationGate,
        *,
        blind_mask: BlindTargetMask | None = None,
        require_prediction_before_reveal: bool = True,
    ) -> None:
        if not isinstance(gate, ObservationGate):
            raise ValidationError("gate must be an ObservationGate")
        self._gate = gate
        self._mask = blind_mask if blind_mask is not None else BlindTargetMask(enabled=False)
        self._require_lock = require_prediction_before_reveal
        self._revision_log = ForecastRevisionLog()
        self._phase = BlindReplayPhase.INITIAL
        self._current_view: GateStepView | None = None
        self._origin_as_of: datetime | None = None
        self._predictions: dict[str, LockedStepPrediction] = {}
        self._ordered_ids: list[str] = []
        self._sealed_ids: set[str] = set()

    @property
    def phase(self) -> BlindReplayPhase:
        return self._phase

    @property
    def current_view(self) -> GateStepView | None:
        return self._current_view

    @property
    def locked_predictions(self) -> tuple[LockedStepPrediction, ...]:
        return tuple(self._predictions[fid] for fid in self._ordered_ids)

    @property
    def resolved_outcomes(self) -> tuple[ForecastOutcome, ...]:
        return tuple(
            p.revealed_outcome
            for p in self.locked_predictions
            if p.revealed_outcome is not None
        )

    def current_masked_display(self) -> dict[str, object]:
        if self._current_view is None or self._origin_as_of is None:
            raise SimulationError("replay session has not revealed its initial bar yet")
        return self._mask.mask_view(self._current_view, origin_as_of=self._origin_as_of)

    def start(self) -> RevealStepResult:
        """Reveal the initial context bar before locking the first forecast."""
        if self._phase is not BlindReplayPhase.INITIAL:
            raise SimulationError("BlindReplaySession already started")
        view = self._gate.advance_next()
        self._current_view = view
        self._origin_as_of = view.as_of
        self._phase = (
            BlindReplayPhase.AWAITING_PREDICTION_LOCK
            if self._gate.has_next
            else BlindReplayPhase.COMPLETED
        )
        return RevealStepResult(
            revealed_view=view,
            masked_display=self._mask.mask_view(view, origin_as_of=self._origin_as_of),
            resolved_outcomes=(),
            phase=self._phase,
        )

    def lock_prediction(self, forecast: Forecast) -> LockedStepPrediction:
        """Immutably lock pre-outcome prediction at current revealed `as_of`."""
        if not isinstance(forecast, Forecast):
            raise ValidationError("forecast must be a Forecast")
        if self._current_view is None:
            raise SimulationError("must start() replay session before locking predictions")
        if forecast.forecast_id in self._sealed_ids:
            raise SimulationError(
                f"forecast '{forecast.forecast_id}' cannot be modified after outcome reveal"
            )
        if forecast.forecast_id in self._predictions:
            raise SimulationError(
                f"forecast '{forecast.forecast_id}' is already locked in this replay session"
            )
        if forecast.market != self._gate.market:
            raise ValidationError("forecast.market mismatches BlindReplaySession market")
        if forecast.as_of != self._current_view.as_of:
            raise SimulationError(
                f"forecast.as_of ({forecast.as_of.isoformat()}) must equal current revealed "
                f"ObservationGate.as_of ({self._current_view.as_of.isoformat()})"
            )

        if self._current_view.latest_bar is None or not self._current_view.current_bar_observed:
            raise SimulationError(
                "cannot lock prediction before current bar is observed and available"
            )
        rev_entry = self._revision_log.lock_initial(
            forecast,
            locked_at=self._current_view.as_of,
            reason=f"blind replay cycle {self._current_view.step_index} lock",
        )
        locked = LockedStepPrediction(
            cycle_index=self._current_view.step_index,
            forecast=forecast,
            revision_entry=rev_entry,
            anchor_price=self._current_view.latest_bar.close,
            locked_at=self._current_view.as_of,
            prior_knowledge_risk_flagged=self._mask.prior_knowledge_risk_flagged,
        )
        self._predictions[forecast.forecast_id] = locked
        self._ordered_ids.append(forecast.forecast_id)
        if self._gate.has_next:
            self._phase = BlindReplayPhase.LOCKED_READY_TO_REVEAL
        return locked

    def update_locked_prediction_forbidden_check(self, forecast_id: str) -> None:
        """Raise explicit SimulationError if attempting any mutation after reveal."""
        if forecast_id in self._sealed_ids:
            raise SimulationError(
                f"forecast '{forecast_id}' is permanently sealed after outcome reveal"
            )

    def reveal_next_bar_and_evaluate(self) -> RevealStepResult:
        """Reveal next bar ONLY after current prediction lock, resolving matured forecasts."""
        if self._phase is BlindReplayPhase.INITIAL:
            raise SimulationError("call start() before reveal_next_bar_and_evaluate()")
        if self._phase is BlindReplayPhase.COMPLETED or not self._gate.has_next:
            raise SimulationError("no remaining future bars to reveal")
        if (
            self._require_lock
            and self._current_view is not None
            and self._current_view.current_bar_observed
            and self._phase is not BlindReplayPhase.LOCKED_READY_TO_REVEAL
        ):
            raise SimulationError(
                "must lock pre-outcome prediction before revealing the next bar"
            )

        next_view = self._gate.advance_next()
        self._current_view = next_view

        newly_resolved: list[ForecastOutcome] = []
        bar = next_view.latest_bar
        if bar is not None and next_view.current_bar_observed:
            for fid in self._ordered_ids:
                entry = self._predictions[fid]
                if entry.revealed_outcome is not None:
                    continue
                fc = entry.forecast
                if bar.close_time >= fc.expires_at and next_view.as_of >= fc.expires_at:
                    outcome = resolve_forecast_outcome(
                        fc,
                        entry_price=entry.anchor_price,
                        resolution_bar=bar,
                        observed_at=next_view.as_of,
                        mode=self._gate._mode,
                    )
                    sealed_entry = replace(
                        entry,
                        revealed_outcome=outcome,
                        outcome_revealed_at=next_view.as_of,
                    )
                    self._predictions[fid] = sealed_entry
                    self._sealed_ids.add(fid)
                    newly_resolved.append(outcome)

        self._phase = (
            BlindReplayPhase.AWAITING_PREDICTION_LOCK
            if self._gate.has_next
            else BlindReplayPhase.COMPLETED
        )
        assert self._origin_as_of is not None
        return RevealStepResult(
            revealed_view=next_view,
            masked_display=self._mask.mask_view(next_view, origin_as_of=self._origin_as_of),
            resolved_outcomes=tuple(newly_resolved),
            phase=self._phase,
        )

    def evaluation_report(self) -> ForecastEvaluationReport:
        """Score locked predictions against revealed outcomes strictly up to `ReplayClock.now`."""
        forecasts = [p.forecast for p in self.locked_predictions]
        outcomes = list(self.resolved_outcomes)
        return evaluate_forecasts(
            forecasts,
            outcomes,
            evaluation_as_of=self._gate.clock.now,
            market_clock=self._gate.clock,
            strict_replay_only=True,
        )

    @property
    def session_digest(self) -> str:
        payload = {
            "market": f"{self._gate.market.exchange.value}:{self._gate.market.symbol}",
            "blind_mode": self._mask.enabled,
            "predictions": [p.as_dict() for p in self.locked_predictions],
        }
        return canonical_sha256(payload)


def target_market_matches(candidate: Market, expected: Market) -> bool:
    return candidate == expected
