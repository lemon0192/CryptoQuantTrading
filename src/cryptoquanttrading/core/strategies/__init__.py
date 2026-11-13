"""Strategy contracts, concrete built-in strategies, and registry."""

from cryptoquanttrading.core.strategies.builtin import (
    BuyAndHoldStrategy,
    DonchianBreakoutStrategy,
    RsiMeanReversionStrategy,
    SmaCrossStrategy,
)
from cryptoquanttrading.core.strategies.contracts import (
    Observation,
    PureStrategy,
    Signal,
    SignalSide,
    StrategyConfig,
    TargetPosition,
    generate_from_candles,
)
from cryptoquanttrading.core.strategies.registry import (
    SignalSeriesReport,
    StrategyDescriptor,
    StrategyRegistry,
    default_strategy_registry,
    evaluate_snapshot_signals,
)

__all__ = [
    "BuyAndHoldStrategy",
    "DonchianBreakoutStrategy",
    "Observation",
    "PureStrategy",
    "RsiMeanReversionStrategy",
    "Signal",
    "SignalSeriesReport",
    "SignalSide",
    "SmaCrossStrategy",
    "StrategyConfig",
    "StrategyDescriptor",
    "StrategyRegistry",
    "TargetPosition",
    "default_strategy_registry",
    "evaluate_snapshot_signals",
    "generate_from_candles",
]
