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

__all__ = [
    "BuyAndHoldStrategy",
    "DonchianBreakoutStrategy",
    "Observation",
    "PureStrategy",
    "RsiMeanReversionStrategy",
    "Signal",
    "SignalSide",
    "SmaCrossStrategy",
    "StrategyConfig",
    "TargetPosition",
    "generate_from_candles",
]
