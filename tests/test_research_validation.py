"""Tests for P6-D sequential Walk-Forward, untouched holdout, and parameter/cost sensitivity."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.research import (
    GridSearchBudget,
    run_sensitivity_analysis,
    run_walk_forward_validation,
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
                high=max(o, c) + Decimal("4"),
                low=max(Decimal("1"), min(o, c) - Decimal("4")),
                close=c,
                volume=Decimal("40"),
            )
        )
        prev = c_val
    return out


def test_walk_forward_keeps_holdout_untouched_during_tuning() -> None:
    dev_closes = [100, 102, 105, 110, 108, 102, 97, 99, 106, 113, 120, 117, 110, 105, 109, 116, 122, 125]
    holdout_a = [124, 120, 115, 118, 125, 130]
    holdout_b = [120, 105, 92, 85, 80, 75]

    bars_a = _candles(dev_closes + holdout_a)
    bars_b = _candles(dev_closes + holdout_b)

    common_kwargs = {
        "strategy_id": "sma_cross",
        "param_grid": {"fast_period": [1, 2], "slow_period": [3, 4]},
        "market": _BTC,
        "timeframe": Timeframe.DAY_1,
        "train_bars": 8,
        "oos_bars": 5,
        "holdout_bars": 6,
        "step_bars": 5,
        "budget": GridSearchBudget(max_candidates=10, min_completed_trades=0),
        "execution_rule": ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        "run_sensitivity": True,
    }
    wf_a = run_walk_forward_validation(bars_a, **common_kwargs)
    wf_b = run_walk_forward_validation(bars_b, **common_kwargs)

    assert wf_a.holdout_untouched_during_search is True
    assert wf_a.development_bar_count == 18
    assert wf_a.holdout_bar_count == 6
    assert wf_a.holdout_start == wf_a.development_end
    assert wf_a.development_data_digest == wf_b.development_data_digest
    assert wf_a.holdout_data_digest != wf_b.holdout_data_digest

    # Changing unseen holdout prices must produce IDENTICAL folds, tuning choices, and sensitivity!
    assert wf_a.folds == wf_b.folds
    assert wf_a.locked_holdout_parameters == wf_b.locked_holdout_parameters
    assert wf_a.sensitivity == wf_b.sensitivity

    # Chronological isolation inside every fold: train ends strictly <= oos start
    assert len(wf_a.folds) == 2
    for fold in wf_a.folds:
        assert fold.train_end <= fold.oos_start

    # Final holdout returns reflect differing unseen regimes cleanly
    assert wf_a.holdout_report is not None and wf_b.holdout_report is not None
    assert wf_a.holdout_report.returns.cumulative_return != wf_b.holdout_report.returns.cumulative_return
    assert json.loads(wf_a.to_json())["holdout_untouched_during_search"] is True


def test_sensitivity_matrix_and_validation_bounds() -> None:
    bars = _candles([100, 104, 108, 103, 98, 102, 110, 115])
    sens = run_sensitivity_analysis(
        bars,
        "sma_cross",
        [
            {"fast_period": 1, "slow_period": 3},
            {"fast_period": 2, "slow_period": 4},
        ],
        _BTC,
        Timeframe.DAY_1,
        cost_pairs=[
            (Decimal("0"), Decimal("0")),
            (Decimal("10"), Decimal("5")),
            (Decimal("30"), Decimal("15")),
        ],
    )
    assert sens.cell_count == 6
    assert sens.return_spread == sens.max_cumulative_return - sens.min_cumulative_return

    with pytest.raises(ValidationError, match="fewer than train_bars"):
        run_walk_forward_validation(
            bars,
            "buy_and_hold",
            {"gap_policy": ["reject"]},
            _BTC,
            Timeframe.DAY_1,
            train_bars=6,
            oos_bars=4,
            holdout_bars=2,  # leaves 6 dev < 6 + 4
        )
