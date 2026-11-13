"""Trade statistics, win/loss payoff, profit factor, and pre/post-cost ledger attribution (P5-C)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from cryptoquanttrading.core.analytics.common import MetricValue
from cryptoquanttrading.core.backtest.contracts import OrderSide
from cryptoquanttrading.core.backtest.engine import BacktestResult
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_RECONCILE_TOL = Decimal("1e-18")
_DEFAULT_MIN_TRADES_WARNING = 5


@dataclass(frozen=True, slots=True)
class CostAttribution:
    """Explicit ledger-reconciled breakdown of pre-cost vs post-cost performance."""

    initial_cash: Decimal
    final_equity: Decimal
    realized_pnl_before_fees: Decimal
    unrealized_pnl_before_open_fees: Decimal
    total_fees: Decimal
    total_slippage_cost: Decimal
    total_execution_costs: Decimal
    net_pnl: Decimal
    net_return: Decimal
    gross_of_fees_pnl: Decimal
    gross_of_fees_return: Decimal
    gross_before_all_costs_pnl: Decimal
    gross_before_all_costs_return: Decimal
    fee_drag_return: Decimal
    slippage_drag_return: Decimal
    total_cost_drag_return: Decimal
    attribution_note: str = (
        "gross_before_all_costs adds back observed fill fees and fill slippage relative to "
        "reference bar open; zero-cost path-dependent re-simulation is reported separately."
    )

    def as_dict(self) -> dict[str, object]:
        return {
            "initial_cash": str(self.initial_cash),
            "final_equity": str(self.final_equity),
            "realized_pnl_before_fees": str(self.realized_pnl_before_fees),
            "unrealized_pnl_before_open_fees": str(self.unrealized_pnl_before_open_fees),
            "total_fees": str(self.total_fees),
            "total_slippage_cost": str(self.total_slippage_cost),
            "total_execution_costs": str(self.total_execution_costs),
            "net_pnl": str(self.net_pnl),
            "net_return": str(self.net_return),
            "gross_of_fees_pnl": str(self.gross_of_fees_pnl),
            "gross_of_fees_return": str(self.gross_of_fees_return),
            "gross_before_all_costs_pnl": str(self.gross_before_all_costs_pnl),
            "gross_before_all_costs_return": str(self.gross_before_all_costs_return),
            "fee_drag_return": str(self.fee_drag_return),
            "slippage_drag_return": str(self.slippage_drag_return),
            "total_cost_drag_return": str(self.total_cost_drag_return),
            "attribution_note": self.attribution_note,
        }


@dataclass(frozen=True, slots=True)
class TradeStatistics:
    """Closed-trade scorecard and cost attribution reconciled with SpotWalletLedger."""

    completed_trade_count: int
    open_position_count: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    buy_fill_count: int
    sell_fill_count: int
    rejected_order_count: int
    total_traded_notional: Decimal
    win_rate: MetricValue
    loss_rate: MetricValue
    average_win: MetricValue
    average_loss: MetricValue
    payoff_ratio: MetricValue
    expectancy: MetricValue
    gross_expectancy: MetricValue
    profit_factor: MetricValue
    gross_profit_factor: MetricValue
    realized_gross_pnl: Decimal
    closed_trade_fees: Decimal
    realized_net_pnl: Decimal
    cost_attribution: CostAttribution
    ledger_reconciled: bool
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "completed_trade_count": self.completed_trade_count,
            "open_position_count": self.open_position_count,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "breakeven_trades": self.breakeven_trades,
            "buy_fill_count": self.buy_fill_count,
            "sell_fill_count": self.sell_fill_count,
            "rejected_order_count": self.rejected_order_count,
            "total_traded_notional": str(self.total_traded_notional),
            "win_rate": self.win_rate.as_dict(),
            "loss_rate": self.loss_rate.as_dict(),
            "average_win": self.average_win.as_dict(),
            "average_loss": self.average_loss.as_dict(),
            "payoff_ratio": self.payoff_ratio.as_dict(),
            "expectancy": self.expectancy.as_dict(),
            "gross_expectancy": self.gross_expectancy.as_dict(),
            "profit_factor": self.profit_factor.as_dict(),
            "gross_profit_factor": self.gross_profit_factor.as_dict(),
            "realized_gross_pnl": str(self.realized_gross_pnl),
            "closed_trade_fees": str(self.closed_trade_fees),
            "realized_net_pnl": str(self.realized_net_pnl),
            "cost_attribution": self.cost_attribution.as_dict(),
            "ledger_reconciled": self.ledger_reconciled,
            "warnings": list(self.warnings),
        }


def analyze_trades(
    result: BacktestResult,
    *,
    min_trades_warning: int = _DEFAULT_MIN_TRADES_WARNING,
) -> TradeStatistics:
    """Compute trade statistics and cost attribution strictly reconciled with ledger totals."""
    if not isinstance(result, BacktestResult):
        raise ValidationError("result must be a BacktestResult")
    if isinstance(min_trades_warning, bool) or min_trades_warning < 1:
        raise ValidationError("min_trades_warning must be an integer >= 1")
    if result.initial_cash <= _ZERO:
        raise ValidationError("BacktestResult.initial_cash must be positive")

    trades = result.completed_trades
    closed_gross = sum((t.gross_pnl for t in trades), start=_ZERO)
    closed_fees = sum((t.fees for t in trades), start=_ZERO)
    closed_net = sum((t.net_pnl for t in trades), start=_ZERO)
    open_fees = result.open_position.entry_fees_allocated if result.open_position else _ZERO
    fills_fees = sum((f.fee for f in result.fills), start=_ZERO)

    # Verify strict ledger reconciliation before returning any statistics.
    if abs(closed_gross - result.realized_pnl) > _RECONCILE_TOL:
        raise SimulationError(
            "ledger reconciliation mismatch: completed trades gross_pnl sum != realized_pnl"
        )
    if abs((closed_fees + open_fees) - result.total_fees) > _RECONCILE_TOL:
        raise SimulationError(
            "ledger reconciliation mismatch: trade fees + open fees != total_fees"
        )
    if abs(fills_fees - result.total_fees) > _RECONCILE_TOL:
        raise SimulationError(
            "ledger reconciliation mismatch: sum(fill.fee) != total_fees"
        )
    if abs(closed_net - (closed_gross - closed_fees)) > _RECONCILE_TOL:
        raise SimulationError(
            "ledger reconciliation mismatch: trade net_pnl sum != gross_pnl - fees"
        )
    expected_net = result.realized_pnl + result.unrealized_pnl - result.total_fees
    if abs(result.net_pnl - expected_net) > _RECONCILE_TOL:
        raise SimulationError("ledger reconciliation mismatch: BacktestResult.net_pnl invalid")
    if abs((result.initial_cash + result.net_pnl) - result.final_equity) > _RECONCILE_TOL:
        raise SimulationError("ledger reconciliation mismatch: final_equity != initial_cash + net_pnl")

    slippage_cost = _ZERO
    buy_fills = 0
    sell_fills = 0
    traded_notional = _ZERO
    for fill in result.fills:
        traded_notional += fill.notional
        if fill.side is OrderSide.BUY:
            buy_fills += 1
            slippage_cost += (fill.fill_price - fill.reference_price) * fill.quantity
        else:
            sell_fills += 1
            slippage_cost += (fill.reference_price - fill.fill_price) * fill.quantity

    total_exec_costs = result.total_fees + slippage_cost
    gross_of_fees_pnl = result.net_pnl + result.total_fees
    gross_before_all_pnl = result.net_pnl + total_exec_costs

    cost_attr = CostAttribution(
        initial_cash=result.initial_cash,
        final_equity=result.final_equity,
        realized_pnl_before_fees=result.realized_pnl,
        unrealized_pnl_before_open_fees=result.unrealized_pnl,
        total_fees=result.total_fees,
        total_slippage_cost=slippage_cost,
        total_execution_costs=total_exec_costs,
        net_pnl=result.net_pnl,
        net_return=result.net_pnl / result.initial_cash,
        gross_of_fees_pnl=gross_of_fees_pnl,
        gross_of_fees_return=gross_of_fees_pnl / result.initial_cash,
        gross_before_all_costs_pnl=gross_before_all_pnl,
        gross_before_all_costs_return=gross_before_all_pnl / result.initial_cash,
        fee_drag_return=result.total_fees / result.initial_cash,
        slippage_drag_return=slippage_cost / result.initial_cash,
        total_cost_drag_return=total_exec_costs / result.initial_cash,
    )

    wins = [t for t in trades if t.net_pnl > _ZERO]
    losses = [t for t in trades if t.net_pnl < _ZERO]
    breakeven = [t for t in trades if t.net_pnl == _ZERO]

    n = len(trades)
    warnings: list[str] = []
    if n == 0:
        warnings.append("No completed trades executed; trade-level metrics are N/A.")
        na_no_trades = MetricValue.na("no completed trades")
        return TradeStatistics(
            completed_trade_count=0,
            open_position_count=1 if result.open_position is not None else 0,
            winning_trades=0,
            losing_trades=0,
            breakeven_trades=0,
            buy_fill_count=buy_fills,
            sell_fill_count=sell_fills,
            rejected_order_count=len(result.rejected_orders),
            total_traded_notional=traded_notional,
            win_rate=na_no_trades,
            loss_rate=na_no_trades,
            average_win=na_no_trades,
            average_loss=na_no_trades,
            payoff_ratio=na_no_trades,
            expectancy=na_no_trades,
            gross_expectancy=na_no_trades,
            profit_factor=na_no_trades,
            gross_profit_factor=na_no_trades,
            realized_gross_pnl=closed_gross,
            closed_trade_fees=closed_fees,
            realized_net_pnl=closed_net,
            cost_attribution=cost_attr,
            ledger_reconciled=True,
            warnings=tuple(warnings),
        )

    if n < min_trades_warning:
        warnings.append(
            f"Low completed trade count ({n} < {min_trades_warning}); "
            "win rate and expectancy carry high uncertainty."
        )

    n_dec = Decimal(n)
    win_rate = MetricValue.of(Decimal(len(wins)) / n_dec)
    loss_rate = MetricValue.of(Decimal(len(losses)) / n_dec)
    expectancy = MetricValue.of(closed_net / n_dec)
    gross_expectancy = MetricValue.of(closed_gross / n_dec)

    sum_win_net = sum((t.net_pnl for t in wins), start=_ZERO)
    sum_loss_net_abs = sum((-t.net_pnl for t in losses), start=_ZERO)

    avg_win = (
        MetricValue.of(sum_win_net / Decimal(len(wins)))
        if wins
        else MetricValue.na("no winning completed trades")
    )
    avg_loss = (
        MetricValue.of(sum_loss_net_abs / Decimal(len(losses)))
        if losses
        else MetricValue.na("no losing completed trades")
    )

    if wins and losses:
        assert avg_win.value is not None and avg_loss.value is not None
        payoff_ratio = MetricValue.of(avg_win.value / avg_loss.value)
    elif not wins and not losses:
        payoff_ratio = MetricValue.na("all completed trades broke even; payoff ratio is undefined")
    elif not losses:
        payoff_ratio = MetricValue.na("no losing trades; payoff ratio is undefined")
    else:
        payoff_ratio = MetricValue.na("no winning trades; payoff ratio is undefined")

    if sum_loss_net_abs == _ZERO:
        profit_factor = MetricValue.na(
            "zero gross losses across completed trades; Profit Factor is undefined"
        )
    else:
        profit_factor = MetricValue.of(sum_win_net / sum_loss_net_abs)

    gross_wins_sum = sum((t.gross_pnl for t in trades if t.gross_pnl > _ZERO), start=_ZERO)
    gross_losses_abs = sum((-t.gross_pnl for t in trades if t.gross_pnl < _ZERO), start=_ZERO)
    if gross_losses_abs == _ZERO:
        gross_pf = MetricValue.na(
            "zero gross pre-fee losses across completed trades; gross Profit Factor is undefined"
        )
    else:
        gross_pf = MetricValue.of(gross_wins_sum / gross_losses_abs)

    return TradeStatistics(
        completed_trade_count=n,
        open_position_count=1 if result.open_position is not None else 0,
        winning_trades=len(wins),
        losing_trades=len(losses),
        breakeven_trades=len(breakeven),
        buy_fill_count=buy_fills,
        sell_fill_count=sell_fills,
        rejected_order_count=len(result.rejected_orders),
        total_traded_notional=traded_notional,
        win_rate=win_rate,
        loss_rate=loss_rate,
        average_win=avg_win,
        average_loss=avg_loss,
        payoff_ratio=payoff_ratio,
        expectancy=expectancy,
        gross_expectancy=gross_expectancy,
        profit_factor=profit_factor,
        gross_profit_factor=gross_pf,
        realized_gross_pnl=closed_gross,
        closed_trade_fees=closed_fees,
        realized_net_pnl=closed_net,
        cost_attribution=cost_attr,
        ledger_reconciled=True,
        warnings=tuple(warnings),
    )
