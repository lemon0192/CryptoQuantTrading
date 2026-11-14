"""Tests for P7-A ReplayClock, ObservationGate, and anti-lookahead cache isolation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.paper import ObservationGate, ReplayClock
from cryptoquanttrading.core.research import EvidenceLedger, EvidenceRecord, LedgerClaimCategory
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_T0 = datetime(2026, 4, 1, 0, tzinfo=UTC)


def _candles(count: int = 5) -> list[Candle]:
    items: list[Candle] = []
    for i in range(count):
        t = _T0 + timedelta(hours=i)
        px = Decimal("100") + Decimal(i * 10)
        items.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=t,
                open=px,
                high=px + Decimal("5"),
                low=px - Decimal("2"),
                close=px + Decimal("2"),
                volume=Decimal("20"),
                available_at=t + timedelta(hours=1),
            )
        )
    return items


def test_replay_clock_strictly_monotonic_and_sequential() -> None:
    clock = ReplayClock(_T0, total_steps=3)
    with pytest.raises(SimulationError, match="backward"):
        clock.advance_to(_T0 - timedelta(minutes=1))
    with pytest.raises(SimulationError, match="sequentially"):
        clock.advance_step(1, _T0 + timedelta(hours=1))

    clock.advance_step(0, _T0 + timedelta(hours=1))
    assert clock.step_index == 0
    assert clock.now == _T0 + timedelta(hours=1)


def test_observation_gate_blocks_future_candles_evidence_and_caches() -> None:
    candles = _candles(4)
    obs_map = {
        candles[0].open_time: candles[0].close_time,
        candles[1].open_time: candles[1].close_time,
        candles[2].open_time: candles[2].close_time + timedelta(hours=2),  # late observed bar
        candles[3].open_time: candles[3].close_time,
    }
    ledger = EvidenceLedger(
        [
            EvidenceRecord(
                evidence_id="ev-bar0",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="exchange_feed",
                snapshot_id="snap-1",
                published_at=candles[0].close_time,
                observed_at=candles[0].close_time,
                summary="Bar 0 closed cleanly.",
            ),
            EvidenceRecord(
                evidence_id="ev-future",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="exchange_feed",
                snapshot_id="snap-2",
                published_at=candles[3].close_time,
                observed_at=candles[3].close_time,
                summary="Future bar 3 event.",
            ),
            EvidenceRecord(
                evidence_id="ev-rumor",
                category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
                source_name="social",
                source_url="https://example.invalid/r",
                published_at=candles[0].close_time,
                observed_at=candles[0].close_time,
                summary="Rumor must remain blocked.",
            ),
        ]
    )
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        evidence_ledger=ledger,
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=obs_map,
    )

    step0 = gate.advance_next()
    assert len(step0.observation.candles) == 1
    assert step0.latest_bar.close == Decimal("102")
    assert [e.evidence_id for e in step0.admissible_evidence] == ["ev-bar0"]
    assert step0.excluded_evidence_count == 2
    assert step0.remaining_steps == 3

    # Future queries blocked even though full candles array lives inside gate
    with pytest.raises(SimulationError, match="blocked future query"):
        gate.visible_candles(candles[2].close_time)
    with pytest.raises(SimulationError, match="blocked future query"):
        gate.observation(candles[3].close_time)

    # Compute SMA at step0 & step1: caches remain isolated by as_of!
    sma_t0 = gate.cached_sma(2, as_of=step0.as_of)
    assert sma_t0 is None

    step1 = gate.advance_next()
    sma_t1 = gate.cached_sma(2, as_of=step1.as_of)
    assert sma_t1 == Decimal("107")  # (102 + 112) / 2
    # Querying earlier timestamp still returns None (never overwritten by future cache!)
    assert gate.cached_sma(2, as_of=step0.as_of) is None

    # UI summary leak detector catches accidental future timestamps
    leaked = dict(step0.ui_safe_summary())
    leaked["sneaky_future"] = candles[3].close_time.isoformat()
    with pytest.raises(SimulationError, match="future timestamp leak"):
        ObservationGate.assert_no_future_leak(leaked, as_of=step0.as_of)


def test_strict_observed_unobserved_bars_do_not_leak_latest_bar_or_close() -> None:
    candles = _candles(5)
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=None,
    )
    view0 = gate.advance_next()
    assert len(view0.observation.candles) == 0
    assert view0.latest_bar is None
    assert view0.current_bar_observed is False
    summary0 = view0.ui_safe_summary()
    assert summary0["availability_mode"] == AvailabilityMode.STRICT_OBSERVED.value
    assert summary0["current_bar_observed"] is False
    assert summary0["has_observed_bar"] is False
    assert summary0["latest_close"] is None
    assert summary0["latest_close_time"] is None


def test_strict_observed_partial_delayed_and_out_of_order_observations() -> None:
    candles = _candles(4)
    # Bar 0 observed late (+4h), Bar 1 unobserved, Bar 2 observed at +3h, Bar 3 observed at +4h
    obs_map = {
        candles[0].open_time: candles[0].close_time + timedelta(hours=4),
        candles[2].open_time: candles[2].close_time,
        candles[3].open_time: candles[3].close_time,
    }
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=obs_map,
    )
    step0 = gate.advance_next()
    assert step0.current_bar_observed is True
    assert step0.latest_bar == candles[3]  # bars 2 (+3h) & 3 (+4h) already observed by +5h
    assert candles[1] not in step0.observation.candles

    step1 = gate.advance_next()
    assert step1.current_bar_observed is False
    # Never leaks unobserved candles[1]
    assert step1.latest_bar != candles[1]
    assert candles[1] not in step1.observation.candles

    step2 = gate.advance_next()
    assert step2.current_bar_observed is True
    step3 = gate.advance_next()
    assert step3.current_bar_observed is True
    assert step3.latest_bar == candles[3]


def test_blind_replay_blocks_prediction_lock_on_unobserved_bar() -> None:
    from cryptoquanttrading.core.forecasts import (
        Decision,
        DecisionKind,
        Evidence,
        EvidenceKind,
        Forecast,
        Scenario,
    )
    from cryptoquanttrading.core.paper import BlindReplaySession, BlindTargetMask

    candles = _candles(3)
    obs_map = {candles[1].open_time: candles[1].close_time, candles[2].open_time: candles[2].close_time}
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=obs_map,
    )
    session = BlindReplaySession(
        gate,
        blind_mask=BlindTargetMask(enabled=True, prior_knowledge_risk_flagged=False),
        require_prediction_before_reveal=True,
    )
    start_res = session.start()
    assert start_res.revealed_view.latest_bar is None
    assert start_res.masked_display["latest_close"] is None
    assert start_res.masked_display["current_bar_observed"] is False

    dec = Decision(
        decision_id="dec-unobs",
        forecast_id="fc-unobs",
        as_of=start_res.revealed_view.as_of,
        kind=DecisionKind.WAIT,
        selected_strategy_id=None,
        target_weight=Decimal("0"),
        rationale="wait",
        risk_policy_version="policy-v1",
    )
    fc = Forecast(
        forecast_id="fc-unobs",
        as_of=start_res.revealed_view.as_of,
        market=_BTC,
        horizon=timedelta(hours=1),
        target="return_class",
        thresholds={"down_below": Decimal("-0.005"), "up_above": Decimal("0.005")},
        probabilities={"up": Decimal("0.4"), "flat": Decimal("0.2"), "down": Decimal("0.4")},
        evidence_refs=(
            Evidence(
                evidence_id="ev-0",
                kind=EvidenceKind.VERIFIED_MARKET_DATA,
                source="gate",
                summary="test",
                available_at=start_res.revealed_view.as_of,
                observed_at=start_res.revealed_view.as_of,
            ),
        ),
        scenarios=(
            Scenario("bull", "up", "down", "bullish"),
            Scenario("bear", "down", "up", "bearish"),
            Scenario("sideways", "flat", "move", "neutral"),
        ),
        invalidation="break",
        decision=dec,
        model_version="test-v1",
        risk_policy_version="policy-v1",
    )
    with pytest.raises(SimulationError, match="cannot lock prediction"):
        session.lock_prediction(fc)

    # Can advance past unobserved bar 0 to observed bar 1 without stalling
    step1 = session.reveal_next_bar_and_evaluate()
    assert step1.revealed_view.current_bar_observed is True
    assert step1.revealed_view.latest_bar == candles[1]


def test_coordinator_abstains_without_calling_ai_when_latest_bar_is_none() -> None:
    from cryptoquanttrading.core.forecasts import DecisionKind
    from cryptoquanttrading.core.paper import (
        AIStrategyCoordinator,
        ApprovedStrategyCatalog,
        CoordinatorMode,
    )
    from cryptoquanttrading.core.research import MockContextAnalyst

    candles = _candles(3)
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=None,
    )
    view = gate.advance_next()
    assert view.latest_bar is None

    called = False

    def _boom(_ctx):
        nonlocal called
        called = True
        raise AssertionError("analyst must not be invoked when no bar is observed")

    cat = ApprovedStrategyCatalog.from_registered_ids(
        ("sma_cross",), availability_mode=AvailabilityMode.STRICT_OBSERVED
    )
    coord = AIStrategyCoordinator(cat, analyst=MockContextAnalyst(_boom), mode=CoordinatorMode.HYBRID)
    prop = coord.propose(view, cycle_id="unobs-0")
    assert called is False
    assert prop.decision_kind is DecisionKind.WAIT
    assert prop.proposed_weight == Decimal("0")
