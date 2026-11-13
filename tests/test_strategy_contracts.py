"""Tests for P3-A immutable strategy contracts, purity, and side-effect isolation."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.core.strategies import (
    Observation,
    PureStrategy,
    Signal,
    SignalSide,
    StrategyConfig,
    TargetPosition,
    generate_from_candles,
)
from cryptoquanttrading.domain.contracts import Strategy as DomainStrategyProtocol
from cryptoquanttrading.domain.contracts import TargetPosition as DomainTargetPositionProtocol
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import StrategyError, ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)

_FORBIDDEN_IMPORTS = frozenset({
    "sqlite3",
    "urllib",
    "http",
    "socket",
    "subprocess",
    "requests",
    "httpx",
    "aiohttp",
    "duckdb",
    "pyarrow",
    "PySide6",
    "PyQt6",
    "tkinter",
})
_FORBIDDEN_INTERNAL_PREFIXES = (
    "cryptoquanttrading.adapters",
    "cryptoquanttrading.storage",
)


def _candle(index: int, close: str = "102", *, available_at: datetime | None = None) -> Candle:
    opened = _BASE + _TF.duration * index
    price = Decimal(close)
    return Candle(
        market=_BTC,
        timeframe=_TF,
        open_time=opened,
        open=price,
        high=price + Decimal("3"),
        low=price - Decimal("3"),
        close=price,
        volume=Decimal("10"),
        available_at=available_at,
    )


class _EchoCloseStrategy:
    """Pure test strategy holding immutable config only."""

    def __init__(self, config: StrategyConfig) -> None:
        self._config = config

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return 1

    def evaluate(self, observation: Observation) -> Signal:
        if observation.latest_candle is None:
            return Signal(
                strategy_id=self._config.strategy_id,
                strategy_version=self._config.strategy_version,
                market=observation.market,
                timeframe=observation.timeframe,
                known_at=observation.as_of,
                target_weight=Decimal("0"),
                side=SignalSide.FLAT,
                reason="no_candles",
                observation_as_of=observation.as_of,
            )
        threshold = self._config.parameters["min_close"]
        assert isinstance(threshold, Decimal)
        latest = observation.latest_candle
        if latest.close >= threshold:
            return Signal(
                strategy_id=self._config.strategy_id,
                strategy_version=self._config.strategy_version,
                market=observation.market,
                timeframe=observation.timeframe,
                known_at=observation.as_of,
                target_weight=self._config.max_weight,
                side=SignalSide.LONG,
                reason="above_threshold",
                observation_as_of=observation.as_of,
                metadata={"close": latest.close},
            )
        return Signal(
            strategy_id=self._config.strategy_id,
            strategy_version=self._config.strategy_version,
            market=observation.market,
            timeframe=observation.timeframe,
            known_at=observation.as_of,
            target_weight=Decimal("0"),
            side=SignalSide.FLAT,
            reason="below_threshold",
            observation_as_of=observation.as_of,
            metadata={"close": latest.close},
        )

    def generate(self, available_candles):
        return generate_from_candles(self, available_candles)


def test_observation_blocks_future_and_unobserved_candles() -> None:
    c0 = _candle(0)
    c1 = _candle(1)
    with pytest.raises(ValidationError, match="future or unobserved"):
        Observation(
            market=_BTC,
            timeframe=_TF,
            as_of=c0.close_time,
            candles=(c0, c1),
        )

    delayed = _candle(0, available_at=c0.close_time + timedelta(minutes=10))
    with pytest.raises(ValidationError, match="future or unobserved"):
        Observation(
            market=_BTC,
            timeframe=_TF,
            as_of=c0.close_time,
            candles=(delayed,),
        )

    with pytest.raises(ValidationError, match="future or unobserved"):
        Observation(
            market=_BTC,
            timeframe=_TF,
            as_of=c0.close_time,
            candles=(c0,),
            availability_mode=AvailabilityMode.STRICT_OBSERVED,
        )


def test_observation_slice_available_isolates_strict_and_theoretical_modes() -> None:
    c0 = _candle(0)
    c1 = _candle(1)
    c2 = _candle(2)

    obs_theo = Observation.slice_available(
        _BTC, _TF, c1.close_time, [c2, c0, c1], snapshot_id="snap_abc"
    )
    assert [c.open_time for c in obs_theo.candles] == [c0.open_time, c1.open_time]
    assert obs_theo.latest_candle == c1
    assert obs_theo.snapshot_id == "snap_abc"

    observed_map = {
        c0.open_time: c0.close_time,
        c1.open_time: c1.close_time + timedelta(minutes=5),
    }
    obs_strict = Observation.slice_available(
        _BTC,
        _TF,
        c1.close_time,
        [c0, c1, c2],
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time=observed_map,
    )
    assert obs_strict.candles == (c0,)


def test_observation_requires_ascending_matching_market_and_is_immutable() -> None:
    c0 = _candle(0)
    c1 = _candle(1)
    with pytest.raises(ValidationError, match="ascending"):
        Observation(market=_BTC, timeframe=_TF, as_of=c1.close_time, candles=(c1, c0))

    other_market = Market(Exchange.BYBIT, MarketKind.SPOT, "ETHUSDT")
    other_candle = Candle(
        other_market, _TF, _BASE, Decimal("10"), Decimal("11"), Decimal("9"), Decimal("10"), Decimal("1")
    )
    with pytest.raises(ValidationError, match="mismatches"):
        Observation(market=_BTC, timeframe=_TF, as_of=c0.close_time, candles=(other_candle,))

    obs = Observation(
        market=_BTC,
        timeframe=_TF,
        as_of=c0.close_time,
        candles=(c0,),
        observed_at_by_open_time={c0.open_time: c0.close_time},
    )
    with pytest.raises(FrozenInstanceError):
        obs.as_of = c1.close_time  # type: ignore[misc]
    with pytest.raises(TypeError):
        obs.observed_at_by_open_time[c1.open_time] = c1.close_time  # type: ignore[index]


def test_strategy_config_immutability_float_rejection_and_deterministic_hash() -> None:
    with pytest.raises(ValidationError, match="floats are disallowed"):
        StrategyConfig("sma_cross", "1.0.0", parameters={"threshold": 0.5})

    cfg1 = StrategyConfig(
        strategy_id="sma_cross",
        strategy_version="1.0.0",
        parameters={"fast": 5, "slow": 20, "threshold": Decimal("0.01")},
    )
    cfg2 = StrategyConfig(
        strategy_id="sma_cross",
        strategy_version="1.0.0",
        parameters={"threshold": Decimal("0.01"), "slow": 20, "fast": 5},
    )
    assert cfg1.config_hash == cfg2.config_hash
    with pytest.raises(FrozenInstanceError):
        cfg1.strategy_version = "2.0.0"  # type: ignore[misc]
    with pytest.raises(TypeError):
        cfg1.parameters["fast"] = 9  # type: ignore[index]


def test_signal_and_target_position_validation_and_protocol_compatibility() -> None:
    t0 = _candle(0).close_time
    pos = TargetPosition(known_at=t0, weight=Decimal("0.5"))
    assert isinstance(pos, DomainTargetPositionProtocol)

    with pytest.raises(ValidationError, match=r"\[0, 1\]"):
        TargetPosition(known_at=t0, weight=Decimal("1.1"))
    with pytest.raises(ValidationError, match="LONG signal cannot have zero"):
        Signal(
            "sma_cross", "1.0.0", _BTC, _TF, t0,
            Decimal("0"), SignalSide.LONG, "invalid",
        )
    with pytest.raises(ValidationError, match="FLAT signal must have zero"):
        Signal(
            "sma_cross", "1.0.0", _BTC, _TF, t0,
            Decimal("0.5"), SignalSide.FLAT, "invalid",
        )
    with pytest.raises(ValidationError, match="exceed observation_as_of"):
        Signal(
            "sma_cross", "1.0.0", _BTC, _TF, t0 + timedelta(hours=1),
            Decimal("0"), SignalSide.FLAT, "invalid", observation_as_of=t0,
        )

    cfg = StrategyConfig("echo_close", "1.0.0", parameters={"min_close": Decimal("100")})
    strategy = _EchoCloseStrategy(cfg)
    assert isinstance(strategy, PureStrategy)

    c0 = _candle(0, "105")
    obs = Observation(market=_BTC, timeframe=_TF, as_of=c0.close_time, candles=(c0,))
    sig1 = strategy.evaluate(obs)
    sig2 = strategy.evaluate(obs)
    assert sig1 == sig2
    assert isinstance(sig1, DomainTargetPositionProtocol)
    assert sig1.weight == Decimal("1")
    assert sig1.to_target_position() == TargetPosition(known_at=c0.close_time, weight=Decimal("1"))

    class _LegacyAdapter:
        def generate(self, available_candles):
            return strategy.generate(available_candles)

    assert isinstance(_LegacyAdapter(), DomainStrategyProtocol)
    assert strategy.generate([c0]) == sig1
    assert strategy.generate([]) is None


def test_generate_from_candles_rejects_oversized_strategy_weight() -> None:
    class _OverWeightStrategy(_EchoCloseStrategy):
        def evaluate(self, observation: Observation) -> Signal:
            return Signal(
                strategy_id=self.config.strategy_id,
                strategy_version=self.config.strategy_version,
                market=observation.market,
                timeframe=observation.timeframe,
                known_at=observation.as_of,
                target_weight=Decimal("0.9"),
                side=SignalSide.LONG,
                reason="oversized",
                observation_as_of=observation.as_of,
            )

    cfg = StrategyConfig(
        "echo_close",
        "1.0.0",
        parameters={"min_close": Decimal("100")},
        max_weight=Decimal("0.5"),
    )
    strategy = _OverWeightStrategy(cfg)
    with pytest.raises(StrategyError, match="max_weight"):
        strategy.generate([_candle(0)])


def test_core_modules_have_no_forbidden_io_storage_gui_or_order_imports() -> None:
    core_dir = Path(__file__).resolve().parents[1] / "src" / "cryptoquanttrading" / "core"
    py_files = sorted(core_dir.rglob("*.py"))
    assert py_files, "expected core python modules to exist"

    violations: list[str] = []
    for file_path in py_files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in _FORBIDDEN_IMPORTS or alias.name.startswith(_FORBIDDEN_INTERNAL_PREFIXES):
                        violations.append(f"{file_path.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                root = node.module.split(".")[0]
                if root in _FORBIDDEN_IMPORTS or node.module.startswith(_FORBIDDEN_INTERNAL_PREFIXES):
                    violations.append(f"{file_path.name}: from {node.module}")
    assert violations == []
