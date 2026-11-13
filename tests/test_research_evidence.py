"""Tests for P6-E EvidenceLedger provenance separation and strict replay gating."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.forecasts import EvidenceKind
from cryptoquanttrading.core.research import (
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
)
from cryptoquanttrading.domain.models import AvailabilityMode
from cryptoquanttrading.errors import SimulationError, ValidationError

_T0 = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def test_evidence_ledger_separates_categories_and_blocks_rumors_unknown_time_and_future() -> None:
    fact_snap = EvidenceRecord(
        evidence_id="ev-snap-01",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="bybit_snapshot",
        snapshot_id="snap_btc_1h",
        published_at=_T0,
        observed_at=_T0,
        summary="BTCUSDT hourly close = 92000",
        quantitative_data={"close": Decimal("92000")},
    )
    fact_news = EvidenceRecord(
        evidence_id="ev-sec-01",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="sec_edgar",
        source_url="https://www.sec.gov/Archives/filing-001",
        published_at=_T0 - timedelta(hours=2),
        observed_at=_T0 - timedelta(hours=1),
        summary="Official ETF filing posted",
    )
    interp = EvidenceRecord(
        evidence_id="ev-interp-01",
        category=LedgerClaimCategory.INTERPRETATION,
        source_name="quant_researcher",
        source_url="https://internal.local/notes/01",
        published_at=_T0 - timedelta(minutes=30),
        observed_at=_T0 - timedelta(minutes=15),
        summary="Momentum flattening near resistance",
    )
    counter = EvidenceRecord(
        evidence_id="ev-counter-01",
        category=LedgerClaimCategory.COUNTER_EVIDENCE,
        source_name="bybit_snapshot",
        snapshot_id="snap_btc_1h",
        published_at=_T0,
        observed_at=_T0,
        summary="RSI overbought above 75 argues against chasing breakout",
        refutes_ids=("ev-snap-01",),
    )
    rumor = EvidenceRecord(
        evidence_id="ev-rumor-01",
        category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
        source_name="social_feed",
        source_url="https://example.invalid/post/123",
        published_at=_T0 - timedelta(minutes=10),
        observed_at=_T0 - timedelta(minutes=5),
        summary="Unconfirmed exchange listing rumor",
    )
    no_provenance = EvidenceRecord(
        evidence_id="ev-nosrc-01",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="unknown",
        published_at=_T0 - timedelta(hours=1),
        observed_at=_T0,
        summary="Claim lacking verifiable URL or snapshot",
    )
    no_observed = EvidenceRecord(
        evidence_id="ev-noobs-01",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="public_feed",
        source_url="https://example.invalid/news/2",
        published_at=_T0 - timedelta(hours=1),
        observed_at=None,
        summary="Missing local observation timestamp",
    )
    future_obs = EvidenceRecord(
        evidence_id="ev-future-01",
        category=LedgerClaimCategory.VERIFIED_FACT,
        source_name="public_feed",
        source_url="https://example.invalid/news/3",
        published_at=_T0 + timedelta(minutes=5),
        observed_at=_T0 + timedelta(minutes=10),
        summary="Future event after as_of",
    )

    ledger = EvidenceLedger(
        [fact_snap, fact_news, interp, counter, rumor, no_provenance, no_observed, future_obs]
    )

    assert len(ledger.by_category(LedgerClaimCategory.VERIFIED_FACT)) == 5
    assert len(ledger.by_category(LedgerClaimCategory.UNCONFIRMED_RUMOR)) == 1
    assert len(ledger.by_category(LedgerClaimCategory.INTERPRETATION)) == 1
    assert len(ledger.by_category(LedgerClaimCategory.COUNTER_EVIDENCE)) == 1

    admissible = ledger.admissible_for(_T0, mode=AvailabilityMode.STRICT_OBSERVED)
    assert [r.evidence_id for r in admissible] == [
        "ev-snap-01",
        "ev-sec-01",
        "ev-interp-01",
        "ev-counter-01",
    ]

    excluded = {e.record.evidence_id: e.reason for e in ledger.excluded_for(_T0)}
    assert set(excluded) == {"ev-rumor-01", "ev-nosrc-01", "ev-noobs-01", "ev-future-01"}

    # Strict replay check must raise SimulationError on any blocked evidence ID
    with pytest.raises(SimulationError, match="unverified_public_rumor"):
        ledger.require_strict_admissible(["ev-snap-01", "ev-rumor-01"], _T0)
    with pytest.raises(SimulationError, match="strict replay blocked"):
        ledger.require_strict_admissible(["ev-future-01"], _T0)

    # Verify clean conversion into Phase 3 Forecast Evidence kinds
    assert fact_snap.to_forecast_evidence().kind is EvidenceKind.VERIFIED_MARKET_DATA
    assert fact_news.to_forecast_evidence().kind is EvidenceKind.VERIFIED_PUBLIC_FACT
    assert rumor.to_forecast_evidence().kind is EvidenceKind.UNVERIFIED_PUBLIC_RUMOR
    assert interp.to_forecast_evidence().kind is EvidenceKind.MODEL_INTERPRETATION

    parsed = json.loads(ledger.to_json())
    assert parsed["total_records"] == 8


def test_evidence_record_validation_rejects_bad_urls_timestamps_and_overwrites() -> None:
    with pytest.raises(ValidationError, match="http://"):
        EvidenceRecord(
            evidence_id="bad-url",
            category=LedgerClaimCategory.VERIFIED_FACT,
            source_name="feed",
            source_url="ftp://not-http",
            summary="bad scheme",
        )
    with pytest.raises(ValidationError, match="precede published_at"):
        EvidenceRecord(
            evidence_id="bad-time",
            category=LedgerClaimCategory.VERIFIED_FACT,
            source_name="feed",
            source_url="https://example.invalid/1",
            published_at=_T0,
            observed_at=_T0 - timedelta(minutes=1),
            summary="observed before published",
        )

    ledger = EvidenceLedger([
        EvidenceRecord(
            evidence_id="dup-1",
            category=LedgerClaimCategory.VERIFIED_FACT,
            source_name="feed",
            source_url="https://example.invalid/1",
            published_at=_T0,
            observed_at=_T0,
            summary="first summary",
        )
    ])
    with pytest.raises(ValidationError, match="conflicting evidence_id"):
        ledger.append(
            EvidenceRecord(
                evidence_id="dup-1",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="feed",
                source_url="https://example.invalid/1",
                published_at=_T0,
                observed_at=_T0,
                summary="tampered summary",
            )
        )
