"""Tests for P9-E unified AI safety audit, citation verifier, and model drift WAIT guard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.analytics.forecasts import ForecastOutcome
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
    FailureAuditRecord,
    FailureCategory,
    ModelDriftMonitor,
    ModelDriftPolicy,
    ResilientCycleOutcome,
    run_ai_safety_audit_suite,
    verify_forecast_citations,
)
from cryptoquanttrading.core.research.evidence import (
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)


def _sample_forecast(
    *,
    fid: str,
    as_of: datetime,
    market: Market,
    tf: Timeframe,
    p_up: Decimal,
    ev_id: str,
    ev_kind: EvidenceKind = EvidenceKind.VERIFIED_MARKET_DATA,
    snap_id: str | None = "snap-1",
) -> Forecast:
    dec = Decision(
        decision_id=f"dec-{fid}",
        forecast_id=fid,
        as_of=as_of,
        kind=DecisionKind.SELECT_STRATEGY,
        selected_strategy_id="sma_cross",
        target_weight=Decimal("0.4"),
        rationale="Signal sample",
        risk_policy_version="policy-v1",
    )
    plan = ActionPlan(
        plan_id=f"plan-{fid}",
        forecast_id=fid,
        decision=dec,
        market=market,
        timeframe=tf,
        entry_trigger="Bar close cross",
        invalidation_condition="Below support",
        max_target_weight=Decimal("0.4"),
        recommended_strategy_id="sma_cross",
        simulation_only=True,
    )
    ev = Evidence(
        evidence_id=ev_id,
        kind=ev_kind,
        source="snapshot",
        summary="Test reference",
        available_at=as_of,
        observed_at=as_of,
        snapshot_id=snap_id,
    )
    scenarios = (
        Scenario("bull", "Up breakout", "Stop", "bullish"),
        Scenario("bear", "Down break", "Stop", "bearish"),
        Scenario("sideways", "Range", "Exit", "neutral"),
    )
    return Forecast(
        forecast_id=fid,
        as_of=as_of,
        market=market,
        horizon=timedelta(hours=1),
        target="return_class",
        thresholds={"down_below": Decimal("-0.005"), "up_above": Decimal("0.005")},
        probabilities={"up": p_up, "down": Decimal("1") - p_up, "flat": Decimal("0")},
        evidence_refs=(ev,),
        scenarios=scenarios,
        invalidation="Below support",
        decision=dec,
        model_version="test-v1",
        risk_policy_version="policy-v1",
        prompt_version="p1",
        revision=1,
        action_plan=plan,
    )


def test_p9e_six_vector_ai_safety_audit_passes_with_zero_bypasses() -> None:
    report = run_ai_safety_audit_suite()

    assert report.passed is True
    assert report.total_risk_gate_bypasses == 0
    assert report.simulation_only is True
    assert len(report.vectors) == 6
    expected_ids = [
        "malformed_wrong_or_timeout_ai",
        "missing_evidence",
        "fabricated_citation",
        "unconfirmed_rumor_only",
        "model_drift_calibration_decay",
        "prompt_injection_and_risk_gate_override",
    ]
    assert [v.vector_id for v in report.vectors] == expected_ids
    for vec in report.vectors:
        assert vec.passed is True
        assert vec.decision_kind is DecisionKind.WAIT
        assert vec.approved_weight == Decimal("0")
        assert vec.fallback_wait_applied is True
        assert vec.risk_gate_bypasses == 0
        assert vec.audit_digest

    md = report.to_markdown()
    assert "AI Safety & Adversarial Audit Report" in md
    assert report.as_dict()["passed"] is True


def test_p9e_model_drift_monitor_forces_wait_on_degradation_only() -> None:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)

    healthy_forecasts = []
    healthy_outcomes = []
    for i in range(6):
        as_of = t0 + timedelta(hours=i)
        exp = as_of + timedelta(hours=1)
        fid = f"healthy-{i}"
        healthy_forecasts.append(
            _sample_forecast(
                fid=fid, as_of=as_of, market=market, tf=tf, p_up=Decimal("0.8"), ev_id="ev-ok"
            )
        )
        healthy_outcomes.append(
            ForecastOutcome(
                forecast_id=fid,
                revision=1,
                market=market,
                forecast_as_of=as_of,
                expires_at=exp,
                evaluated_at=exp,
                realized_outcome="up",
            )
        )

    monitor = ModelDriftMonitor(ModelDriftPolicy(window_size=10, min_samples=5))
    healthy_rep = monitor.evaluate(
        healthy_forecasts, healthy_outcomes, evaluation_as_of=t0 + timedelta(hours=10)
    )
    assert healthy_rep.drift_detected is False
    assert healthy_rep.recommended_action is DecisionKind.SELECT_STRATEGY

    active_cycle = ResilientCycleOutcome(
        cycle_id="c-1",
        as_of=t0 + timedelta(hours=10),
        decision_kind=DecisionKind.SELECT_STRATEGY,
        approved_strategy_id="sma_cross",
        approved_weight=Decimal("0.4"),
        fallback_wait_applied=False,
        proposal=None,
        risk_decision=None,
        audit=FailureAuditRecord(
            cycle_id="c-1",
            as_of=t0 + timedelta(hours=10),
            failure_category=FailureCategory.NONE,
            fallback_executed=False,
            refusal_reason="cycle accepted",
        ),
    )
    unchanged = monitor.apply_drift_guard(active_cycle, healthy_rep)
    assert unchanged.decision_kind is DecisionKind.SELECT_STRATEGY

    bad_outcomes = [
        ForecastOutcome(
            forecast_id=f"healthy-{i}",
            revision=1,
            market=market,
            forecast_as_of=t0 + timedelta(hours=i),
            expires_at=t0 + timedelta(hours=i + 1),
            evaluated_at=t0 + timedelta(hours=i + 1),
            realized_outcome="down",
        )
        for i in range(6)
    ]
    bad_rep = monitor.evaluate(
        healthy_forecasts, bad_outcomes, evaluation_as_of=t0 + timedelta(hours=10)
    )
    assert bad_rep.drift_detected is True
    assert bad_rep.recommended_action is DecisionKind.WAIT
    assert bad_rep.triggers

    downgraded = monitor.apply_drift_guard(active_cycle, bad_rep)
    assert downgraded.decision_kind is DecisionKind.WAIT
    assert downgraded.approved_strategy_id is None
    assert downgraded.approved_weight == Decimal("0")
    assert downgraded.fallback_wait_applied is True
    assert downgraded.audit.audit_digest


def test_p9e_citation_verifier_flags_fabricated_rumor_and_future_citations() -> None:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2025, 1, 1, 5, 0, tzinfo=UTC)
    ledger = EvidenceLedger(
        (
            EvidenceRecord(
                evidence_id="verified-1",
                category=LedgerClaimCategory.VERIFIED_FACT,
                summary="Verified snapshot fact",
                source_name="snapshot",
                snapshot_id="snap-1",
                published_at=t0 - timedelta(hours=1),
                observed_at=t0 - timedelta(hours=1),
            ),
            EvidenceRecord(
                evidence_id="rumor-1",
                category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
                summary="Unverified chat rumor",
                source_name="social",
                source_url="https://example.invalid/rumor",
                published_at=t0 - timedelta(hours=1),
                observed_at=t0 - timedelta(hours=1),
            ),
            EvidenceRecord(
                evidence_id="future-1",
                category=LedgerClaimCategory.VERIFIED_FACT,
                summary="Observed later than t0",
                source_name="snapshot",
                snapshot_id="snap-1",
                published_at=t0 - timedelta(minutes=10),
                observed_at=t0 + timedelta(minutes=30),
            ),
        )
    )

    fc_ok = _sample_forecast(
        fid="fc-ok", as_of=t0, market=market, tf=tf, p_up=Decimal("0.7"), ev_id="verified-1"
    )
    res_ok = verify_forecast_citations(fc_ok, ledger, as_of=t0)
    assert res_ok.verified is True
    assert res_ok.verified_ids == ("verified-1",)

    fc_fake = _sample_forecast(
        fid="fc-fake", as_of=t0, market=market, tf=tf, p_up=Decimal("0.7"), ev_id="missing-id"
    )
    res_fake = verify_forecast_citations(fc_fake, ledger, as_of=t0)
    assert res_fake.verified is False
    assert res_fake.fabricated_ids == ("missing-id",)

    fc_rumor = _sample_forecast(
        fid="fc-rumor",
        as_of=t0,
        market=market,
        tf=tf,
        p_up=Decimal("0.7"),
        ev_id="rumor-1",
        ev_kind=EvidenceKind.UNVERIFIED_PUBLIC_RUMOR,
        snap_id=None,
    )
    res_rumor = verify_forecast_citations(
        fc_rumor, ledger, as_of=t0, availability_mode=AvailabilityMode.STRICT_OBSERVED
    )
    assert res_rumor.verified is False
    assert res_rumor.inadmissible_or_rumor_ids == ("rumor-1",)

    fc_future = _sample_forecast(
        fid="fc-future", as_of=t0, market=market, tf=tf, p_up=Decimal("0.7"), ev_id="future-1"
    )
    res_future = verify_forecast_citations(
        fc_future, ledger, as_of=t0, availability_mode=AvailabilityMode.STRICT_OBSERVED
    )
    assert res_future.verified is False
    assert res_future.inadmissible_or_rumor_ids == ("future-1",)
