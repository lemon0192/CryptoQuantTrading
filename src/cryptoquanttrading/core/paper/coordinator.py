"""AIStrategyCoordinator blending approved rule strategies with AI context (P7-E)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.forecasts import (
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.core.paper.gate import GateStepView
from cryptoquanttrading.core.research.analyst import (
    AIContextAnalyst,
    AnalysisRequest,
    AnalystOutcomeStatus,
    RuleBasedContextAnalyst,
    evaluate_context_safely,
)
from cryptoquanttrading.core.research.candidates import HypothesisRegistry, HypothesisStatus
from cryptoquanttrading.core.research.evidence import (
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
)
from cryptoquanttrading.core.research.experiments import build_registered_strategy, canonical_sha256
from cryptoquanttrading.core.strategies import PureStrategy, Signal, default_strategy_registry
from cryptoquanttrading.domain.models import AvailabilityMode
from cryptoquanttrading.errors import SimulationError, StrategyError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")


class CoordinatorMode(StrEnum):
    """Execution coordination policy controlling AI participation."""

    RULE_ONLY = "rule_only"
    HYBRID = "hybrid"
    AI_ADVISORY = "ai_advisory"


class ApprovedStrategyCatalog:
    """Explicit allowlist guaranteeing AI may only select audited or human-approved strategies."""

    def __init__(
        self,
        strategies: Mapping[str, PureStrategy],
    ) -> None:
        if not strategies:
            raise ValidationError("ApprovedStrategyCatalog requires at least one strategy")
        built_in = {d.strategy_id for d in default_strategy_registry().list_descriptors()}
        clean: dict[str, PureStrategy] = {}
        for sid, strat in sorted(strategies.items()):
            if not isinstance(sid, str) or not sid.strip():
                raise ValidationError("strategy_id must be a non-empty string")
            if not isinstance(strat, PureStrategy):
                raise ValidationError(f"entry '{sid}' must implement PureStrategy")
            if sid != strat.config.strategy_id:
                raise ValidationError(
                    f"catalog key '{sid}' mismatches strategy.config.strategy_id '{strat.config.strategy_id}'"
                )
            if sid not in built_in:
                raise StrategyError(f"unregistered strategy '{sid}' rejected from catalog")
            clean[sid] = strat
        self._strategies = clean

    @classmethod
    def from_registered_ids(
        cls,
        strategy_ids: Sequence[str],
        *,
        availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
        max_weight: Decimal = _ONE,
    ) -> ApprovedStrategyCatalog:
        if not strategy_ids:
            raise ValidationError("strategy_ids cannot be empty")
        built: dict[str, PureStrategy] = {}
        for sid in strategy_ids:
            built[sid] = build_registered_strategy(
                sid,
                max_weight=max_weight,
                availability_mode=availability_mode,
            )
        return cls(built)

    @classmethod
    def with_approved_hypothesis(
        cls,
        base_strategies: Mapping[str, PureStrategy],
        hypothesis_registry: HypothesisRegistry,
        proposal_id: str,
        *,
        availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> tuple[ApprovedStrategyCatalog, PureStrategy]:
        """Verify hypothesis has completed manual human approval before adding."""
        entry = hypothesis_registry.get(proposal_id)
        if entry.status is not HypothesisStatus.MANUALLY_APPROVED_FOR_RESEARCH:
            raise SimulationError(
                f"hypothesis '{proposal_id}' is not manually approved for research"
            )
        strat = hypothesis_registry.build_strategy_for_research(
            proposal_id, availability_mode=availability_mode
        )
        combined = dict(base_strategies)
        combined[strat.config.strategy_id] = strat
        return cls(combined), strat

    @property
    def strategy_ids(self) -> tuple[str, ...]:
        return tuple(self._strategies.keys())

    def get(self, strategy_id: str) -> PureStrategy:
        strat = self._strategies.get(strategy_id)
        if strat is None:
            raise StrategyError(
                f"strategy '{strategy_id}' is not in the approved strategy catalog"
            )
        return strat

    def contains(self, strategy_id: str) -> bool:
        return strategy_id in self._strategies


@dataclass(frozen=True, slots=True)
class DecisionProposal:
    """Proposal emitted by AIStrategyCoordinator before mandatory independent RiskGate check."""

    cycle_id: str
    as_of: datetime
    mode: CoordinatorMode
    decision_kind: DecisionKind
    selected_strategy_id: str | None
    proposed_weight: Decimal
    rationale: str
    forecast: Forecast
    analyst_status: AnalystOutcomeStatus
    input_snapshot_digest: str
    model_version: str
    prompt_version: str | None
    policy_version: str
    latest_data_at: datetime
    strategy_signal: Signal | None = None
    rumor_weight_used: Decimal = _ZERO
    prior_knowledge_risk_flagged: bool = True
    requires_risk_gate: bool = True

    def as_dict(self) -> dict[str, object]:
        return {
            "cycle_id": self.cycle_id,
            "as_of": self.as_of.isoformat(),
            "mode": self.mode.value,
            "decision_kind": self.decision_kind.value,
            "selected_strategy_id": self.selected_strategy_id,
            "proposed_weight": str(self.proposed_weight),
            "rationale": self.rationale,
            "forecast_id": self.forecast.forecast_id,
            "analyst_status": self.analyst_status.value,
            "input_snapshot_digest": self.input_snapshot_digest,
            "model_version": self.model_version,
            "prompt_version": self.prompt_version,
            "policy_version": self.policy_version,
            "latest_data_at": self.latest_data_at.isoformat(),
            "rumor_weight_used": str(self.rumor_weight_used),
            "prior_knowledge_risk_flagged": self.prior_knowledge_risk_flagged,
            "requires_risk_gate": self.requires_risk_gate,
            "simulation_only": True,
        }


class AIStrategyCoordinator:
    """Selects from approved strategies or WAIT based on causal observation and AI context."""

    def __init__(
        self,
        catalog: ApprovedStrategyCatalog,
        *,
        analyst: AIContextAnalyst | None = None,
        mode: CoordinatorMode = CoordinatorMode.HYBRID,
        default_rule_strategy_id: str | None = None,
        policy_version: str = "policy-v1",
        max_proposed_weight: Decimal = _ONE,
        auto_include_market_evidence: bool = True,
        prior_knowledge_risk_flagged: bool = True,
        thresholds: Mapping[str, Decimal] | None = None,
    ) -> None:
        if not isinstance(catalog, ApprovedStrategyCatalog):
            raise ValidationError("catalog must be an ApprovedStrategyCatalog")
        if not isinstance(mode, CoordinatorMode):
            raise ValidationError("mode must be a CoordinatorMode")
        if not isinstance(max_proposed_weight, Decimal) or not (
            _ZERO <= max_proposed_weight <= _ONE
        ):
            raise ValidationError("max_proposed_weight must be within [0, 1]")

        self._catalog = catalog
        self._analyst: AIContextAnalyst = (
            analyst if analyst is not None else RuleBasedContextAnalyst()
        )
        self._mode = mode
        self._default_rule_id = (
            default_rule_strategy_id
            if default_rule_strategy_id is not None
            else catalog.strategy_ids[0]
        )
        # Validate default strategy exists in catalog
        catalog.get(self._default_rule_id)

        self._policy_version = policy_version
        self._max_weight = max_proposed_weight
        self._auto_market_ev = auto_include_market_evidence
        self._prior_knowledge_flagged = prior_knowledge_risk_flagged
        self._thresholds = (
            dict(thresholds)
            if thresholds is not None
            else {"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")}
        )

    @property
    def mode(self) -> CoordinatorMode:
        return self._mode

    @property
    def catalog(self) -> ApprovedStrategyCatalog:
        return self._catalog

    @staticmethod
    def _compute_input_digest(view: GateStepView) -> str:
        payload = {
            "as_of": view.as_of.isoformat(),
            "symbol": view.observation.market.symbol,
            "closes": [str(c.close) for c in view.observation.candles],
            "evidence_ids": [e.evidence_id for e in view.admissible_evidence],
        }
        return canonical_sha256(payload)

    @staticmethod
    def _build_quant_snapshot(view: GateStepView) -> dict[str, object]:
        candles = view.observation.candles
        latest_close = candles[-1].close
        prev_close = candles[-2].close if len(candles) >= 2 else latest_close
        ret_1bar = (
            (latest_close / prev_close) - _ONE if prev_close > _ZERO else _ZERO
        )
        trend_dir = (
            "bullish"
            if ret_1bar > _ZERO
            else ("bearish" if ret_1bar < _ZERO else "neutral")
        )
        return {
            "latest_close": latest_close,
            "return_1bar": ret_1bar,
            "trend_score": ret_1bar * Decimal("10"),
            "trend_direction": trend_dir,
            "candle_count": len(candles),
            "allow_risk_on": True,
            "drawdown_halted": False,
        }

    def propose(
        self,
        view: GateStepView,
        *,
        cycle_id: str,
        horizon: timedelta | None = None,
    ) -> DecisionProposal:
        """Produce traceable DecisionProposal for current bar without executing orders."""
        obs = view.observation
        input_digest = self._compute_input_digest(view)
        fc_horizon = horizon if horizon is not None else obs.timeframe.duration
        forecast_id = f"fc-{cycle_id}"

        if view.latest_bar is None or not obs.candles:
            dec = Decision(
                decision_id=f"dec-{forecast_id}",
                forecast_id=forecast_id,
                as_of=view.as_of,
                kind=DecisionKind.WAIT,
                selected_strategy_id=None,
                target_weight=_ZERO,
                rationale="Abstained: no observed candles available at as_of",
                risk_policy_version=self._policy_version,
            )
            fc = Forecast(
                forecast_id=forecast_id,
                as_of=view.as_of,
                market=obs.market,
                horizon=fc_horizon,
                target="return_class",
                thresholds=self._thresholds,
                probabilities={"up": _ZERO, "flat": _ONE, "down": _ZERO},
                evidence_refs=(
                    Evidence(
                        evidence_id=f"mkt-{cycle_id}",
                        kind=EvidenceKind.VERIFIED_MARKET_DATA,
                        source="observation_gate",
                        summary="No observed candle available at step as_of",
                        available_at=view.as_of,
                        observed_at=view.as_of,
                        snapshot_id=obs.snapshot_id or f"gate-{view.step_index}",
                    ),
                ),
                scenarios=(
                    Scenario("bull", "Await observed candle", "No observed data", "neutral"),
                    Scenario("bear", "Await observed candle", "No observed data", "neutral"),
                    Scenario("sideways", "Await observed candle", "No observed data", "neutral"),
                ),
                invalidation="Observed candle becomes available",
                decision=dec,
                model_version="observation-gate-withheld",
                risk_policy_version=self._policy_version,
                prompt_version=None,
            )
            return DecisionProposal(
                cycle_id=cycle_id,
                as_of=view.as_of,
                mode=self._mode,
                decision_kind=DecisionKind.WAIT,
                selected_strategy_id=None,
                proposed_weight=_ZERO,
                rationale=dec.rationale,
                forecast=fc,
                analyst_status=AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR,
                input_snapshot_digest=input_digest,
                model_version=fc.model_version,
                prompt_version=None,
                policy_version=self._policy_version,
                latest_data_at=view.as_of,
                strategy_signal=None,
                rumor_weight_used=_ZERO,
                prior_knowledge_risk_flagged=self._prior_knowledge_flagged,
            )

        # Mode 0: AI disabled -> deterministic baseline rule strategy only
        if self._mode is CoordinatorMode.RULE_ONLY:
            strat = self._catalog.get(self._default_rule_id)
            sig = strat.evaluate(obs)
            capped_w = min(sig.target_weight, self._max_weight)
            kind = DecisionKind.SELECT_STRATEGY if capped_w > _ZERO else DecisionKind.WAIT
            sel_id = strat.config.strategy_id if kind is DecisionKind.SELECT_STRATEGY else None
            dec = Decision(
                decision_id=f"dec-{forecast_id}",
                forecast_id=forecast_id,
                as_of=view.as_of,
                kind=kind,
                selected_strategy_id=sel_id,
                target_weight=capped_w if kind is DecisionKind.SELECT_STRATEGY else _ZERO,
                rationale=f"Rule-only baseline ({strat.config.strategy_id}): {sig.reason}",
                risk_policy_version=self._policy_version,
            )
            fc = Forecast(
                forecast_id=forecast_id,
                as_of=view.as_of,
                market=obs.market,
                horizon=fc_horizon,
                target="return_class",
                thresholds=self._thresholds,
                probabilities={
                    "up": Decimal("0.50") if capped_w > _ZERO else Decimal("0.30"),
                    "flat": Decimal("0.30") if capped_w > _ZERO else Decimal("0.40"),
                    "down": Decimal("0.20") if capped_w > _ZERO else Decimal("0.30"),
                },
                evidence_refs=(
                    Evidence(
                        evidence_id=f"mkt-{cycle_id}",
                        kind=EvidenceKind.VERIFIED_MARKET_DATA,
                        source="observation_gate",
                        summary="Point-in-time closed market candle state",
                        available_at=view.as_of,
                        observed_at=view.as_of,
                        snapshot_id=obs.snapshot_id or f"gate-{view.step_index}",
                    ),
                ),
                scenarios=(
                    Scenario("bull", "Rule signal stays LONG", "Signal flips FLAT", "bullish"),
                    Scenario("bear", "Rule signal flips FLAT", "Price recovers MA", "bearish"),
                    Scenario("sideways", "Range compression", "Confirmed trend breakout", "neutral"),
                ),
                invalidation="Rule strategy returns FLAT signal",
                decision=dec,
                model_version=f"rule-only:{strat.config.strategy_id}@{strat.config.strategy_version}",
                risk_policy_version=self._policy_version,
                prompt_version=None,
            )
            return DecisionProposal(
                cycle_id=cycle_id,
                as_of=view.as_of,
                mode=self._mode,
                decision_kind=kind,
                selected_strategy_id=sel_id,
                proposed_weight=dec.target_weight,
                rationale=dec.rationale,
                forecast=fc,
                analyst_status=AnalystOutcomeStatus.ACCEPTED,
                input_snapshot_digest=input_digest,
                model_version=fc.model_version,
                prompt_version=None,
                policy_version=self._policy_version,
                latest_data_at=view.latest_bar.close_time,
                strategy_signal=sig,
                rumor_weight_used=_ZERO,
                prior_knowledge_risk_flagged=self._prior_knowledge_flagged,
            )

        # Build point-in-time ledger strictly from admissible records already filtered by Gate
        records = list(view.admissible_evidence)
        if not records and self._auto_market_ev and view.excluded_evidence_count == 0:
            records.append(
                EvidenceRecord(
                    evidence_id=f"mkt-{cycle_id}",
                    category=LedgerClaimCategory.VERIFIED_FACT,
                    source_name="observation_gate_ohlcv",
                    snapshot_id=obs.snapshot_id or f"gate-{view.step_index}",
                    published_at=view.as_of,
                    observed_at=view.as_of,
                    summary="Verified point-in-time closed OHLCV observation slice.",
                    quantitative_data={"latest_close": view.latest_bar.close},
                )
            )
        local_ledger = EvidenceLedger(records)
        quant_snap = self._build_quant_snapshot(view)
        req = AnalysisRequest(
            forecast_id=forecast_id,
            as_of=view.as_of,
            market=obs.market,
            timeframe=obs.timeframe,
            horizon=fc_horizon,
            thresholds=self._thresholds,
            quantitative_snapshot=quant_snap,
            evidence_ledger=local_ledger,
            allowed_strategy_ids=self._catalog.strategy_ids,
            max_target_weight=self._max_weight,
            risk_policy_version=self._policy_version,
            availability_mode=obs.availability_mode,
        )
        outcome = evaluate_context_safely(req, self._analyst)

        if outcome.abstained or outcome.forecast.decision.kind in (
            DecisionKind.WAIT,
            DecisionKind.NO_TRADE,
        ):
            reason = outcome.rejection_reason or outcome.forecast.decision.rationale
            return DecisionProposal(
                cycle_id=cycle_id,
                as_of=view.as_of,
                mode=self._mode,
                decision_kind=DecisionKind.WAIT,
                selected_strategy_id=None,
                proposed_weight=_ZERO,
                rationale=reason,
                forecast=outcome.forecast,
                analyst_status=outcome.status,
                input_snapshot_digest=input_digest,
                model_version=outcome.forecast.model_version,
                prompt_version=outcome.forecast.prompt_version,
                policy_version=self._policy_version,
                latest_data_at=view.latest_bar.close_time,
                strategy_signal=None,
                rumor_weight_used=_ZERO,
                prior_knowledge_risk_flagged=self._prior_knowledge_flagged,
            )

        fc_dec = outcome.forecast.decision
        chosen_id = fc_dec.selected_strategy_id or self._default_rule_id
        if not self._catalog.contains(chosen_id):
            return DecisionProposal(
                cycle_id=cycle_id,
                as_of=view.as_of,
                mode=self._mode,
                decision_kind=DecisionKind.WAIT,
                selected_strategy_id=None,
                proposed_weight=_ZERO,
                rationale=f"Rejected unapproved strategy selection '{chosen_id}'",
                forecast=outcome.forecast,
                analyst_status=AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR,
                input_snapshot_digest=input_digest,
                model_version=outcome.forecast.model_version,
                prompt_version=outcome.forecast.prompt_version,
                policy_version=self._policy_version,
                latest_data_at=view.latest_bar.close_time,
                strategy_signal=None,
                rumor_weight_used=_ZERO,
                prior_knowledge_risk_flagged=self._prior_knowledge_flagged,
            )

        strat = self._catalog.get(chosen_id)
        strat_sig = strat.evaluate(obs)
        if self._mode is CoordinatorMode.HYBRID:
            combined_w = min(fc_dec.target_weight, strat_sig.target_weight, self._max_weight)
        else:
            combined_w = min(fc_dec.target_weight, self._max_weight)

        final_kind = (
            DecisionKind.SELECT_STRATEGY if combined_w > _ZERO else DecisionKind.WAIT
        )
        final_strat = chosen_id if final_kind is DecisionKind.SELECT_STRATEGY else None
        rationale = (
            f"{self._mode.value} ({chosen_id}): {fc_dec.rationale}"
            if final_kind is DecisionKind.SELECT_STRATEGY
            else f"{self._mode.value} abstained/flat ({chosen_id} signal={strat_sig.side.value})"
        )
        return DecisionProposal(
            cycle_id=cycle_id,
            as_of=view.as_of,
            mode=self._mode,
            decision_kind=final_kind,
            selected_strategy_id=final_strat,
            proposed_weight=combined_w if final_kind is DecisionKind.SELECT_STRATEGY else _ZERO,
            rationale=rationale,
            forecast=outcome.forecast,
            analyst_status=outcome.status,
            input_snapshot_digest=input_digest,
            model_version=outcome.forecast.model_version,
            prompt_version=outcome.forecast.prompt_version,
            policy_version=self._policy_version,
            latest_data_at=view.latest_bar.close_time,
            strategy_signal=strat_sig,
            rumor_weight_used=_ZERO,
            prior_knowledge_risk_flagged=self._prior_knowledge_flagged,
        )
