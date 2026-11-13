"""Transport/Bybit API contract tests with a fake opener."""

import json
import ssl
from datetime import timedelta
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest

from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind
from cryptoquanttrading.errors import DataSourceError, ValidationError
from phase12_helpers import BASE, MARKET, TF, bybit_response


class FakeResponse:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, n):
        return self.data[:n]


def fake_source(pages, *, retry=0, delay=None, page_limit=1000):
    urls = []
    responses = iter(pages)

    def opener(request, *, timeout):
        urls.append(request.full_url)
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response)

    return BybitKlineSource(
        opener=opener, clock=lambda: BASE + timedelta(days=8),
        sleeper=delay or (lambda _: None), max_retries=retry, page_limit=page_limit,
    ), urls


def test_bybit_sorts_and_uses_exact_half_open_window():
    source, urls = fake_source([bybit_response(0, 1, 2)], page_limit=3)
    candles = source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration * 3)
    assert [c.open_time for c in candles] == [BASE + TF.duration * i for i in range(3)]
    assert str(candles[0].volume) == "3.000000001"
    assert candles[0].known_at == BASE + TF.duration
    query = parse_qs(urlparse(urls[0]).query)
    assert query["category"] == ["spot"]
    assert query["interval"] == ["60"]
    assert query["start"] == [str(int(BASE.timestamp() * 1000))]
    assert query["end"] == [str(int((BASE + TF.duration * 3).timestamp() * 1000) - 1)]
    assert "api_key" not in urls[0]


def test_bybit_pages_without_duplicates():
    source, urls = fake_source([bybit_response(0, 1), bybit_response(2, 3)], page_limit=2)
    result = source.fetch_batch(MARKET, TF, BASE, BASE + TF.duration * 4)
    assert len(result.candles) == 4
    assert len(result.pages) == 2
    assert len(urls) == 2


def test_bybit_retries_network_errors():
    sleeps = []
    source, urls = fake_source([URLError('temporary'), bybit_response(0)],
                               retry=1, delay=sleeps.append)
    assert len(source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)) == 1
    assert sleeps == [1]
    assert len(urls) == 2


def test_bybit_retries_429():
    err = HTTPError("https://api.bybit.com", 429, "rate", {"Retry-After": "3"}, None)
    sleeps = []
    source, _ = fake_source([err, bybit_response(0)], retry=1, delay=sleeps.append)
    assert len(source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)) == 1
    assert sleeps == [3]


def test_bybit_retryable_retcode():
    source, _ = fake_source([{"retCode": 10006}, bybit_response(0)], retry=1)
    assert len(source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)) == 1


@pytest.mark.parametrize("payload", [
    {"retCode": 10001},
    {"retCode": 0, "result": {"symbol": "ETHUSDT", "category": "spot", "list": []}},
    {"retCode": 0, "result": {}},
    {"retCode": 0, "result": {"symbol": "BTCUSDT", "category": "spot", "list": [["x"]]}},
    bybit_response(0, bad=True),
])
def test_bybit_rejects_invalid_data(payload):
    source, _ = fake_source([payload])
    with pytest.raises(DataSourceError):
        source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)


def test_bybit_filters_out_of_window_and_unclosed_candles():
    import io
    import json
    from datetime import UTC, datetime

    from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource

    t0 = BASE
    t1 = BASE + TF.duration
    t_future = BASE + TF.duration * 2
    epoch = datetime(1970, 1, 1, tzinfo=UTC)

    def ms(dt: datetime) -> str:
        return str((dt - epoch) // timedelta(milliseconds=1))

    payload = {
        "retCode": 0,
        "result": {
            "symbol": MARKET.symbol,
            "category": "spot",
            "list": [
                [ms(t_future), "104", "108", "103", "107", "3"],
                [ms(t1), "102", "106", "101", "105", "2"],
                [ms(t0), "100", "105", "99", "102", "1"],
                [ms(t0 - TF.duration), "98", "101", "97", "100", "1"],
            ],
        },
    }
    raw = json.dumps(payload).encode("utf-8")
    clocks = iter([t_future, t1 + timedelta(minutes=30)])

    source = BybitKlineSource(
        opener=lambda _req, timeout=15.0: io.BytesIO(raw),
        clock=lambda: next(clocks),
    )
    candles = source.fetch_candles(MARKET, TF, t0, t_future)
    assert [c.open_time for c in candles] == [t0]


def test_bybit_parse_candle_rejects_naive_observed_at():
    from cryptoquanttrading.adapters.exchanges.bybit import _parse_candle

    with pytest.raises(ValidationError):
        _parse_candle(
            ["1735689600000", "100", "105", "95", "102", "10"],
            MARKET,
            TF,
            observed_at=BASE.replace(tzinfo=None),
        )


def test_bybit_incomplete_candle_is_excluded():
    source, _ = fake_source([bybit_response(0)])
    source.clock = lambda: BASE + timedelta(minutes=30)
    with pytest.raises(ValidationError):
        source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)


def test_bybit_rejects_futures_in_phase_1():
    source, _ = fake_source([])
    with pytest.raises(ValidationError):
        source.fetch_candles(Market(Exchange.BYBIT, MarketKind.PERPETUAL, "BTCUSDT"),
                             TF, BASE, BASE + TF.duration)


@pytest.mark.parametrize("status_code", [403, 451])
def test_bybit_does_not_retry_regional_or_access_restriction(status_code):
    sleeps = []
    err = HTTPError("https://api.bybit.com", status_code, "restricted", {}, None)
    source, urls = fake_source([err, bybit_response(0)], retry=3, delay=sleeps.append)
    with pytest.raises(DataSourceError, match="regionally restricted"):
        source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)
    assert sleeps == []
    assert len(urls) == 1


def test_bybit_retries_incomplete_read_and_ssl_errors():
    sleeps = []
    source, urls = fake_source(
        [IncompleteRead(b"partial"), ssl.SSLError("tls"), bybit_response(0)],
        retry=2,
        delay=sleeps.append,
    )
    assert len(source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)) == 1
    assert sleeps == [1, 2]
    assert len(urls) == 3


def test_bybit_exhausted_network_retries_raises_data_source_error():
    sleeps = []
    source, urls = fake_source(
        [URLError("down"), URLError("down"), URLError("down")],
        retry=2,
        delay=sleeps.append,
    )
    with pytest.raises(DataSourceError, match="after retries"):
        source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)
    assert sleeps == [1, 2]
    assert len(urls) == 3


def test_bybit_rejects_non_json_block_page():
    class HtmlResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _n):
            return b"<html><body>403 Blocked</body></html>"

    source = BybitKlineSource(
        opener=lambda _req, *, timeout: HtmlResponse(),
        clock=lambda: BASE + timedelta(days=8),
        max_retries=0,
    )
    with pytest.raises(DataSourceError, match="invalid JSON"):
        source.fetch_candles(MARKET, TF, BASE, BASE + TF.duration)
