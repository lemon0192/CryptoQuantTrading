"""Tests for P7-B blind replay: lock -> reveal next bar -> seal forecast IDs -> score."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.forecasts import (
    Decision,
    DecisionKind,
    Evidence,
    EvidenceKind,
    Forecast,
    Scenario,
)
from cryptoquanttrading.core.paper import (
    BlindReplayPhase,
    BlindReplaySession,
    BlindTargetMask,
    ObservationGate,
)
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
_T0 = datetime(2026, 5, 1, 0, tzinfo=UTC)


def _candles() -> list[Candle]:
    closes = ["100", "105", "103"]
    items: list[Candle] = []
    for i, c_str in enumerate(closes):
        t = _T0 + timedelta(hours=i)
        c = Decimal(c_str)
        items.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=t,
                open=c - Decimal("1"),
                high=c + Decimal("2"),
                low=c - Decimal("2"),
                close=c,
                volume=Decimal("10"),
                available_at=t + timedelta(hours=1),
            )
        )
    return items


def _forecast(fid: str, as_of: datetime) -> Forecast:
    dec = Decision(
        decision_id=f"dec-{fid}",
        forecast_id=fid,
        as_of=as_of,
        kind=DecisionKind.SELECT_STRATEGY,
        selected_strategy_id="sma_cross",
        target_weight=Decimal("0.4"),
        rationale="Positive momentum at bar close",
        risk_policy_version="policy-v1",
    )
    return Forecast(
        forecast_id=fid,
        as_of=as_of,
        market=_BTC,
        horizon=timedelta(hours=1),
        target="return_class",
        thresholds={"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")},
        probabilities={"up": Decimal("0.60"), "flat": Decimal("0.25"), "down": Decimal("0.15")},
        evidence_refs=(
            Evidence(
                evidence_id=f"ev-{fid}",
                kind=EvidenceKind.VERIFIED_MARKET_DATA,
                source="candle_snapshot",
                summary="Verified bar close",
                available_at=as_of,
                observed_at=as_of,
                snapshot_id="snap-1",
            ),
        ),
        scenarios=(
            Scenario("bull", "Close holds above open", "Drops below support", "bullish"),
            Scenario("bear", "Reversal below low", "Reclaims high", "bearish"),
            Scenario("sideways", "Range bound", "Breakout", "neutral"),
        ),
        invalidation="Lose prior close",
        decision=dec,
        model_version="baseline-v1",
        risk_policy_version="policy-v1",
    )


def test_blind_replay_enforces_lock_before_reveal_and_forbids_post_reveal_edit() -> None:
    candles = _candles()
    gate = ObservationGate(
        candles,
        market=_BTC,
        timeframe=_TF,
        availability_mode=AvailabilityMode.THEORETICAL_RECONSTRUCTION,
    )
    session = BlindReplaySession(
        gate,
        blind_mask=BlindTargetMask(enabled=True, blind_asset_label="BLIND-SYNTH-A"),
    )

    step0 = session.start()
    assert session.phase is BlindReplayPhase.AWAITING_PREDICTION_LOCK
    assert step0.masked_display["symbol"] == "BLIND-SYNTH-A"
    assert step0.masked_display["prior_knowledge_risk_flagged"] is True
    assert step0.masked_display["as_of"].startswith("2000-01-01")  # historical date masked!

    # Cannot peek/reveal bar 1 before locking forecast for bar 0
    with pytest.raises(SimulationError, match="lock pre-outcome prediction"):
        session.reveal_next_bar_and_evaluate()

    fc0 = _forecast("fc-cycle-0", step0.revealed_view.as_of)
    locked0 = session.lock_prediction(fc0)
    assert locked0.anchor_price == Decimal("100")
    assert session.phase is BlindReplayPhase.LOCKED_READY_TO_REVEAL

    # Reveal bar 1 -> automatically evaluates & seals fc-cycle-0 (+5% return => 'up')
    step1 = session.reveal_next_bar_and_evaluate()
    assert len(step1.resolved_outcomes) == 1
    assert step1.resolved_outcomes[0].realized_outcome == "up"

    # Attempt to reuse or edit the same forecast_id AFTER reveal is strictly forbidden!
    fc0_tampered = _forecast("fc-cycle-0", step1.revealed_view.as_of)
    with pytest.raises(SimulationError, match="cannot be modified after outcome reveal"):
        session.lock_prediction(fc0_tampered)

    # Lock & reveal bar 2 -> resolves 'down' (-1.90% < -1%)
    fc1 = _forecast("fc-cycle-1", step1.revealed_view.as_of)
    session.lock_prediction(fc1)
    step2 = session.reveal_next_bar_and_evaluate()
    assert step2.phase is BlindReplayPhase.COMPLETED
    assert len(step2.resolved_outcomes) == 1
    assert step2.resolved_outcomes[0].realized_outcome == "down"

    report = session.evaluation_report()
    assert report.evaluated_count == 2
    assert report.directional_accuracy.value == Decimal("0.5")
