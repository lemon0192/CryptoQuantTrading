"""Tests for P5-C trade statistics, payoff ratio, profit factor, and cost reconciliation."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.analytics import MetricStatus, analyze_trades
from cryptoquanttrading.core.backtest import ExecutionRule, run_backtest
from cryptoquanttrading.core.strategies import (
    Observation,
    Signal,
    SignalSide,
    StrategyConfig,
    generate_from_candles,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import SimulationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _bar(day_idx: int, open_: str, close: str) -> Candle:
    o = Decimal(open_)
    c = Decimal(close)
    return Candle(
        market=_BTC,
        timeframe=Timeframe.DAY_1,
        open_time=_BASE + timedelta(days=day_idx),
        open=o,
        high=max(o, c) + Decimal("5"),
        low=max(Decimal("1"), min(o, c) - Decimal("5")),
        close=c,
        volume=Decimal("50"),
    )


class _ThresholdWeightStrategy:
    """Test pure strategy outputting LONG when close >= 100 else FLAT."""

    def __init__(self, buy_indices: set[int]) -> None:
        self._buy_indices = buy_indices
        self._config = StrategyConfig("scripted", "1.0.0")

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return 1

    def evaluate(self, observation: Observation) -> Signal:
        idx = len(observation.candles) - 1
        if idx in self._buy_indices:
            return Signal(
                strategy_id=self._config.strategy_id,
                strategy_version=self._config.strategy_version,
                market=observation.market,
                timeframe=observation.timeframe,
                known_at=observation.as_of,
                target_weight=Decimal("1"),
                side=SignalSide.LONG,
                reason="enter",
                observation_as_of=observation.as_of,
            )
        return Signal(
            strategy_id=self._config.strategy_id,
            strategy_version=self._config.strategy_version,
            market=observation.market,
            timeframe=observation.timeframe,
            known_at=observation.as_of,
            target_weight=Decimal("0"),
            side=SignalSide.FLAT,
            reason="exit",
            observation_as_of=observation.as_of,
        )

    def generate(self, available_candles):
        return generate_from_candles(self, available_candles)


def test_trade_stats_and_cost_attribution_reconcile_with_ledger() -> None:
    # Trade 1 (win): signal BUY at bar 0 -> executes bar 1 open @ 100,
    # signal SELL at bar 1 -> executes bar 2 open @ 120.
    # Trade 2 (loss): signal BUY at bar 2 -> executes bar 3 open @ 120,
    # signal SELL at bar 3 -> executes bar 4 open @ 100.
    # Final bar 4 stays FLAT.
    candles = [
        _bar(0, "100", "100"),
        _bar(1, "100", "120"),
        _bar(2, "120", "120"),
        _bar(3, "120", "100"),
        _bar(4, "100", "100"),
    ]
    strategy = _ThresholdWeightStrategy(buy_indices={0, 2})
    rule = ExecutionRule(
        fee_bps=Decimal("10"),        # 0.1%
        slippage_bps=Decimal("5"),    # 0.05%
        min_order_notional=Decimal("1"),
        min_qty=Decimal("0.0001"),
        qty_step=Decimal("0.0001"),
    )
    res = run_backtest(
        candles,
        strategy,
        _BTC,
        Timeframe.DAY_1,
        initial_cash=Decimal("10000"),
        execution_rule=rule,
    )
    stats = analyze_trades(res)

    assert stats.ledger_reconciled is True
    assert stats.completed_trade_count == 2
    assert stats.open_position_count == 0
    assert stats.winning_trades == 1
    assert stats.losing_trades == 1
    assert stats.breakeven_trades == 0
    assert stats.buy_fill_count == 2
    assert stats.sell_fill_count == 2

    # Exact reconciliation against completed trades and fills
    assert stats.realized_gross_pnl == res.realized_pnl
    assert stats.closed_trade_fees == res.total_fees
    assert stats.realized_net_pnl == res.net_pnl
    assert stats.win_rate.value == Decimal("0.5")
    assert stats.loss_rate.value == Decimal("0.5")

    t1, t2 = res.completed_trades
    assert t1.net_pnl > Decimal("0") and t2.net_pnl < Decimal("0")
    assert stats.average_win.value == t1.net_pnl
    assert stats.average_loss.value == -t2.net_pnl
    assert stats.payoff_ratio.value == t1.net_pnl / (-t2.net_pnl)
    assert stats.profit_factor.value == t1.net_pnl / (-t2.net_pnl)
    assert stats.expectancy.value == (t1.net_pnl + t2.net_pnl) / Decimal("2")

    # Pre-cost attribution must exceed post-cost net performance by exact fees + slippage
    ca = stats.cost_attribution
    assert ca.total_fees == res.total_fees
    assert ca.total_slippage_cost > Decimal("0")
    assert ca.gross_of_fees_pnl == res.net_pnl + res.total_fees
    assert ca.gross_before_all_costs_pnl == res.net_pnl + ca.total_execution_costs
    assert ca.gross_before_all_costs_return > ca.gross_of_fees_return > ca.net_return
    assert any("Low completed trade count" in w for w in stats.warnings)


def test_zero_completed_trades_and_no_losses_report_na() -> None:
    # Buy and hold never sells, so 0 completed trades and 1 open position.
    candles = [_bar(0, "100", "100"), _bar(1, "100", "110"), _bar(2, "110", "120")]
    bt = run_backtest(candles, _ThresholdWeightStrategy({0, 1, 2}), _BTC, Timeframe.DAY_1)
    stats = analyze_trades(bt)
    assert stats.ledger_reconciled is True
    assert stats.completed_trade_count == 0
    assert stats.open_position_count == 1
    assert stats.win_rate.status is MetricStatus.NA
    assert stats.payoff_ratio.status is MetricStatus.NA
    assert stats.profit_factor.status is MetricStatus.NA
    assert stats.expectancy.status is MetricStatus.NA
    assert stats.cost_attribution.net_pnl == bt.net_pnl

    # Single winning trade -> win_rate=1, expectancy valid, payoff_ratio & profit_factor N/A
    win_bt = run_backtest(candles, _ThresholdWeightStrategy({0}), _BTC, Timeframe.DAY_1)
    win_stats = analyze_trades(win_bt)
    assert win_stats.completed_trade_count == 1
    assert win_stats.win_rate.value == Decimal("1")
    assert win_stats.average_loss.status is MetricStatus.NA
    assert win_stats.payoff_ratio.status is MetricStatus.NA
    assert win_stats.profit_factor.status is MetricStatus.NA
    assert win_stats.expectancy.is_available


def test_corrupted_ledger_totals_rejected() -> None:
    candles = [_bar(0, "100", "100"), _bar(1, "100", "120"), _bar(2, "120", "120")]
    bt = run_backtest(candles, _ThresholdWeightStrategy({0}), _BTC, Timeframe.DAY_1)
    tampered = replace(bt, realized_pnl=bt.realized_pnl + Decimal("1"))
    with pytest.raises(SimulationError, match="ledger reconciliation mismatch"):
        analyze_trades(tampered)
