"""Strategy contracts, concrete built-in strategies, and registry."""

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
    "Observation",
    "PureStrategy",
    "Signal",
    "SignalSide",
    "StrategyConfig",
    "TargetPosition",
    "generate_from_candles",
]
