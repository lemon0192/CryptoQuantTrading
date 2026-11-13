"""Tests for P6-C bounded grid search preserving selected, rejected, and failed candidates."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research import (
    CandidateStatus,
    GridSearchBudget,
    InMemoryExperimentLedger,
    run_bounded_grid_search,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _candles(closes: list[int]) -> list[Candle]:
    out: list[Candle] = []
    prev = closes[0]
    for i, c_val in enumerate(closes):
        o = Decimal(str(prev))
        c = Decimal(str(c_val))
        out.append(
            Candle(
                market=_BTC,
                timeframe=Timeframe.DAY_1,
                open_time=_BASE + timedelta(days=i),
                open=o,
                high=max(o, c) + Decimal("3"),
                low=max(Decimal("1"), min(o, c) - Decimal("3")),
                close=c,
                volume=Decimal("25"),
            )
        )
        prev = c_val
    return out


def test_bounded_grid_search_tracks_selected_rejected_and_failed_candidates() -> None:
    bars = _candles([100, 102, 105, 110, 108, 101, 96, 95, 103, 112, 118, 115])
    ledger = InMemoryExperimentLedger()

    # Grid includes:
    # - fast=2, slow=4 -> valid, completes >= 1 trade -> SELECTED
    # - fast=3, slow=3 -> invalid fast >= slow -> FAILED (ValidationError captured!)
    # - fast=4, slow=3 -> invalid fast >= slow -> FAILED
    # - fast=3, slow=8 -> slow period too long to exit -> 0 completed trades -> REJECTED!
    report = run_bounded_grid_search(
        bars,
        "sma_cross",
        {"fast_period": [2, 3, 4], "slow_period": [3, 4, 8]},
        _BTC,
        Timeframe.DAY_1,
        budget=GridSearchBudget(max_candidates=12, min_completed_trades=1),
        rank_by="cumulative_return",
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        ledger=ledger,
    )

    assert report.total_candidates == 9
    assert report.selected_count >= 1
    assert report.rejected_count >= 1
    assert report.failed_count >= 2
    assert report.selected_count + report.rejected_count + report.failed_count == 9
    assert report.best_candidate is not None
    assert report.best_candidate.status is CandidateStatus.SELECTED

    statuses = {c.status for c in report.candidates}
    assert statuses == {CandidateStatus.SELECTED, CandidateStatus.REJECTED, CandidateStatus.FAILED}

    failed = [c for c in report.candidates if c.status is CandidateStatus.FAILED]
    assert all(c.error_code == "VALIDATION_ERROR" and c.error_message for c in failed)

    rejected = [c for c in report.candidates if c.status is CandidateStatus.REJECTED]
    assert all(c.rejection_reasons and c.experiment_record is not None for c in rejected)

    # Multiple-testing caution & CSV/JSON serialization
    assert "caution" in report.overfitting_warning.lower() or "out-of-sample" in report.overfitting_warning.lower()
    parsed = json.loads(report.to_json())
    assert len(parsed["candidates"]) == 9
    csv_rows = list(csv.DictReader(io.StringIO(report.to_csv())))
    assert len(csv_rows) == 9
    assert len(ledger.list_records()) == report.selected_count + report.rejected_count


def test_grid_search_rejects_excessive_candidate_count_above_budget() -> None:
    bars = _candles([100, 102, 104, 106, 108, 110])
    with pytest.raises(ValidationError, match="exceeds max_candidates budget"):
        run_bounded_grid_search(
            bars,
            "sma_cross",
            {"fast_period": [1, 2, 3], "slow_period": [4, 5, 6]},  # 9 > budget 5
            _BTC,
            Timeframe.DAY_1,
            budget=GridSearchBudget(max_candidates=5),
        )
