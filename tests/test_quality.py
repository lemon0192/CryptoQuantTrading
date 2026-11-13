from datetime import timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.data.quality import (
    filter_available_candles,
    inspect_candles,
    validate_range,
)
from cryptoquanttrading.domain.models import AvailabilityMode, Candle, Exchange, Market, MarketKind
from cryptoquanttrading.errors import DataIntegrityError, ValidationError
from phase12_helpers import BASE, MARKET, TF, candle


def test_quality_full() -> None:
    report = inspect_candles(MARKET, TF, BASE, BASE + TF.duration * 3, [candle(i) for i in range(3)])
    assert report.complete
    assert report.missing_count == 0
    assert report.actual_count == report.expected_count == 3


def test_quality_gaps_aggregated() -> None:
    report = inspect_candles(MARKET, TF, BASE, BASE + TF.duration * 6,
                             [candle(0), candle(3), candle(5)])
    assert report.missing_count == 3
    assert [(g.count, g.start) for g in report.missing_ranges] == [
        (2, BASE + TF.duration), (1, BASE + TF.duration * 4),
    ]
    assert report.as_dict()["missing_count"] == 3


def test_quality_empty_range_detected() -> None:
    report = inspect_candles(MARKET, TF, BASE, BASE + TF.duration * 4, [])
    assert report.missing_count == 4
    assert report.actual_count == 0
    assert report.missing_ranges[0].end == BASE + TF.duration * 4


@pytest.mark.parametrize("entries", [[candle(0), candle(0)], [candle(2)]])
def test_quality_rejects_duplicate_or_outside(entries) -> None:
    with pytest.raises(DataIntegrityError):
        inspect_candles(MARKET, TF, BASE, BASE + TF.duration, entries)


def test_quality_rejects_other_market() -> None:
    other = Market(Exchange.BYBIT, MarketKind.SPOT, "ETHUSDT")
    with pytest.raises(DataIntegrityError):
        inspect_candles(MARKET, TF, BASE, BASE + TF.duration, [candle(market=other)])


@pytest.mark.parametrize("start,end", [
    (BASE + timedelta(minutes=10), BASE + TF.duration),
    (BASE, BASE),
    (BASE + TF.duration, BASE),
    (BASE, BASE + TF.duration * (2_000_001)),
])
def test_range_validation_rejects_bad_range(start,end) -> None:
    with pytest.raises(ValidationError):
        validate_range(start, end, TF)


def test_filter_available_candles_theoretical_and_strict_modes() -> None:
    c0 = Candle(
        MARKET, TF, BASE,
        Decimal("100"), Decimal("105"), Decimal("95"), Decimal("102"), Decimal("10"),
    )
    c1 = Candle(
        MARKET, TF, BASE + TF.duration,
        Decimal("102"), Decimal("107"), Decimal("101"), Decimal("104"), Decimal("12"),
    )
    c2 = Candle(
        MARKET, TF, BASE + TF.duration * 2,
        Decimal("104"), Decimal("109"), Decimal("103"), Decimal("108"), Decimal("15"),
    )

    assert filter_available_candles((c2, c0, c1), c1.close_time) == (c0, c1)

    observed_map = {
        c0.open_time: c0.close_time,
        c1.open_time: c1.close_time + timedelta(minutes=5),
    }
    assert (
        filter_available_candles(
            (c2, c0, c1),
            c1.close_time,
            mode=AvailabilityMode.STRICT_OBSERVED,
            observed_at_by_open_time=observed_map,
        )
        == (c0,)
    )
    assert (
        filter_available_candles(
            (c2, c0, c1),
            c1.close_time + timedelta(minutes=5),
            mode=AvailabilityMode.STRICT_OBSERVED,
            observed_at_by_open_time=observed_map,
        )
        == (c0, c1)
    )
    assert (
        filter_available_candles(
            (c0, c1),
            c1.close_time,
            mode=AvailabilityMode.STRICT_OBSERVED,
        )
        == ()
    )


def test_filter_available_candles_rejects_naive_as_of() -> None:
    with pytest.raises(ValidationError):
        filter_available_candles((), BASE.replace(tzinfo=None))


def test_range_requires_utc_aware() -> None:
    with pytest.raises(ValidationError):
        validate_range(BASE.replace(tzinfo=None), BASE + TF.duration, TF)
