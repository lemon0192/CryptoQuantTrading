"""Tests for P3-C built-in deterministic strategies."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from cryptoquanttrading.core.indicators import GapPolicy
from cryptoquanttrading.core.strategies import (
    BuyAndHoldStrategy,
    DonchianBreakoutStrategy,
    Observation,
    PureStrategy,
    RsiMeanReversionStrategy,
    SignalSide,
    SmaCrossStrategy,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataIntegrityError, ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _candles(closes: list[str], *, gap_after: int | None = None) -> tuple[Candle, ...]:
    out: list[Candle] = []
    bar_idx = 0
    for idx, c in enumerate(closes):
        price = Decimal(c)
        out.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=_BASE + _TF.duration * bar_idx,
                open=price,
                high=price + Decimal("1"),
                low=price - Decimal("1"),
                close=price,
                volume=Decimal("10"),
            )
        )
        bar_idx += 2 if gap_after == idx else 1
    return tuple(out)


def _eval_series(strategy: PureStrategy, candles: tuple[Candle, ...]):
    signals = []
    for i in range(len(candles)):
        obs = Observation.slice_available(_BTC, _TF, candles[i].close_time, candles)
        signals.append(strategy.evaluate(obs))
    return tuple(signals)


def test_builtin_strategies_satisfy_protocol_and_are_deterministic() -> None:
    candles = _candles(["100", "105", "95", "90", "110", "120", "85", "80", "115"])
    strategies: list[PureStrategy] = [
        BuyAndHoldStrategy(),
        SmaCrossStrategy(fast_period=2, slow_period=4),
        DonchianBreakoutStrategy(entry_period=3, exit_period=2),
        RsiMeanReversionStrategy(period=2, oversold=Decimal("30"), overbought=Decimal("70")),
    ]
    for strat in strategies:
        assert isinstance(strat, PureStrategy)
        run1 = _eval_series(strat, candles)
        run2 = _eval_series(strat, candles)
        assert run1 == run2


def test_buy_and_hold_behavior() -> None:
    strat = BuyAndHoldStrategy(max_weight=Decimal("0.6"))
    empty_obs = Observation(_BTC, _TF, _BASE + _TF.duration, ())
    sig_empty = strat.evaluate(empty_obs)
    assert sig_empty.side is SignalSide.FLAT
    assert sig_empty.target_weight == Decimal("0")

    candles = _candles(["100", "90"])
    obs = Observation.slice_available(_BTC, _TF, candles[1].close_time, candles)
    sig = strat.evaluate(obs)
    assert sig.side is SignalSide.LONG
    assert sig.target_weight == Decimal("0.6")


def test_sma_cross_crossover_and_warmup() -> None:
    strat = SmaCrossStrategy(fast_period=2, slow_period=3)
    # closes: [100, 100, 100, 110, 100, 90]
    # t=1 -> warmup insufficient -> FLAT
    # t=2 -> fast(2)=100, slow(3)=100 -> not above -> FLAT
    # t=3 -> fast(2)=105, slow(3)=103.33 -> LONG
    # t=4 -> fast(2)=105, slow(3)=103.33 -> LONG
    # t=5 -> fast(2)=95,  slow(3)=100 -> FLAT
    candles = _candles(["100", "100", "100", "110", "100", "90"])
    sigs = _eval_series(strat, candles)
    assert [s.side for s in sigs] == [
        SignalSide.FLAT,
        SignalSide.FLAT,
        SignalSide.FLAT,
        SignalSide.LONG,
        SignalSide.LONG,
        SignalSide.FLAT,
    ]
    assert sigs[1].reason == "insufficient_warmup"


def test_donchian_breakout_entry_hold_and_exit() -> None:
    # entry=2, exit=2 -> warmup requires 3 bars (idx 2 first eligible)
    # highs=close+1, lows=close-1:
    # t=0: close=100 (H=101, L=99)
    # t=1: close=100 (H=101, L=99)
    # t=2: prior max H=101, min L=99 -> close=105 > 101 -> LONG entry
    # t=3: prior (t1..t2) max H=106, min L=99 -> close=102 (in band) -> hold LONG
    # t=4: prior (t2..t3) max H=106, min L=99 -> close=95 < 99 -> FLAT exit
    strat = DonchianBreakoutStrategy(entry_period=2, exit_period=2)
    candles = _candles(["100", "100", "105", "102", "95"])
    sigs = _eval_series(strat, candles)
    assert [s.side for s in sigs] == [
        SignalSide.FLAT,
        SignalSide.FLAT,
        SignalSide.LONG,
        SignalSide.LONG,
        SignalSide.FLAT,
    ]
    assert sigs[2].reason == "donchian_upper_breakout"
    assert sigs[3].reason == "hold_long_in_channel"
    assert sigs[4].reason == "donchian_lower_exit"


def test_rsi_mean_reversion_entry_hysteresis_and_exit() -> None:
    # period=2, oversold=30, overbought=70
    # t=0,1: warmup (< 3 bars) -> FLAT
    # t=2: [100, 95, 90] -> all down, RSI=0 <= 30 -> LONG
    # t=3: close=92 -> delta +2 -> avg_gain=(0*1+2)/2=1, avg_loss=(5*1+0)/2=2.5 -> rs=0.4 -> RSI=28.57 (holds LONG)
    # t=4: close=100 -> delta +8 -> avg_gain=(1+8)/2=4.5, avg_loss=(2.5)/2=1.25 -> rs=3.6 -> RSI=78.26 >= 70 -> FLAT exit
    strat = RsiMeanReversionStrategy(
        period=2, oversold=Decimal("30"), overbought=Decimal("70")
    )
    candles = _candles(["100", "95", "90", "92", "100"])
    sigs = _eval_series(strat, candles)
    assert [s.side for s in sigs] == [
        SignalSide.FLAT,
        SignalSide.FLAT,
        SignalSide.LONG,
        SignalSide.LONG,
        SignalSide.FLAT,
    ]
    assert sigs[2].reason == "rsi_oversold_entry"
    assert sigs[4].reason == "rsi_overbought_exit"


def test_builtin_parameter_and_gap_validation() -> None:
    with pytest.raises(ValidationError, match="fast_period"):
        SmaCrossStrategy(fast_period=10, slow_period=10)
    with pytest.raises(ValidationError, match="oversold"):
        RsiMeanReversionStrategy(oversold=Decimal("70"), overbought=Decimal("30"))
    with pytest.raises(ValidationError):
        DonchianBreakoutStrategy(entry_period=0)

    gapped = _candles(["100", "105", "110"], gap_after=1)
    obs = Observation.slice_available(_BTC, _TF, gapped[-1].close_time, gapped)
    with pytest.raises(DataIntegrityError, match="gap detected"):
        SmaCrossStrategy(fast_period=1, slow_period=2).evaluate(obs)
    assert (
        SmaCrossStrategy(fast_period=1, slow_period=2, gap_policy=GapPolicy.ALLOW_GAPS)
        .evaluate(obs)
        .side
        is SignalSide.LONG
    )


def test_incremental_backtest_strategies_match_standalone_bar_by_bar_parity() -> None:
    from cryptoquanttrading.core.backtest import run_backtest

    # Non-monotonic oscillating sequence exercising multiple entries, holds, exits, and ties
    closes = [
        str(100 + ((i * 17) % 29) - 14 + (3 if i % 7 == 0 else -2 if i % 5 == 0 else 0))
        for i in range(120)
    ]
    candles = _candles(closes)
    strategies: list[PureStrategy] = [
        BuyAndHoldStrategy(),
        SmaCrossStrategy(fast_period=3, slow_period=7),
        DonchianBreakoutStrategy(entry_period=10, exit_period=5),
        RsiMeanReversionStrategy(period=6, oversold=Decimal("35"), overbought=Decimal("65")),
    ]
    for strat in strategies:
        standalone = _eval_series(strat, candles)
        res = run_backtest(candles, strat, _BTC, _TF, initial_cash=Decimal("10000"))
        assert len(res.signals) == len(standalone)
        for sig_fast, sig_ref in zip(res.signals, standalone, strict=True):
            assert sig_fast.side == sig_ref.side
            assert sig_fast.target_weight == sig_ref.target_weight
            assert sig_fast.reason == sig_ref.reason
            assert sig_fast.metadata == sig_ref.metadata
        assert res.final_cash >= Decimal("0")
        assert res.final_position.quantity >= Decimal("0")
