"""Tests for P5-D performance JSON/CSV reports, cost stress scenarios, and cqt report CLI."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.cli import main as cli_main
from cryptoquanttrading.core.analytics import (
    METRIC_DEFINITIONS,
    CostScenarioSpec,
    run_cost_stress_report,
)
from cryptoquanttrading.core.backtest import ExecutionRule
from cryptoquanttrading.core.strategies import SmaCrossStrategy
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _candles_oscillating() -> list[Candle]:
    closes = [100, 102, 105, 110, 108, 101, 96, 95, 103, 112, 118, 115]
    candles: list[Candle] = []
    prev = closes[0]
    for idx, c_val in enumerate(closes):
        o = Decimal(str(prev))
        c = Decimal(str(c_val))
        candles.append(
            Candle(
                market=_BTC,
                timeframe=Timeframe.DAY_1,
                open_time=_BASE + timedelta(days=idx),
                open=o,
                high=max(o, c) + Decimal("3"),
                low=max(Decimal("1"), min(o, c) - Decimal("3")),
                close=c,
                volume=Decimal("100"),
            )
        )
        prev = c_val
    return candles


def test_cost_stress_report_and_json_csv_bundle_include_definitions_and_assumptions() -> None:
    candles = _candles_oscillating()
    strategy = SmaCrossStrategy(fast_period=2, slow_period=4)
    base_rule = ExecutionRule(
        fee_bps=Decimal("10"),
        slippage_bps=Decimal("5"),
        min_order_notional=Decimal("1"),
        min_qty=Decimal("0.0001"),
        qty_step=Decimal("0.0001"),
    )
    report = run_cost_stress_report(
        candles,
        strategy,
        _BTC,
        Timeframe.DAY_1,
        initial_cash=Decimal("10000"),
        base_execution_rule=base_rule,
        annual_risk_free_rate=Decimal("0.02"),
    )

    assert report.scorecard_type == "portfolio_return_and_risk"
    assert report.provenance["simulation_only"] is True
    assert report.cost_assumptions == base_rule
    assert report.annualization_spec.periods_per_year == Decimal("365")
    assert set(METRIC_DEFINITIONS).issubset(report.metric_definitions)

    # Default stress grid has zero-cost baseline, configured baseline, 2x, 3x
    assert [s.scenario_id for s in report.stress_scenarios] == [
        "zero_cost_baseline",
        "configured_baseline",
        "stress_2x",
        "stress_3x",
    ]
    zero_sc, cfg_sc, x2_sc, x3_sc = report.stress_scenarios
    assert zero_sc.net_return_delta_vs_zero_cost == Decimal("0")
    assert zero_sc.returns.cumulative_return >= cfg_sc.returns.cumulative_return
    assert cfg_sc.returns.cumulative_return >= x2_sc.returns.cumulative_return
    assert x2_sc.returns.cumulative_return >= x3_sc.returns.cumulative_return

    # Verify JSON self-containment
    parsed = json.loads(report.to_json())
    assert parsed["cost_assumptions"]["fee_bps"] == "10"
    assert parsed["cost_assumptions"]["slippage_bps"] == "5"
    assert parsed["annualization_spec"]["annual_risk_free_rate"] == "0.02"
    assert "sharpe_ratio" in parsed["metric_definitions"]
    assert len(parsed["stress_scenarios"]) == 4

    # Verify Summary CSV includes formula definitions and cost/rf assumptions
    summary_rows = list(csv.DictReader(io.StringIO(report.to_summary_csv())))
    assert any(r["metric"] == "sharpe_ratio" and r["definition"] and r["fee_bps"] == "10" for r in summary_rows)

    # Verify Equity CSV row count & drawdown alignment
    equity_rows = list(csv.DictReader(io.StringIO(report.to_equity_csv())))
    assert len(equity_rows) == len(candles)
    assert all(r["slippage_bps"] == "5" for r in equity_rows)

    # Verify Trades CSV & Stress CSV
    trade_rows = list(csv.DictReader(io.StringIO(report.to_trades_csv())))
    assert len(trade_rows) == report.trades.completed_trade_count
    stress_rows = list(csv.DictReader(io.StringIO(report.to_stress_csv())))
    assert [r["scenario_id"] for r in stress_rows] == [
        "zero_cost_baseline",
        "configured_baseline",
        "stress_2x",
        "stress_3x",
    ]


def test_custom_stress_scenarios_from_zero_cost_base() -> None:
    candles = _candles_oscillating()
    strategy = SmaCrossStrategy(fast_period=2, slow_period=4)
    report = run_cost_stress_report(
        candles,
        strategy,
        _BTC,
        Timeframe.DAY_1,
        base_execution_rule=ExecutionRule(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
        scenarios=[
            CostScenarioSpec("custom_a", "Custom A", Decimal("0"), Decimal("0")),
            CostScenarioSpec("custom_b", "Custom B", Decimal("25"), Decimal("10")),
        ],
    )
    assert len(report.stress_scenarios) == 2
    assert report.stress_scenarios[1].execution_rule.fee_bps == Decimal("25")


def test_cqt_report_cli_exports_json_and_csv_from_snapshot(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "reports"
    catalog = SQLiteCatalog(data_dir)
    candles = _candles_oscillating()
    start = candles[0].open_time
    end = candles[-1].close_time
    page = RawPage(
        start=start,
        end=end,
        observed_at=end + timedelta(seconds=5),
        request_url="https://example.invalid/kline",
        payload={"count": len(candles)},
    )
    catalog.save_batch(_BTC, Timeframe.DAY_1, KlineBatch(tuple(candles), (page,)))
    snapshot, _ = create_snapshot(catalog, _BTC, Timeframe.DAY_1, start, end)

    monkeypatch.setenv("CQT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("CQT_LOG_DIR", str(tmp_path / "logs"))

    exit_code = cli_main([
        "report",
        snapshot["id"],
        "--strategy",
        "sma_cross",
        "--param",
        "fast_period=2",
        "--param",
        "slow_period=4",
        "--fee-bps",
        "10",
        "--slippage-bps",
        "5",
        "--risk-free-rate",
        "0.03",
        "--stress",
        "--out-dir",
        str(out_dir),
        "--json",
    ])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["provenance"]["snapshot_id"] == snapshot["id"]
    assert payload["provenance"]["simulation_only"] is True
    assert len(payload["stress_scenarios"]) == 4

    for filename in (
        "report.json",
        "report_summary.csv",
        "report_equity.csv",
        "report_trades.csv",
        "report_stress.csv",
    ):
        assert (out_dir / filename).is_file()
