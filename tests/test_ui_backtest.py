"""Tests for P8-C BacktestViewModel parity and cooperative cancellation."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.data.analytics import run_snapshot_report
from cryptoquanttrading.data.backtest import run_snapshot_backtest
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui import (
    BacktestRunConfig,
    BacktestViewModel,
    CancellationToken,
    TaskCancelledError,
)
from phase12_helpers import BASE, MARKET, TF, batch, candle


def _seed_snapshot(data_dir: Path, closes: list[str]) -> str:
    cat = SQLiteCatalog(data_dir)
    bars = [candle(idx, price=c) for idx, c in enumerate(closes)]
    cat.save_batch(MARKET, TF, batch(*bars))
    record, _ = create_snapshot(cat, MARKET, TF, BASE, BASE + TF.duration * len(closes))
    return str(record["id"])


def test_backtest_viewmodel_matches_snapshot_backtest_and_report_parity(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap_id = _seed_snapshot(
        data_dir,
        ["100.00", "102.00", "98.00", "105.00", "112.00", "118.00", "115.00", "122.00"],
    )
    vm = BacktestViewModel(data_dir)
    strategies = vm.list_strategies()
    assert any(s["strategy_id"] == "sma_cross" for s in strategies)

    progress_seen: list[int] = []
    cfg = BacktestRunConfig.from_strings(
        snapshot_id=snap_id,
        strategy_id="sma_cross",
        parameters_text="fast_period=2, slow_period=4",
        initial_cash="10000",
        fee_bps="10",
        slippage_bps="5",
        include_stress=True,
    )
    out = vm.run_backtest(
        cfg,
        progress_cb=lambda cur, _tot, _msg: progress_seen.append(cur),
    )
    assert progress_seen and progress_seen[-1] == 8

    cat = SQLiteCatalog(data_dir)
    expected_bt = run_snapshot_backtest(
        cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 2, "slow_period": 4},
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
    )
    expected_rep = run_snapshot_report(
        cat,
        snap_id,
        "sma_cross",
        parameters={"fast_period": 2, "slow_period": 4},
        initial_cash=Decimal("10000"),
        execution_rule=ExecutionRule(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        include_stress=True,
    )

    assert out.backtest.final_equity == expected_bt.final_equity
    assert out.backtest.total_fees == expected_bt.total_fees
    assert out.backtest.fills == expected_bt.fills
    assert out.report.returns.cumulative_return == expected_rep.returns.cumulative_return
    assert out.report.drawdown.max_drawdown == expected_rep.drawdown.max_drawdown
    assert len(out.report.stress_scenarios) == len(expected_rep.stress_scenarios)


def test_backtest_viewmodel_cancels_mid_run_without_corrupting_catalog(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap_id = _seed_snapshot(data_dir, ["100", "101", "102", "103", "104", "105"])
    vm = BacktestViewModel(data_dir)
    cfg = BacktestRunConfig.from_strings(snapshot_id=snap_id, strategy_id="buy_and_hold")

    token = CancellationToken()

    def _abort_on_second(cur: int, _tot: int, _msg: str) -> None:
        if cur >= 2:
            token.cancel()

    with pytest.raises(TaskCancelledError):
        vm.run_backtest(cfg, token=token, progress_cb=_abort_on_second)

    # Snapshot ledger remains verified and completely readable after cancellation
    assert len(SQLiteCatalog(data_dir).list_snapshots()) == 1
