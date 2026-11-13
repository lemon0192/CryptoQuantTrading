"""Injectable simulation and live wall clocks for causal bar advancement (P4-E)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

from cryptoquanttrading.domain.models import _utc_aware
from cryptoquanttrading.errors import SimulationError


@runtime_checkable
class MarketClock(Protocol):
    """Monotonic UTC clock shared by historical replay and forward paper execution."""

    @property
    def now(self) -> datetime: ...

    def ensure_reachable(self, timestamp: datetime) -> None: ...

    def advance_to(self, timestamp: datetime) -> datetime: ...


class SimulatedMarketClock:
    """Deterministic monotonic simulation clock driven by bar timestamps."""

    def __init__(self, initial_time: datetime) -> None:
        _utc_aware(initial_time, "initial_time")
        self._now = initial_time

    @property
    def now(self) -> datetime:
        return self._now

    def ensure_reachable(self, timestamp: datetime) -> None:
        _utc_aware(timestamp, "timestamp")
        if timestamp < self._now:
            raise SimulationError(
                "simulated market clock cannot move backward: "
                f"{timestamp.isoformat()} < {self._now.isoformat()}"
            )

    def advance_to(self, timestamp: datetime) -> datetime:
        self.ensure_reachable(timestamp)
        self._now = timestamp
        return self._now


class LiveMarketClock:
    """Wall-clock provider enforcing that events never run ahead of real time."""

    def __init__(
        self,
        *,
        clock_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._clock_fn = clock_fn
        initial = clock_fn()
        _utc_aware(initial, "clock_fn()")
        self._last_checked = initial

    @property
    def now(self) -> datetime:
        current = self._clock_fn()
        _utc_aware(current, "clock_fn()")
        if current < self._last_checked:
            raise SimulationError("live market clock moved backward")
        self._last_checked = current
        return current

    def ensure_reachable(self, timestamp: datetime) -> None:
        _utc_aware(timestamp, "timestamp")
        current = self.now
        if timestamp > current:
            raise SimulationError(
                "cannot process event ahead of live market clock: "
                f"{timestamp.isoformat()} > {current.isoformat()}"
            )

    def advance_to(self, timestamp: datetime) -> datetime:
        self.ensure_reachable(timestamp)
        return timestamp
