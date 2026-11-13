"""Tests for P3-B indicators: hand-calculated references, warmup, gaps, and causality."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from cryptoquanttrading.core.indicators import (
    DonchianChannel,
    GapPolicy,
    donchian,
    donchian_series,
    rsi,
    rsi_series,
    sma,
    sma_series,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataIntegrityError, ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_TF = Timeframe.HOUR_1
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


def _bars(
    closes: list[str],
    *,
    highs: list[str] | None = None,
    lows: list[str] | None = None,
    skip_index: int | None = None,
) -> tuple[Candle, ...]:
    result: list[Candle] = []
    bar_idx = 0
    for idx, close_str in enumerate(closes):
        if skip_index is not None and bar_idx == skip_index:
            bar_idx += 1
        close = Decimal(close_str)
        high = Decimal(highs[idx]) if highs is not None else close + Decimal("2")
        low = Decimal(lows[idx]) if lows is not None else close - Decimal("2")
        result.append(
            Candle(
                market=_BTC,
                timeframe=_TF,
                open_time=_BASE + _TF.duration * bar_idx,
                open=close,
                high=high,
                low=low,
                close=close,
                volume=Decimal("10"),
            )
        )
        bar_idx += 1
    return tuple(result)


def test_sma_matches_hand_calculation_and_warmup_policy() -> None:
    candles = _bars(["10", "20", "30", "40", "50"])
    series = sma_series(candles, 3)
    assert series == (None, None, Decimal("20"), Decimal("30"), Decimal("40"))

    latest, status = sma(candles, 3)
    assert latest == Decimal("40")
    assert status.ready is True
    assert status.reason is None

    short_val, short_status = sma(candles[:2], 3)
    assert short_val is None
    assert short_status.ready is False
    assert short_status.reason == "insufficient_warmup:2<3"


def test_donchian_matches_hand_calculation_current_and_prior_window() -> None:
    candles = _bars(
        closes=["100", "105", "103", "112"],
        highs=["101", "108", "106", "115"],
        lows=["99", "100", "98", "105"],
    )

    inc = donchian_series(candles, 2, include_current=True)
    assert inc == (
        None,
        DonchianChannel(Decimal("108"), Decimal("103.5"), Decimal("99")),
        DonchianChannel(Decimal("108"), Decimal("103"), Decimal("98")),
        DonchianChannel(Decimal("115"), Decimal("106.5"), Decimal("98")),
    )

    exc = donchian_series(candles, 2, include_current=False)
    assert exc == (
        None,
        None,
        DonchianChannel(Decimal("108"), Decimal("103.5"), Decimal("99")),
        DonchianChannel(Decimal("108"), Decimal("103"), Decimal("98")),
    )

    val, status = donchian(candles[:2], 2, include_current=False)
    assert val is None
    assert status.ready is False
    assert status.required_bars == 3


def test_rsi_wilder_matches_hand_calculation_and_edge_cases() -> None:
    # Hand calculation for period=2, closes=[100, 102, 101, 104]:
    # t=2: avg_gain=(2+0)/2=1, avg_loss=(0+1)/2=0.5, rs=2 -> RSI=200/3
    # t=3: gain=3, loss=0 -> avg_gain=(1+3)/2=2, avg_loss=0.25, rs=8 -> RSI=800/9
    candles = _bars(["100", "102", "101", "104"])
    series = rsi_series(candles, period=2)
    assert series[0] is None
    assert series[1] is None
    assert abs(series[2] - (Decimal("200") / Decimal("3"))) < Decimal("1e-20")
    assert abs(series[3] - (Decimal("800") / Decimal("9"))) < Decimal("1e-20")

    flat_val, _ = rsi(_bars(["100", "100", "100"]), period=2)
    assert flat_val == Decimal("50")

    up_val, _ = rsi(_bars(["100", "101", "102"]), period=2)
    assert up_val == Decimal("100")

    down_val, _ = rsi(_bars(["102", "101", "100"]), period=2)
    assert down_val == Decimal("0")

    short_val, short_status = rsi(_bars(["100", "101"]), period=2)
    assert short_val is None
    assert short_status.ready is False
    assert short_status.required_bars == 3


def test_indicator_gap_and_validation_policies() -> None:
    gapped = _bars(["10", "20", "30", "40"], skip_index=2)
    with pytest.raises(DataIntegrityError, match="gap detected"):
        sma_series(gapped, 2)

    val, status = sma(gapped, 2, gap_policy=GapPolicy.ALLOW_GAPS)
    assert val == Decimal("35")
    assert status.gap_count == 1

    with pytest.raises(ValidationError, match="integer >= 1"):
        sma_series(gapped, 0, gap_policy=GapPolicy.ALLOW_GAPS)
    with pytest.raises(ValidationError, match="integer >= 1"):
        rsi_series(gapped, True)  # type: ignore[arg-type]


def test_indicators_are_strictly_causal_when_future_bars_change() -> None:
    prefix = _bars(["100", "102", "101", "105", "103"])
    future_a = prefix + (
        Candle(_BTC, _TF, _BASE + _TF.duration * 5, Decimal("103"), Decimal("200"), Decimal("100"), Decimal("190"), Decimal("50")),
    )
    future_b = prefix + (
        Candle(_BTC, _TF, _BASE + _TF.duration * 5, Decimal("103"), Decimal("104"), Decimal("50"), Decimal("55"), Decimal("50")),
    )

    assert sma_series(future_a, 3)[:5] == sma_series(future_b, 3)[:5] == sma_series(prefix, 3)
    assert rsi_series(future_a, 2)[:5] == rsi_series(future_b, 2)[:5] == rsi_series(prefix, 2)
    assert donchian_series(future_a, 3)[:5] == donchian_series(future_b, 3)[:5] == donchian_series(prefix, 3)
