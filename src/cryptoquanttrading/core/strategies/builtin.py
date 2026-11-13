"""Built-in deterministic spot Long/Flat strategies (P3-C).

Every strategy is stateless and evaluates strictly on historical candles inside
the supplied immutable `Observation`. No I/O, network, GUI, or order calls exist.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from cryptoquanttrading.core.indicators import (
    GapPolicy,
    validate_indicator_candles,
)
from cryptoquanttrading.core.indicators.technical import (
    _compute_donchian_series,
    _compute_rsi_series,
    _rsi_from_avgs,
    _wilder_seed,
    _wilder_step,
)
from cryptoquanttrading.core.strategies.contracts import (
    Observation,
    Signal,
    SignalSide,
    StrategyConfig,
    TargetPosition,
    generate_from_candles,
)
from cryptoquanttrading.domain.models import AvailabilityMode, Candle
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")


def _resolve_observation_candles(
    observation: Observation,
    gap_policy: GapPolicy,
) -> tuple[Sequence[Candle], int]:
    """Return validated ascending candles and gap count, skipping O(N) re-scan when prevalidated."""
    pre_gaps = getattr(observation, "_prevalidated_gaps", None)
    if pre_gaps is not None:
        candles = observation.candles
        if pre_gaps > 0 and gap_policy is GapPolicy.REJECT:
            validate_indicator_candles(candles, gap_policy=gap_policy)
        return candles, pre_gaps
    return validate_indicator_candles(observation.candles, gap_policy=gap_policy)


@dataclass(slots=True)
class _DonchianReplayState:
    processed_len: int
    entry_max_dq: deque[tuple[int, Decimal]]
    exit_min_dq: deque[tuple[int, Decimal]]
    in_long: bool
    reason: str


@dataclass(slots=True)
class _RsiReplayState:
    processed_len: int
    prev_close: Decimal
    avg_gain: Decimal
    avg_loss: Decimal
    in_long: bool
    reason: str


def _donchian_transition(
    in_long: bool,
    close: Decimal,
    upper: Decimal,
    lower: Decimal,
) -> tuple[bool, str]:
    if not in_long and close > upper:
        return True, "donchian_upper_breakout"
    if in_long and close < lower:
        return False, "donchian_lower_exit"
    return (True, "hold_long_in_channel") if in_long else (False, "stay_flat_in_channel")


def _rsi_transition(
    in_long: bool,
    value: Decimal,
    oversold: Decimal,
    overbought: Decimal,
) -> tuple[bool, str]:
    if not in_long and value <= oversold:
        return True, "rsi_oversold_entry"
    if in_long and value >= overbought:
        return False, "rsi_overbought_exit"
    return (True, "rsi_hold_long") if in_long else (False, "rsi_hold_flat")


def _int_param(value: object, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValidationError(f"parameter '{name}' must be an integer >= {minimum}")
    return value


def _decimal_param(
    value: object, name: str, *, minimum: Decimal, maximum: Decimal
) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"parameter '{name}' must be a finite Decimal")
    if value < minimum or value > maximum:
        raise ValidationError(f"parameter '{name}' must be within [{minimum}, {maximum}]")
    return value


def _flat_signal(
    config: StrategyConfig,
    observation: Observation,
    *,
    reason: str,
    metadata: dict[str, object] | None = None,
) -> Signal:
    return Signal(
        strategy_id=config.strategy_id,
        strategy_version=config.strategy_version,
        market=observation.market,
        timeframe=observation.timeframe,
        known_at=observation.as_of,
        target_weight=_ZERO,
        side=SignalSide.FLAT,
        reason=reason,
        observation_as_of=observation.as_of,
        metadata=metadata or {},
    )


def _long_signal(
    config: StrategyConfig,
    observation: Observation,
    *,
    reason: str,
    metadata: dict[str, object] | None = None,
) -> Signal:
    return Signal(
        strategy_id=config.strategy_id,
        strategy_version=config.strategy_version,
        market=observation.market,
        timeframe=observation.timeframe,
        known_at=observation.as_of,
        target_weight=config.max_weight,
        side=SignalSide.LONG,
        reason=reason,
        observation_as_of=observation.as_of,
        metadata=metadata or {},
    )


class BuyAndHoldStrategy:
    """Baseline benchmark strategy: holds max spot weight whenever a bar is closed."""

    STRATEGY_ID = "buy_and_hold"
    STRATEGY_VERSION = "1.0.0"

    def __init__(
        self,
        *,
        max_weight: Decimal = _ONE,
        availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        gap_policy: GapPolicy = GapPolicy.REJECT,
    ) -> None:
        if not isinstance(gap_policy, GapPolicy):
            raise ValidationError("gap_policy must be a GapPolicy")
        self._gap_policy = gap_policy
        self._config = StrategyConfig(
            strategy_id=self.STRATEGY_ID,
            strategy_version=self.STRATEGY_VERSION,
            parameters={"gap_policy": gap_policy.value},
            availability_mode=availability_mode,
            max_weight=max_weight,
        )

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return 1

    def evaluate(self, observation: Observation) -> Signal:
        candles, gaps = _resolve_observation_candles(observation, self._gap_policy)
        if not candles:
            return _flat_signal(
                self._config,
                observation,
                reason="insufficient_warmup",
                metadata={"warmup_ready": False, "available_bars": 0, "required_bars": 1},
            )
        latest = candles[-1]
        return _long_signal(
            self._config,
            observation,
            reason="buy_and_hold",
            metadata={
                "warmup_ready": True,
                "close": latest.close,
                "gap_count": gaps,
            },
        )

    def generate(self, available_candles: Sequence[Candle]) -> TargetPosition | None:
        sig = generate_from_candles(self, available_candles)
        return sig.to_target_position() if sig is not None else None


class SmaCrossStrategy:
    """Trend-following Long/Flat strategy using fast vs slow close SMA."""

    STRATEGY_ID = "sma_cross"
    STRATEGY_VERSION = "1.0.0"

    def __init__(
        self,
        *,
        fast_period: int = 10,
        slow_period: int = 20,
        max_weight: Decimal = _ONE,
        availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        gap_policy: GapPolicy = GapPolicy.REJECT,
    ) -> None:
        fast = _int_param(fast_period, "fast_period")
        slow = _int_param(slow_period, "slow_period")
        if fast >= slow:
            raise ValidationError("fast_period must be strictly smaller than slow_period")
        if not isinstance(gap_policy, GapPolicy):
            raise ValidationError("gap_policy must be a GapPolicy")
        self._fast_period = fast
        self._slow_period = slow
        self._gap_policy = gap_policy
        self._config = StrategyConfig(
            strategy_id=self.STRATEGY_ID,
            strategy_version=self.STRATEGY_VERSION,
            parameters={
                "fast_period": fast,
                "slow_period": slow,
                "gap_policy": gap_policy.value,
            },
            availability_mode=availability_mode,
            max_weight=max_weight,
        )

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return self._slow_period

    def evaluate(self, observation: Observation) -> Signal:
        candles, gaps = _resolve_observation_candles(observation, self._gap_policy)
        if len(candles) < self._slow_period:
            return _flat_signal(
                self._config,
                observation,
                reason="insufficient_warmup",
                metadata={
                    "warmup_ready": False,
                    "available_bars": len(candles),
                    "required_bars": self._slow_period,
                },
            )
        fast = sum(
            (c.close for c in candles[-self._fast_period :]),
            start=_ZERO,
        ) / Decimal(self._fast_period)
        slow = sum(
            (c.close for c in candles[-self._slow_period :]),
            start=_ZERO,
        ) / Decimal(self._slow_period)
        meta: dict[str, object] = {
            "warmup_ready": True,
            "close": candles[-1].close,
            "fast_sma": fast,
            "slow_sma": slow,
            "gap_count": gaps,
        }
        if fast > slow:
            return _long_signal(
                self._config, observation, reason="fast_sma_above_slow_sma", metadata=meta
            )
        return _flat_signal(
            self._config, observation, reason="fast_sma_not_above_slow_sma", metadata=meta
        )

    def generate(self, available_candles: Sequence[Candle]) -> TargetPosition | None:
        sig = generate_from_candles(self, available_candles)
        return sig.to_target_position() if sig is not None else None


class DonchianBreakoutStrategy:
    """Turtle-style spot Long/Flat breakout on prior Donchian channels."""

    STRATEGY_ID = "donchian_breakout"
    STRATEGY_VERSION = "1.0.0"

    def __init__(
        self,
        *,
        entry_period: int = 20,
        exit_period: int = 10,
        max_weight: Decimal = _ONE,
        availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        gap_policy: GapPolicy = GapPolicy.REJECT,
    ) -> None:
        entry = _int_param(entry_period, "entry_period")
        exit_p = _int_param(exit_period, "exit_period")
        if not isinstance(gap_policy, GapPolicy):
            raise ValidationError("gap_policy must be a GapPolicy")
        self._entry_period = entry
        self._exit_period = exit_p
        self._gap_policy = gap_policy
        self._config = StrategyConfig(
            strategy_id=self.STRATEGY_ID,
            strategy_version=self.STRATEGY_VERSION,
            parameters={
                "entry_period": entry,
                "exit_period": exit_p,
                "gap_policy": gap_policy.value,
            },
            availability_mode=availability_mode,
            max_weight=max_weight,
        )

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return max(self._entry_period, self._exit_period) + 1

    def evaluate(self, observation: Observation) -> Signal:
        candles, gaps = _resolve_observation_candles(observation, self._gap_policy)
        required = self.required_warmup_bars
        total = len(candles)
        if total < required:
            return _flat_signal(
                self._config,
                observation,
                reason="insufficient_warmup",
                metadata={
                    "warmup_ready": False,
                    "available_bars": total,
                    "required_bars": required,
                },
            )

        cache = getattr(observation, "_session_cache", None)
        cache_key = ("donchian", self._entry_period, self._exit_period, self._gap_policy)
        state = cache.get(cache_key) if cache is not None else None

        if isinstance(state, _DonchianReplayState) and total == state.processed_len + 1:
            idx = total - 1
            prev_idx = idx - 1
            prev_c = candles[prev_idx]
            h = prev_c.high
            entry_dq = state.entry_max_dq
            while entry_dq and entry_dq[-1][1] <= h:
                entry_dq.pop()
            entry_dq.append((prev_idx, h))
            if entry_dq[0][0] < idx - self._entry_period:
                entry_dq.popleft()

            lo = prev_c.low
            exit_dq = state.exit_min_dq
            while exit_dq and exit_dq[-1][1] >= lo:
                exit_dq.pop()
            exit_dq.append((prev_idx, lo))
            if exit_dq[0][0] < idx - self._exit_period:
                exit_dq.popleft()

            latest_upper = entry_dq[0][1]
            latest_lower = exit_dq[0][1]
            in_long, reason = _donchian_transition(
                state.in_long, candles[idx].close, latest_upper, latest_lower
            )
            state.processed_len = total
            state.in_long = in_long
            state.reason = reason
        else:
            entry_channels = _compute_donchian_series(candles, self._entry_period, include_current=False)
            exit_channels = _compute_donchian_series(candles, self._exit_period, include_current=False)
            in_long = False
            reason = "no_breakout"
            for idx, candle in enumerate(candles):
                e_chan = entry_channels[idx]
                x_chan = exit_channels[idx]
                if e_chan is None or x_chan is None:
                    continue
                in_long, reason = _donchian_transition(
                    in_long, candle.close, e_chan.upper, x_chan.lower
                )

            latest_entry = entry_channels[-1]
            latest_exit = exit_channels[-1]
            assert latest_entry is not None and latest_exit is not None
            latest_upper = latest_entry.upper
            latest_lower = latest_exit.lower

            if cache is not None:
                entry_dq = deque()
                for j in range(max(0, total - 1 - self._entry_period), total - 1):
                    hj = candles[j].high
                    while entry_dq and entry_dq[-1][1] <= hj:
                        entry_dq.pop()
                    entry_dq.append((j, hj))
                exit_dq = deque()
                for j in range(max(0, total - 1 - self._exit_period), total - 1):
                    loj = candles[j].low
                    while exit_dq and exit_dq[-1][1] >= loj:
                        exit_dq.pop()
                    exit_dq.append((j, loj))
                cache[cache_key] = _DonchianReplayState(
                    processed_len=total,
                    entry_max_dq=entry_dq,
                    exit_min_dq=exit_dq,
                    in_long=in_long,
                    reason=reason,
                )

        meta: dict[str, object] = {
            "warmup_ready": True,
            "close": candles[-1].close,
            "entry_upper": latest_upper,
            "exit_lower": latest_lower,
            "gap_count": gaps,
        }
        if in_long:
            return _long_signal(self._config, observation, reason=reason, metadata=meta)
        return _flat_signal(self._config, observation, reason=reason, metadata=meta)

    def generate(self, available_candles: Sequence[Candle]) -> TargetPosition | None:
        sig = generate_from_candles(self, available_candles)
        return sig.to_target_position() if sig is not None else None


class RsiMeanReversionStrategy:
    """Spot Long/Flat Wilder RSI mean reversion with causal hysteresis."""

    STRATEGY_ID = "rsi_mean_reversion"
    STRATEGY_VERSION = "1.0.0"

    def __init__(
        self,
        *,
        period: int = 14,
        oversold: Decimal = Decimal("30"),
        overbought: Decimal = Decimal("70"),
        max_weight: Decimal = _ONE,
        availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION,
        gap_policy: GapPolicy = GapPolicy.REJECT,
    ) -> None:
        p = _int_param(period, "period")
        low = _decimal_param(oversold, "oversold", minimum=_ZERO, maximum=_HUNDRED)
        high = _decimal_param(overbought, "overbought", minimum=_ZERO, maximum=_HUNDRED)
        if low >= high:
            raise ValidationError("oversold must be strictly below overbought")
        if not isinstance(gap_policy, GapPolicy):
            raise ValidationError("gap_policy must be a GapPolicy")
        self._period = p
        self._oversold = low
        self._overbought = high
        self._gap_policy = gap_policy
        self._config = StrategyConfig(
            strategy_id=self.STRATEGY_ID,
            strategy_version=self.STRATEGY_VERSION,
            parameters={
                "period": p,
                "oversold": low,
                "overbought": high,
                "gap_policy": gap_policy.value,
            },
            availability_mode=availability_mode,
            max_weight=max_weight,
        )

    @property
    def config(self) -> StrategyConfig:
        return self._config

    @property
    def required_warmup_bars(self) -> int:
        return self._period + 1

    def evaluate(self, observation: Observation) -> Signal:
        candles, gaps = _resolve_observation_candles(observation, self._gap_policy)
        required = self.required_warmup_bars
        total = len(candles)
        if total < required:
            return _flat_signal(
                self._config,
                observation,
                reason="insufficient_warmup",
                metadata={
                    "warmup_ready": False,
                    "available_bars": total,
                    "required_bars": required,
                },
            )

        cache = getattr(observation, "_session_cache", None)
        cache_key = ("rsi", self._period, self._oversold, self._overbought, self._gap_policy)
        state = cache.get(cache_key) if cache is not None else None

        if isinstance(state, _RsiReplayState) and total == state.processed_len + 1:
            n = self._period
            cur_close = candles[-1].close
            delta = cur_close - state.prev_close
            avg_gain, avg_loss = _wilder_step(
                state.avg_gain,
                state.avg_loss,
                delta,
                Decimal(n),
                Decimal(n - 1),
            )
            latest_rsi = _rsi_from_avgs(avg_gain, avg_loss)
            in_long, reason = _rsi_transition(
                state.in_long, latest_rsi, self._oversold, self._overbought
            )
            state.processed_len = total
            state.prev_close = cur_close
            state.avg_gain = avg_gain
            state.avg_loss = avg_loss
            state.in_long = in_long
            state.reason = reason
        elif cache is not None:
            n = self._period
            n_dec = Decimal(n)
            n_minus_1 = Decimal(n - 1)
            avg_gain, avg_loss = _wilder_seed(candles, n)
            latest_rsi = _rsi_from_avgs(avg_gain, avg_loss)
            in_long, reason = _rsi_transition(False, latest_rsi, self._oversold, self._overbought)
            for idx in range(n + 1, total):
                delta = candles[idx].close - candles[idx - 1].close
                avg_gain, avg_loss = _wilder_step(avg_gain, avg_loss, delta, n_dec, n_minus_1)
                latest_rsi = _rsi_from_avgs(avg_gain, avg_loss)
                in_long, reason = _rsi_transition(
                    in_long, latest_rsi, self._oversold, self._overbought
                )
            cache[cache_key] = _RsiReplayState(
                processed_len=total,
                prev_close=candles[-1].close,
                avg_gain=avg_gain,
                avg_loss=avg_loss,
                in_long=in_long,
                reason=reason,
            )
        else:
            rsis = _compute_rsi_series(candles, self._period)
            in_long = False
            reason = "neutral_wait"
            for value in rsis:
                if value is None:
                    continue
                in_long, reason = _rsi_transition(in_long, value, self._oversold, self._overbought)
            latest_rsi = rsis[-1]
            assert latest_rsi is not None

        meta: dict[str, object] = {
            "warmup_ready": True,
            "close": candles[-1].close,
            "rsi": latest_rsi,
            "oversold": self._oversold,
            "overbought": self._overbought,
            "gap_count": gaps,
        }
        if in_long:
            return _long_signal(self._config, observation, reason=reason, metadata=meta)
        return _flat_signal(self._config, observation, reason=reason, metadata=meta)

    def generate(self, available_candles: Sequence[Candle]) -> TargetPosition | None:
        sig = generate_from_candles(self, available_candles)
        return sig.to_target_position() if sig is not None else None
