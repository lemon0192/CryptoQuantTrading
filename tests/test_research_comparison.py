"""Tests for P6-B fair strategy comparison and explicit mismatch warnings."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research import (
    build_registered_strategy,
    compare_experiment_records,
    run_fair_strategy_comparison,
    run_reproducible_experiment,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe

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


def test_fair_strategy_comparison_matches_all_conditions_cleanly() -> None:
    bars = _candles([100, 102, 105, 110, 108, 101, 97, 104, 112, 118])
    strategies = [
        build_registered_strategy("buy_and_hold"),
        build_registered_strategy("sma_cross", parameters={"fast_period": 2, "slow_period": 4}),
        build_registered_strategy("donchian_breakout", parameters={"entry_period": 3, "exit_period": 2}),
    ]
    report, recs = run_fair_strategy_comparison(
        bars,
        strategies,
        _BTC,
        Timeframe.DAY_1,
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        snapshot_id="snap-compare",
        snapshot_sha256="sha-compare",
        rank_by="sharpe_ratio",
    )

    assert len(recs) == 3
    assert report.fair_comparison is True
    assert report.mismatches == ()
    assert report.warnings == ()
    assert all(r.is_fair_baseline_match for r in report.rows)
    assert [r.rank for r in report.rows] == [1, 2, 3]

    parsed = json.loads(report.to_json())
    assert parsed["fair_comparison"] is True
    rows_csv = list(csv.DictReader(io.StringIO(report.to_csv())))
    assert len(rows_csv) == 3


def test_comparison_emits_explicit_warnings_on_period_capital_or_cost_mismatch() -> None:
    bars_full = _candles([100, 104, 108, 112, 116, 120])
    bars_short = bars_full[:4]

    s1 = build_registered_strategy("buy_and_hold")
    s2 = build_registered_strategy("sma_cross", parameters={"fast_period": 2, "slow_period": 3})

    r1 = run_reproducible_experiment(
        bars_full,
        s1,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="base",
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
    )
    r2 = run_reproducible_experiment(
        bars_short,  # period mismatch!
        s2,
        _BTC,
        Timeframe.DAY_1,
        experiment_name="unfair_contender",
        initial_cash=Decimal("50000"),  # capital mismatch!
        execution_rule=ExecutionRule(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),  # cost mismatch!
    )

    report = compare_experiment_records([r1, r2])
    assert report.fair_comparison is False
    mismatch_fields = {m.field for m in report.mismatches}
    assert {"period_end", "data_digest", "initial_cash", "fee_bps", "slippage_bps"}.issubset(
        mismatch_fields
    )
    assert report.warnings
    row_r2 = next(row for row in report.rows if row.experiment_id == r2.experiment_id)
    assert row_r2.is_fair_baseline_match is False
