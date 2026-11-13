"""Pure Decimal technical indicators with explicit warmup and gap policies (P3-B)."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import DataIntegrityError, ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_FIFTY = Decimal("50")
_HUNDRED = Decimal("100")


class GapPolicy(StrEnum):
    REJECT = "reject"
    ALLOW_GAPS = "allow_gaps"


@dataclass(frozen=True, slots=True)
class DonchianChannel:
    """Donchian high/mid/low band computed strictly from historical candles."""

    upper: Decimal
    middle: Decimal
    lower: Decimal


@dataclass(frozen=True, slots=True)
class IndicatorStatus:
    """Explainability metadata for warmup and gap checks without masking N/A as 0."""

    required_bars: int
    available_bars: int
    ready: bool
    gap_count: int
    reason: str | None


def _validate_period(period: int, *, name: str = "period") -> int:
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValidationError(f"{name} must be an integer >= 1")
    return period


def validate_indicator_candles(
    candles: Sequence[Candle],
    *,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[tuple[Candle, ...], int]:
    """Validate ascending order, matching market/timeframe, and bar contiguity."""
    if not isinstance(gap_policy, GapPolicy):
        raise ValidationError("gap_policy must be a GapPolicy")
    ordered = tuple(candles)
    if not ordered:
        return (), 0

    first = ordered[0]
    gap_count = 0
    for idx, candle in enumerate(ordered):
        if not isinstance(candle, Candle):
            raise ValidationError("indicator input must contain Candle instances")
        if candle.market != first.market or candle.timeframe != first.timeframe:
            raise DataIntegrityError("indicator candles must share the same market and timeframe")
        if idx > 0:
            prev = ordered[idx - 1]
            if candle.open_time <= prev.open_time:
                raise DataIntegrityError("indicator candles must be strictly ascending by open_time")
            expected_next = prev.open_time + prev.timeframe.duration
            if candle.open_time != expected_next:
                gap_count += 1
                if gap_policy is GapPolicy.REJECT:
                    raise DataIntegrityError(
                        "missing candle gap detected at "
                        f"{expected_next.isoformat()} -> {candle.open_time.isoformat()}"
                    )
    return ordered, gap_count


def _status(required: int, available: int, gap_count: int) -> IndicatorStatus:
    ready = available >= required
    reason = None if ready else f"insufficient_warmup:{available}<{required}"
    return IndicatorStatus(
        required_bars=required,
        available_bars=available,
        ready=ready,
        gap_count=gap_count,
        reason=reason,
    )


def sma_series(
    candles: Sequence[Candle],
    period: int,
    *,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[Decimal | None, ...]:
    """Simple moving average of closes; returns None before `period` warmup bars."""
    n = _validate_period(period)
    ordered, _ = validate_indicator_candles(candles, gap_policy=gap_policy)
    if not ordered:
        return ()

    n_dec = Decimal(n)
    closes = [c.close for c in ordered]
    out: list[Decimal | None] = []
    rolling_sum = _ZERO
    for idx, close in enumerate(closes):
        rolling_sum += close
        if idx >= n:
            rolling_sum -= closes[idx - n]
        if idx < n - 1:
            out.append(None)
        else:
            out.append(rolling_sum / n_dec)
    return tuple(out)


def sma(
    candles: Sequence[Candle],
    period: int,
    *,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[Decimal | None, IndicatorStatus]:
    """Latest SMA value and warmup/gap status."""
    n = _validate_period(period)
    ordered, gaps = validate_indicator_candles(candles, gap_policy=gap_policy)
    status = _status(n, len(ordered), gaps)
    if not status.ready:
        return None, status
    window = ordered[-n:]
    return sum((c.close for c in window), start=_ZERO) / Decimal(n), status


def _compute_donchian_series(
    ordered: Sequence[Candle],
    n: int,
    *,
    include_current: bool,
) -> tuple[DonchianChannel | None, ...]:
    """Compute O(N) Donchian bands on pre-validated ascending candles via monotonic deques."""
    total = len(ordered)
    if total == 0:
        return ()

    out: list[DonchianChannel | None] = []
    max_dq: deque[tuple[int, Decimal]] = deque()
    min_dq: deque[tuple[int, Decimal]] = deque()

    if include_current:
        for idx, c in enumerate(ordered):
            h = c.high
            while max_dq and max_dq[-1][1] <= h:
                max_dq.pop()
            max_dq.append((idx, h))
            if max_dq[0][0] <= idx - n:
                max_dq.popleft()

            lo = c.low
            while min_dq and min_dq[-1][1] >= lo:
                min_dq.pop()
            min_dq.append((idx, lo))
            if min_dq[0][0] <= idx - n:
                min_dq.popleft()

            if idx < n - 1:
                out.append(None)
            else:
                upper = max_dq[0][1]
                lower = min_dq[0][1]
                out.append(DonchianChannel(upper=upper, middle=(upper + lower) / _TWO, lower=lower))
        return tuple(out)

    # Prior window [idx - n, idx - 1]: push bar (idx - 1) before emitting idx.
    out.append(None)
    for idx in range(1, total):
        prev_idx = idx - 1
        prev_c = ordered[prev_idx]
        h = prev_c.high
        while max_dq and max_dq[-1][1] <= h:
            max_dq.pop()
        max_dq.append((prev_idx, h))
        if max_dq[0][0] < idx - n:
            max_dq.popleft()

        lo = prev_c.low
        while min_dq and min_dq[-1][1] >= lo:
            min_dq.pop()
        min_dq.append((prev_idx, lo))
        if min_dq[0][0] < idx - n:
            min_dq.popleft()

        if idx < n:
            out.append(None)
        else:
            upper = max_dq[0][1]
            lower = min_dq[0][1]
            out.append(DonchianChannel(upper=upper, middle=(upper + lower) / _TWO, lower=lower))
    return tuple(out)


def donchian_series(
    candles: Sequence[Candle],
    period: int,
    *,
    include_current: bool = True,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[DonchianChannel | None, ...]:
    """Donchian high/low/middle bands; exclude current bar when testing breakouts."""
    n = _validate_period(period)
    ordered, _ = validate_indicator_candles(candles, gap_policy=gap_policy)
    return _compute_donchian_series(ordered, n, include_current=include_current)


def donchian(
    candles: Sequence[Candle],
    period: int,
    *,
    include_current: bool = True,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[DonchianChannel | None, IndicatorStatus]:
    """Latest Donchian band and warmup/gap status."""
    n = _validate_period(period)
    ordered, gaps = validate_indicator_candles(candles, gap_policy=gap_policy)
    required = n if include_current else n + 1
    status = _status(required, len(ordered), gaps)
    if not status.ready:
        return None, status
    window = ordered[-n:] if include_current else ordered[-n - 1 : -1]
    upper = max(c.high for c in window)
    lower = min(c.low for c in window)
    return DonchianChannel(upper=upper, middle=(upper + lower) / _TWO, lower=lower), status


def _rsi_from_avgs(avg_gain: Decimal, avg_loss: Decimal) -> Decimal:
    if avg_gain == _ZERO and avg_loss == _ZERO:
        return _FIFTY
    if avg_loss == _ZERO:
        return _HUNDRED
    if avg_gain == _ZERO:
        return _ZERO
    rs = avg_gain / avg_loss
    return _HUNDRED - (_HUNDRED / (_ONE + rs))


def _wilder_seed(ordered: Sequence[Candle], n: int) -> tuple[Decimal, Decimal]:
    """Compute initial Wilder average gain/loss over bars [1 .. n]."""
    n_dec = Decimal(n)
    gains_sum = _ZERO
    losses_sum = _ZERO
    for idx in range(1, n + 1):
        delta = ordered[idx].close - ordered[idx - 1].close
        if delta > _ZERO:
            gains_sum += delta
        elif delta < _ZERO:
            losses_sum += -delta
    return gains_sum / n_dec, losses_sum / n_dec


def _wilder_step(
    avg_gain: Decimal,
    avg_loss: Decimal,
    delta: Decimal,
    n_dec: Decimal,
    n_minus_1: Decimal,
) -> tuple[Decimal, Decimal]:
    """Advance Wilder smoothed averages by one bar."""
    gain = delta if delta > _ZERO else _ZERO
    loss = -delta if delta < _ZERO else _ZERO
    return (
        (avg_gain * n_minus_1 + gain) / n_dec,
        (avg_loss * n_minus_1 + loss) / n_dec,
    )


def _compute_rsi_series(
    ordered: Sequence[Candle],
    n: int,
) -> tuple[Decimal | None, ...]:
    """Compute Wilder RSI series on pre-validated ascending candles."""
    if not ordered:
        return ()
    if len(ordered) <= n:
        return tuple([None] * len(ordered))

    out: list[Decimal | None] = [None] * n
    n_dec = Decimal(n)
    n_minus_1 = Decimal(n - 1)
    avg_gain, avg_loss = _wilder_seed(ordered, n)
    out.append(_rsi_from_avgs(avg_gain, avg_loss))

    for idx in range(n + 1, len(ordered)):
        delta = ordered[idx].close - ordered[idx - 1].close
        avg_gain, avg_loss = _wilder_step(avg_gain, avg_loss, delta, n_dec, n_minus_1)
        out.append(_rsi_from_avgs(avg_gain, avg_loss))

    return tuple(out)


def _compute_latest_rsi(ordered: Sequence[Candle], n: int) -> Decimal:
    """Single-pass Wilder RSI computing only the latest value without tuple allocation."""
    n_dec = Decimal(n)
    n_minus_1 = Decimal(n - 1)
    avg_gain, avg_loss = _wilder_seed(ordered, n)
    for idx in range(n + 1, len(ordered)):
        delta = ordered[idx].close - ordered[idx - 1].close
        avg_gain, avg_loss = _wilder_step(avg_gain, avg_loss, delta, n_dec, n_minus_1)
    return _rsi_from_avgs(avg_gain, avg_loss)


def rsi_series(
    candles: Sequence[Candle],
    period: int = 14,
    *,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[Decimal | None, ...]:
    """Wilder's smoothed RSI series; requires `period + 1` bars for the first value."""
    n = _validate_period(period)
    ordered, _ = validate_indicator_candles(candles, gap_policy=gap_policy)
    return _compute_rsi_series(ordered, n)


def rsi(
    candles: Sequence[Candle],
    period: int = 14,
    *,
    gap_policy: GapPolicy = GapPolicy.REJECT,
) -> tuple[Decimal | None, IndicatorStatus]:
    """Latest Wilder RSI value and warmup/gap status."""
    n = _validate_period(period)
    ordered, gaps = validate_indicator_candles(candles, gap_policy=gap_policy)
    status = _status(n + 1, len(ordered), gaps)
    if not status.ready:
        return None, status
    return _compute_latest_rsi(ordered, n), status
