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
