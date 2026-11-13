from datetime import timedelta

import pytest

from cryptoquanttrading.data.quality import inspect_candles, validate_range
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind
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


def test_range_requires_utc_aware() -> None:
    with pytest.raises(ValidationError):
        validate_range(BASE.replace(tzinfo=None), BASE + TF.duration, TF)
