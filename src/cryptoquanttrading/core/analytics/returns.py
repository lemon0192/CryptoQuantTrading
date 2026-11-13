"""Cumulative/annualized return, drawdown series, MDD, and recovery duration analytics (P5-A)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol, runtime_checkable

from cryptoquanttrading.core.analytics.common import (
    MetricValue,
    decimal_pow,
    validate_finite_decimal,
)
from cryptoquanttrading.core.backtest.engine import BacktestResult
from cryptoquanttrading.domain.models import _utc_aware
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_DEFAULT_ANNUAL_DAYS = Decimal("365")
_SECONDS_PER_DAY = Decimal("86400")


@runtime_checkable
class EquityObservation(Protocol):
    """Minimal point-in-time equity reading protocol (compatible with EquityPoint)."""

    @property
    def timestamp(self) -> datetime: ...

    @property
    def equity(self) -> Decimal: ...


@dataclass(frozen=True, slots=True)
class ReturnMetrics:
    """Cumulative and annualized portfolio return metrics with explicit time span metadata."""

    initial_equity: Decimal
    final_equity: Decimal
    total_pnl: Decimal
    cumulative_return: Decimal
    annualized_return: MetricValue
    observation_count: int
    period_start: datetime
    period_end: datetime
    elapsed: timedelta
    annualization_days_per_year: Decimal
    annualization_basis: str

    def as_dict(self) -> dict[str, object]:
        return {
            "initial_equity": str(self.initial_equity),
            "final_equity": str(self.final_equity),
            "total_pnl": str(self.total_pnl),
            "cumulative_return": str(self.cumulative_return),
            "annualized_return": self.annualized_return.as_dict(),
            "observation_count": self.observation_count,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "elapsed_seconds": int(self.elapsed.total_seconds()),
            "annualization_days_per_year": str(self.annualization_days_per_year),
            "annualization_basis": self.annualization_basis,
        }


@dataclass(frozen=True, slots=True)
class DrawdownPoint:
    """Single point on the underwater drawdown curve (`drawdown >= 0` as a ratio)."""

    timestamp: datetime
    equity: Decimal
    peak_equity: Decimal
    drawdown: Decimal
    underwater: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "equity": str(self.equity),
            "peak_equity": str(self.peak_equity),
            "drawdown": str(self.drawdown),
            "underwater": self.underwater,
        }


@dataclass(frozen=True, slots=True)
class DrawdownEpisode:
    """Peak-to-trough-to-recovery episode derived deterministically from equity history."""

    peak_at: datetime
    peak_equity: Decimal
    trough_at: datetime
    trough_equity: Decimal
    max_drawdown: Decimal
    recovered_at: datetime | None
    recovered: bool
    peak_to_trough_bars: int
    peak_to_recovery: timedelta | None
    trough_to_recovery: timedelta | None
    peak_to_recovery_bars: int | None
    trough_to_recovery_bars: int | None
    elapsed_to_end: timedelta
    elapsed_bars: int

    def as_dict(self) -> dict[str, object]:
        return {
            "peak_at": self.peak_at.isoformat(),
            "peak_equity": str(self.peak_equity),
            "trough_at": self.trough_at.isoformat(),
            "trough_equity": str(self.trough_equity),
            "max_drawdown": str(self.max_drawdown),
            "recovered": self.recovered,
            "recovered_at": self.recovered_at.isoformat() if self.recovered_at else None,
            "peak_to_trough_bars": self.peak_to_trough_bars,
            "peak_to_recovery_seconds": (
                int(self.peak_to_recovery.total_seconds())
                if self.peak_to_recovery is not None
                else None
            ),
            "trough_to_recovery_seconds": (
                int(self.trough_to_recovery.total_seconds())
                if self.trough_to_recovery is not None
                else None
            ),
            "peak_to_recovery_bars": self.peak_to_recovery_bars,
            "trough_to_recovery_bars": self.trough_to_recovery_bars,
            "elapsed_to_end_seconds": int(self.elapsed_to_end.total_seconds()),
            "elapsed_bars": self.elapsed_bars,
        }


@dataclass(frozen=True, slots=True)
class DrawdownSummary:
    """Complete drawdown and recovery diagnostics across an equity curve."""

    max_drawdown: Decimal
    max_drawdown_episode: DrawdownEpisode | None
    episodes: tuple[DrawdownEpisode, ...]
    longest_recovery_duration: timedelta | None
    longest_recovery_bars: int | None
    longest_trough_to_recovery_duration: timedelta | None
    longest_trough_to_recovery_bars: int | None
    longest_recovery_reason: str | None
    still_underwater: bool
    active_drawdown: Decimal
    active_drawdown_duration: timedelta | None
    active_drawdown_bars: int
    series: tuple[DrawdownPoint, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "max_drawdown": str(self.max_drawdown),
            "max_drawdown_episode": (
                self.max_drawdown_episode.as_dict()
                if self.max_drawdown_episode is not None
                else None
            ),
            "episode_count": len(self.episodes),
            "longest_recovery_seconds": (
                int(self.longest_recovery_duration.total_seconds())
                if self.longest_recovery_duration is not None
                else None
            ),
            "longest_recovery_bars": self.longest_recovery_bars,
            "longest_trough_to_recovery_seconds": (
                int(self.longest_trough_to_recovery_duration.total_seconds())
                if self.longest_trough_to_recovery_duration is not None
                else None
            ),
            "longest_trough_to_recovery_bars": self.longest_trough_to_recovery_bars,
            "longest_recovery_reason": self.longest_recovery_reason,
            "still_underwater": self.still_underwater,
            "active_drawdown": str(self.active_drawdown),
            "active_drawdown_seconds": (
                int(self.active_drawdown_duration.total_seconds())
                if self.active_drawdown_duration is not None
                else None
            ),
            "active_drawdown_bars": self.active_drawdown_bars,
        }


def _validate_equity_series(
    equity_curve: Sequence[EquityObservation],
) -> tuple[EquityObservation, ...]:
    pts = tuple(equity_curve)
    if not pts:
        raise ValidationError("equity_curve must contain at least one observation")
    prev_ts: datetime | None = None
    for idx, pt in enumerate(pts):
        _utc_aware(pt.timestamp, f"equity_curve[{idx}].timestamp")
        eq = validate_finite_decimal(pt.equity, f"equity_curve[{idx}].equity")
        if eq < _ZERO:
            raise ValidationError(f"equity_curve[{idx}].equity cannot be negative in spot model")
        if prev_ts is not None and pt.timestamp <= prev_ts:
            raise ValidationError("equity_curve timestamps must be strictly ascending")
        prev_ts = pt.timestamp
    return pts


def compute_return_metrics(
    equity_curve: Sequence[EquityObservation],
    *,
    initial_equity: Decimal | None = None,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    annual_days: Decimal = _DEFAULT_ANNUAL_DAYS,
    annualization_basis: str = "crypto_24x7_365d",
) -> ReturnMetrics:
    """Compute cumulative return and annualized CAGR honestly (`N/A` + reason when undefined)."""
    pts = _validate_equity_series(equity_curve)
    ann_days = validate_finite_decimal(annual_days, "annual_days")
    if ann_days <= _ZERO:
        raise ValidationError("annual_days must be positive")
    if not isinstance(annualization_basis, str) or not annualization_basis.strip():
        raise ValidationError("annualization_basis must be a non-empty string")

    start_eq = (
        validate_finite_decimal(initial_equity, "initial_equity")
        if initial_equity is not None
        else pts[0].equity
    )
    if start_eq <= _ZERO:
        raise ValidationError("initial_equity must be positive")

    final_eq = pts[-1].equity
    start_ts = period_start if period_start is not None else pts[0].timestamp
    end_ts = period_end if period_end is not None else pts[-1].timestamp
    _utc_aware(start_ts, "period_start")
    _utc_aware(end_ts, "period_end")
    elapsed = end_ts - start_ts

    total_pnl = final_eq - start_eq
    cum_ret = (final_eq / start_eq) - _ONE

    if len(pts) < 2:
        cagr = MetricValue.na("requires at least 2 equity observations for annualized return")
    elif elapsed <= timedelta(0):
        cagr = MetricValue.na("elapsed evaluation duration must be positive for annualization")
    elif cum_ret == -_ONE:
        cagr = MetricValue.of(-_ONE)
    elif _ONE + cum_ret < _ZERO:
        cagr = MetricValue.na("total loss exceeds 100%; annualized return is undefined")
    else:
        elapsed_days = Decimal(str(elapsed.total_seconds())) / _SECONDS_PER_DAY
        exponent = ann_days / elapsed_days
        try:
            ann_val = decimal_pow(_ONE + cum_ret, exponent) - _ONE
            cagr = MetricValue.of(ann_val)
        except ValidationError as exc:
            cagr = MetricValue.na(f"annualized return cannot be evaluated: {exc}")

    return ReturnMetrics(
        initial_equity=start_eq,
        final_equity=final_eq,
        total_pnl=total_pnl,
        cumulative_return=cum_ret,
        annualized_return=cagr,
        observation_count=len(pts),
        period_start=start_ts,
        period_end=end_ts,
        elapsed=elapsed,
        annualization_days_per_year=ann_days,
        annualization_basis=annualization_basis,
    )


def compute_drawdown_summary(
    equity_curve: Sequence[EquityObservation],
    *,
    initial_equity: Decimal | None = None,
    opened_at: datetime | None = None,
) -> DrawdownSummary:
    """Compute underwater curve `1 - equity / peak`, MDD, and drawdown recovery durations."""
    pts = _validate_equity_series(equity_curve)
    if initial_equity is not None:
        start_eq = validate_finite_decimal(initial_equity, "initial_equity")
        if start_eq <= _ZERO:
            raise ValidationError("initial_equity must be positive")
    else:
        start_eq = pts[0].equity

    if opened_at is not None:
        _utc_aware(opened_at, "opened_at")

    anchor_ts = opened_at if opened_at is not None and opened_at <= pts[0].timestamp else pts[0].timestamp
    if start_eq > pts[0].equity:
        peak_eq = start_eq
        peak_ts = anchor_ts
        peak_idx = -1
    else:
        peak_eq = pts[0].equity
        peak_ts = pts[0].timestamp
        peak_idx = 0

    series: list[DrawdownPoint] = []
    episodes: list[DrawdownEpisode] = []
    in_drawdown = False
    ep_peak_ts = peak_ts
    ep_peak_eq = peak_eq
    ep_peak_idx = peak_idx
    ep_trough_ts = peak_ts
    ep_trough_eq = peak_eq
    ep_trough_idx = peak_idx
    ep_max_dd = _ZERO

    for idx, pt in enumerate(pts):
        if pt.equity >= peak_eq:
            if in_drawdown:
                episodes.append(
                    DrawdownEpisode(
                        peak_at=ep_peak_ts,
                        peak_equity=ep_peak_eq,
                        trough_at=ep_trough_ts,
                        trough_equity=ep_trough_eq,
                        max_drawdown=ep_max_dd,
                        recovered_at=pt.timestamp,
                        recovered=True,
                        peak_to_trough_bars=ep_trough_idx - ep_peak_idx,
                        peak_to_recovery=pt.timestamp - ep_peak_ts,
                        trough_to_recovery=pt.timestamp - ep_trough_ts,
                        peak_to_recovery_bars=idx - ep_peak_idx,
                        trough_to_recovery_bars=idx - ep_trough_idx,
                        elapsed_to_end=pt.timestamp - ep_peak_ts,
                        elapsed_bars=idx - ep_peak_idx,
                    )
                )
                in_drawdown = False
            peak_eq = pt.equity
            peak_ts = pt.timestamp
            peak_idx = idx
            dd = _ZERO
        else:
            dd = _ONE - (pt.equity / peak_eq) if peak_eq > _ZERO else _ZERO
            if not in_drawdown:
                in_drawdown = True
                ep_peak_ts = peak_ts
                ep_peak_eq = peak_eq
                ep_peak_idx = peak_idx
                ep_trough_ts = pt.timestamp
                ep_trough_eq = pt.equity
                ep_trough_idx = idx
                ep_max_dd = dd
            elif dd > ep_max_dd:
                ep_max_dd = dd
                ep_trough_ts = pt.timestamp
                ep_trough_eq = pt.equity
                ep_trough_idx = idx

        series.append(
            DrawdownPoint(
                timestamp=pt.timestamp,
                equity=pt.equity,
                peak_equity=peak_eq,
                drawdown=dd,
                underwater=dd > _ZERO,
            )
        )

    last_idx = len(pts) - 1
    last_ts = pts[-1].timestamp
    if in_drawdown:
        episodes.append(
            DrawdownEpisode(
                peak_at=ep_peak_ts,
                peak_equity=ep_peak_eq,
                trough_at=ep_trough_ts,
                trough_equity=ep_trough_eq,
                max_drawdown=ep_max_dd,
                recovered_at=None,
                recovered=False,
                peak_to_trough_bars=ep_trough_idx - ep_peak_idx,
                peak_to_recovery=None,
                trough_to_recovery=None,
                peak_to_recovery_bars=None,
                trough_to_recovery_bars=None,
                elapsed_to_end=last_ts - ep_peak_ts,
                elapsed_bars=last_idx - ep_peak_idx,
            )
        )

    max_dd = max((pt.drawdown for pt in series), default=_ZERO)
    max_ep = max(episodes, key=lambda ep: ep.max_drawdown, default=None)
    recovered_eps = [ep for ep in episodes if ep.recovered]

    longest_rec: timedelta | None
    longest_rec_bars: int | None
    longest_trough_rec: timedelta | None
    longest_trough_rec_bars: int | None
    longest_reason: str | None = None

    if not episodes:
        longest_rec = timedelta(0)
        longest_rec_bars = 0
        longest_trough_rec = timedelta(0)
        longest_trough_rec_bars = 0
    elif recovered_eps:
        longest_rec = max(
            (ep.peak_to_recovery for ep in recovered_eps if ep.peak_to_recovery is not None),
            default=timedelta(0),
        )
        longest_rec_bars = max(
            (ep.peak_to_recovery_bars for ep in recovered_eps if ep.peak_to_recovery_bars is not None),
            default=0,
        )
        longest_trough_rec = max(
            (ep.trough_to_recovery for ep in recovered_eps if ep.trough_to_recovery is not None),
            default=timedelta(0),
        )
        longest_trough_rec_bars = max(
            (ep.trough_to_recovery_bars for ep in recovered_eps if ep.trough_to_recovery_bars is not None),
            default=0,
        )
    else:
        longest_rec = None
        longest_rec_bars = None
        longest_trough_rec = None
        longest_trough_rec_bars = None
        longest_reason = "no drawdown episode has recovered by the end of the evaluation window"

    active_dd = series[-1].drawdown
    still_underwater = active_dd > _ZERO
    active_duration = (last_ts - ep_peak_ts) if still_underwater else timedelta(0)
    active_bars = (last_idx - ep_peak_idx) if still_underwater else 0

    return DrawdownSummary(
        max_drawdown=max_dd,
        max_drawdown_episode=max_ep,
        episodes=tuple(episodes),
        longest_recovery_duration=longest_rec,
        longest_recovery_bars=longest_rec_bars,
        longest_trough_to_recovery_duration=longest_trough_rec,
        longest_trough_to_recovery_bars=longest_trough_rec_bars,
        longest_recovery_reason=longest_reason,
        still_underwater=still_underwater,
        active_drawdown=active_dd,
        active_drawdown_duration=active_duration,
        active_drawdown_bars=active_bars,
        series=tuple(series),
    )


def analyze_returns(
    result: BacktestResult,
    *,
    annual_days: Decimal = _DEFAULT_ANNUAL_DAYS,
) -> ReturnMetrics:
    """Compute cumulative & annualized returns from a `BacktestResult` using full bar span."""
    if not result.equity_curve:
        raise ValidationError("BacktestResult.equity_curve cannot be empty")
    inferred_start = result.equity_curve[0].timestamp - result.timeframe.duration
    return compute_return_metrics(
        result.equity_curve,
        initial_equity=result.initial_cash,
        period_start=inferred_start,
        period_end=result.equity_curve[-1].timestamp,
        annual_days=annual_days,
    )


def analyze_drawdowns(result: BacktestResult) -> DrawdownSummary:
    """Compute MDD and recovery periods from a `BacktestResult`."""
    if not result.equity_curve:
        raise ValidationError("BacktestResult.equity_curve cannot be empty")
    inferred_start = result.equity_curve[0].timestamp - result.timeframe.duration
    return compute_drawdown_summary(
        result.equity_curve,
        initial_equity=result.initial_cash,
        opened_at=inferred_start,
    )
