"""Point-in-time ReplayClock and anti-lookahead ObservationGate (P7-A)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from cryptoquanttrading.core.backtest.clock import MarketClock
from cryptoquanttrading.core.indicators import GapPolicy, sma
from cryptoquanttrading.core.research.evidence import EvidenceLedger, EvidenceRecord
from cryptoquanttrading.core.strategies import Observation
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Market,
    Timeframe,
    _utc_aware,
    effective_available_at,
)
from cryptoquanttrading.errors import SimulationError, ValidationError


def _parse_iso_if_datetime(raw: object) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str) and "T" in raw and len(raw) >= 19:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is not None:
            return dt
    return None


class ReplayClock(MarketClock):
    """Monotonic replay clock strictly gating chronological step disclosure."""

    def __init__(self, initial_time: datetime, *, total_steps: int = 0) -> None:
        _utc_aware(initial_time, "initial_time")
        if total_steps < 0:
            raise ValidationError("total_steps cannot be negative")
        self._now = initial_time
        self._step_index = -1
        self._total_steps = total_steps

    @property
    def now(self) -> datetime:
        return self._now

    @property
    def step_index(self) -> int:
        return self._step_index

    @property
    def total_steps(self) -> int:
        return self._total_steps

    def ensure_reachable(self, timestamp: datetime) -> None:
        _utc_aware(timestamp, "timestamp")
        if timestamp < self._now:
            raise SimulationError(
                f"replay clock cannot move backward: {timestamp.isoformat()} < {self._now.isoformat()}"
            )

    def advance_to(self, timestamp: datetime) -> datetime:
        self.ensure_reachable(timestamp)
        self._now = timestamp
        return self._now

    def advance_step(self, next_index: int, timestamp: datetime) -> datetime:
        if next_index != self._step_index + 1:
            raise SimulationError(
                f"replay step must advance sequentially from {self._step_index} to "
                f"{self._step_index + 1} (got {next_index})"
            )
        self.advance_to(timestamp)
        self._step_index = next_index
        return self._now


@dataclass(frozen=True, slots=True)
class GateStepView:
    """Strictly causal view exposed to strategies, AI, cache, and UI at `as_of`."""

    step_index: int
    as_of: datetime
    latest_bar: Candle
    observation: Observation
    admissible_evidence: tuple[EvidenceRecord, ...]
    excluded_evidence_count: int
    remaining_steps: int

    def ui_safe_summary(self) -> dict[str, object]:
        """Serialize strictly revealed state with zero future price/candle/evidence leakage."""
        return {
            "step_index": self.step_index,
            "as_of": self.as_of.isoformat(),
            "symbol": self.observation.market.symbol,
            "timeframe": self.observation.timeframe.value,
            "visible_candle_count": len(self.observation.candles),
            "latest_close": str(self.latest_bar.close),
            "latest_close_time": self.latest_bar.close_time.isoformat(),
            "visible_evidence_ids": [rec.evidence_id for rec in self.admissible_evidence],
            "excluded_evidence_count": self.excluded_evidence_count,
            "remaining_steps": self.remaining_steps,
        }


class ObservationGate:
    """Anti-lookahead barrier isolating future candles, evidence, and caches from past queries."""

    def __init__(
        self,
        candles: Sequence[Candle],
        *,
        market: Market,
        timeframe: Timeframe,
        evidence_ledger: EvidenceLedger | None = None,
        availability_mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
        observed_at_by_open_time: Mapping[datetime, datetime] | None = None,
        snapshot_id: str | None = None,
        initial_clock: datetime | None = None,
    ) -> None:
        ordered = tuple(sorted(candles, key=lambda c: c.open_time))
        if not ordered:
            raise ValidationError("ObservationGate requires at least one candle")
        for idx, c in enumerate(ordered):
            if c.market != market or c.timeframe != timeframe:
                raise ValidationError("candle market/timeframe mismatches ObservationGate")
            if idx > 0 and c.open_time <= ordered[idx - 1].open_time:
                raise ValidationError("candles must have strictly unique ascending open_time")

        if observed_at_by_open_time is not None:
            clean_obs: dict[datetime, datetime] = {}
            for k, v in observed_at_by_open_time.items():
                _utc_aware(k, "observed_map key")
                _utc_aware(v, "observed_map value")
                clean_obs[k] = v
        else:
            clean_obs = {}

        self._market = market
        self._timeframe = timeframe
        self._hidden_candles = ordered
        self._evidence_ledger = evidence_ledger if evidence_ledger is not None else EvidenceLedger()
        self._mode = availability_mode
        self._observed_map = clean_obs
        self._snapshot_id = snapshot_id

        start_time = initial_clock if initial_clock is not None else ordered[0].open_time
        self._clock = ReplayClock(start_time, total_steps=len(ordered))
        self._observation_cache: dict[tuple[datetime, str], Observation] = {}
        self._indicator_cache: dict[tuple[str, int, datetime, str], Decimal | None] = {}

    @property
    def clock(self) -> ReplayClock:
        return self._clock

    @property
    def market(self) -> Market:
        return self._market

    @property
    def timeframe(self) -> Timeframe:
        return self._timeframe

    @property
    def has_next(self) -> bool:
        return (self._clock.step_index + 1) < len(self._hidden_candles)

    def _effective_release_time(self, candle: Candle) -> datetime:
        obs_t = self._observed_map.get(candle.open_time)
        avail = effective_available_at(candle, mode=self._mode, observed_at=obs_t)
        return max(avail, candle.close_time) if avail is not None else candle.close_time

    def _check_query_as_of(self, as_of: datetime | None) -> datetime:
        target = self._clock.now if as_of is None else as_of
        _utc_aware(target, "as_of")
        if target > self._clock.now:
            raise SimulationError(
                f"ObservationGate blocked future query {target.isoformat()} > "
                f"ReplayClock.now {self._clock.now.isoformat()}"
            )
        return target

    def visible_candles(self, as_of: datetime | None = None) -> tuple[Candle, ...]:
        """Return only candles whose point-in-time availability is <= `as_of`."""
        target = self._check_query_as_of(as_of)
        revealed: list[Candle] = []
        for c in self._hidden_candles:
            obs_t = self._observed_map.get(c.open_time)
            avail = effective_available_at(c, mode=self._mode, observed_at=obs_t)
            if avail is not None and avail <= target and c.close_time <= target:
                revealed.append(c)
        return tuple(revealed)

    def visible_evidence(self, as_of: datetime | None = None) -> tuple[EvidenceRecord, ...]:
        """Return strictly admissible evidence <= `as_of`."""
        target = self._check_query_as_of(as_of)
        return self._evidence_ledger.admissible_for(target, mode=self._mode)

    def observation(self, as_of: datetime | None = None) -> Observation:
        """Return strictly point-in-time Observation isolated in an `as_of`-keyed cache."""
        target = self._check_query_as_of(as_of)
        key = (target, self._mode.value)
        cached = self._observation_cache.get(key)
        if cached is not None:
            return cached
        obs = Observation.slice_available(
            market=self._market,
            timeframe=self._timeframe,
            as_of=target,
            candles=self.visible_candles(target),
            availability_mode=self._mode,
            observed_at_by_open_time=self._observed_map,
            snapshot_id=self._snapshot_id,
        )
        self._observation_cache[key] = obs
        return obs

    def cached_sma(self, period: int, *, as_of: datetime | None = None) -> Decimal | None:
        """Compute & cache SMA strictly keyed by `(period, as_of, mode)` with zero bleed."""
        target = self._check_query_as_of(as_of)
        cache_key = ("sma", period, target, self._mode.value)
        if cache_key in self._indicator_cache:
            return self._indicator_cache[cache_key]
        obs = self.observation(target)
        if len(obs.candles) < period:
            val: Decimal | None = None
        else:
            val, _status = sma(
                obs.candles,
                period=period,
                gap_policy=GapPolicy.REJECT,
            )
        self._indicator_cache[cache_key] = val
        return val

    def advance_next(self) -> GateStepView:
        """Advance ReplayClock by one closed bar and return strictly causal view."""
        next_idx = self._clock.step_index + 1
        if next_idx >= len(self._hidden_candles):
            raise SimulationError("ObservationGate has reached the end of replay dataset")
        next_bar = self._hidden_candles[next_idx]
        eval_ts = self._effective_release_time(next_bar)
        self._clock.advance_step(next_idx, eval_ts)

        obs = self.observation(eval_ts)
        admissible = self.visible_evidence(eval_ts)
        excluded = self._evidence_ledger.excluded_for(eval_ts, mode=self._mode)
        view = GateStepView(
            step_index=next_idx,
            as_of=eval_ts,
            latest_bar=next_bar,
            observation=obs,
            admissible_evidence=admissible,
            excluded_evidence_count=len(excluded),
            remaining_steps=len(self._hidden_candles) - next_idx - 1,
        )
        self.assert_no_future_leak(view.ui_safe_summary(), as_of=eval_ts)
        return view

    @staticmethod
    def assert_no_future_leak(payload: object, *, as_of: datetime) -> None:
        """Verify recursively that no serialized field/timestamp postdates `as_of`."""
        _utc_aware(as_of, "as_of")

        def _walk(node: object, path: str) -> None:
            dt = _parse_iso_if_datetime(node)
            if dt is not None:
                if dt > as_of:
                    raise SimulationError(
                        f"future timestamp leak at {path}: {dt.isoformat()} > {as_of.isoformat()}"
                    )
                return
            if isinstance(node, Mapping):
                for k, v in node.items():
                    _walk(v, f"{path}.{k}")
            elif isinstance(node, (list, tuple)):
                for idx, item in enumerate(node):
                    _walk(item, f"{path}[{idx}]")

        _walk(payload, "root")
