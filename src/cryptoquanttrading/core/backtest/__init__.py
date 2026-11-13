"""Pure backtest and virtual execution core shared across replay and forward paper."""

from cryptoquanttrading.core.backtest.clock import (
    LiveMarketClock,
    MarketClock,
    SimulatedMarketClock,
)
from cryptoquanttrading.core.backtest.contracts import (
    ExecutionRule,
    Fill,
    OrderIntent,
    OrderSide,
    OrderStatus,
    RejectedOrder,
    TimeEventKind,
    TimelineEvent,
    validate_chronological_events,
    validate_execution_timing,
)
from cryptoquanttrading.core.backtest.engine import (
    BacktestResult,
    BarStepOutcome,
    CompletedTrade,
    OpenPositionValuation,
    VirtualExecutionSession,
    run_backtest,
)
from cryptoquanttrading.core.backtest.execution import execute_order_at_bar
from cryptoquanttrading.core.backtest.ledger import (
    EquityPoint,
    LedgerEntry,
    LedgerEntryKind,
    Position,
    SpotWalletLedger,
)

__all__ = [
    "BacktestResult",
    "BarStepOutcome",
    "CompletedTrade",
    "EquityPoint",
    "ExecutionRule",
    "Fill",
    "LedgerEntry",
    "LedgerEntryKind",
    "LiveMarketClock",
    "MarketClock",
    "OpenPositionValuation",
    "OrderIntent",
    "OrderSide",
    "OrderStatus",
    "Position",
    "RejectedOrder",
    "SimulatedMarketClock",
    "SpotWalletLedger",
    "TimeEventKind",
    "TimelineEvent",
    "VirtualExecutionSession",
    "execute_order_at_bar",
    "run_backtest",
    "validate_chronological_events",
    "validate_execution_timing",
]
