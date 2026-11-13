"""Tests for P6-A deterministic experiment IDs, provenance versioning, and append-only persistence."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research import (
    InMemoryExperimentLedger,
    build_registered_strategy,
    run_reproducible_experiment,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import StorageError, ValidationError
from cryptoquanttrading.storage.research_store import ResearchStore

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


def test_identical_inputs_yield_identical_experiment_id_and_result_digest() -> None:
    bars = _candles([100, 102, 105, 110, 108, 115, 120])
    s1 = build_registered_strategy("sma_cross", parameters={"fast_period": 2, "slow_period": 4})
    s2 = build_registered_strategy("sma_cross", parameters={"slow_period": 4, "fast_period": 2})

    ledger = InMemoryExperimentLedger()
    r1 = run_reproducible_experiment(
        bars,
        s1,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="sma_baseline",
        snapshot_id="snap-001",
        snapshot_sha256="abc123",
        model_version="rule-v1",
        prompt_version="p-v1",
        seed=42,
        recorded_at=datetime(2026, 2, 1, 0, tzinfo=UTC),
        ledger=ledger,
    )
    r2 = run_reproducible_experiment(
        list(reversed(bars)),  # order-invariant input sequence
        s2,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="sma_baseline",
        snapshot_id="snap-001",
        snapshot_sha256="abc123",
        model_version="rule-v1",
        prompt_version="p-v1",
        seed=42,
        recorded_at=datetime(2026, 3, 1, 0, tzinfo=UTC),
        ledger=ledger,
    )

    assert r1.experiment_id == r2.experiment_id
    assert r1.spec.spec_hash == r2.spec.spec_hash
    assert r1.result_digest == r2.result_digest
    assert len(ledger.list_records()) == 1


def test_changing_version_seed_prompt_or_cost_produces_distinct_experiment_id() -> None:
    bars = _candles([100, 103, 106, 109, 112])
    strat = build_registered_strategy("buy_and_hold")

    base = run_reproducible_experiment(
        bars,
        strat,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="bh_test",
        model_version="m1",
        prompt_version="pv1",
        seed=1,
    )
    diff_seed = run_reproducible_experiment(
        bars,
        strat,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="bh_test",
        model_version="m1",
        prompt_version="pv1",
        seed=2,
    )
    diff_prompt = run_reproducible_experiment(
        bars,
        strat,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="bh_test",
        model_version="m1",
        prompt_version="pv2",
        seed=1,
    )
    diff_fee = run_reproducible_experiment(
        bars,
        strat,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="bh_test",
        execution_rule=ExecutionRule(fee_bps=Decimal("20")),
        model_version="m1",
        prompt_version="pv1",
        seed=1,
    )

    ids = {base.experiment_id, diff_seed.experiment_id, diff_prompt.experiment_id, diff_fee.experiment_id}
    assert len(ids) == 4


def test_sqlite_research_store_persists_and_blocks_conflicting_mutation(tmp_path: Path) -> None:
    bars = _candles([100, 105, 110, 115, 120])
    strat = build_registered_strategy("buy_and_hold")
    rec = run_reproducible_experiment(
        bars,
        strat,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="persisted_run",
        model_version="baseline-v1",
        prompt_version="prompt-v1",
        seed=7,
        tags=("phase6", "baseline"),
        notes="initial determinism check",
    )

    store = ResearchStore(tmp_path)
    assert store.save_experiment(rec) is True
    assert store.save_experiment(rec) is False  # idempotent repeat returns False
    loaded = store.get_experiment(rec.experiment_id)
    assert loaded["spec_hash"] == rec.spec.spec_hash
    assert loaded["result_digest"] == rec.result_digest
    assert loaded["seed"] == 7
    assert loaded["prompt_version"] == "prompt-v1"
    assert len(store.list_experiments()) == 1

    # Tampering result_digest under same experiment_id must be rejected cleanly.
    from dataclasses import replace

    tampered = replace(rec, result_digest="0" * 64)
    with pytest.raises(StorageError, match="non-deterministic conflict"):
        store.save_experiment(tampered)

    with pytest.raises(ValidationError, match="seed must be an integer >= 0"):
        run_reproducible_experiment(
            bars,
            strat,
            _BTC,
            Timeframe.DAY_1,
            experiment_name="bad_seed",
            seed=-1,
        )
