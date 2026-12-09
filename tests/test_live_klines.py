"""Live second/minute chart bars and minute-based anomaly detection (read-only)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from cryptoquanttrading.adapters.exchanges.live_klines import (
    LiveBar,
    LiveKlineService,
    aggregate_bars,
)
from cryptoquanttrading.errors import DataSourceError
from cryptoquanttrading.ui.situation_vm import SituationRoomViewModel

NOW = datetime(2026, 12, 9, 0, 30, 30, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)


class _Response:
    def __init__(self, body: object) -> None:
        self._body = json.dumps(body).encode("utf-8")

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, _size: int) -> bytes:
        return self._body


def _minute_rows(count: int, *, spike_at: int | None = None) -> list[list[str]]:
    """Ascending 1m rows ending with the bar that is still forming at NOW."""
    last_open = NOW_MS // 60_000 * 60_000
    rows = []
    for i in range(count):
        open_ms = last_open - (count - 1 - i) * 60_000
        spike = i == spike_at
        close = "104" if spike else "100.5"
        rows.append([str(open_ms), "100", "105" if spike else "101", "99.5", close, "900" if spike else "10"])
    return rows


def _service(opener) -> LiveKlineService:
    return LiveKlineService(allow_live_market=True, opener=opener, monotonic=lambda: 0.0, wall_clock=lambda: NOW)


def test_minute_bars_use_bybit_get_and_mark_only_the_forming_bar_open() -> None:
    seen = []

    def opener(request, *, timeout):
        seen.append(request)
        assert request.get_method() == "GET"
        return _Response({"retCode": 0, "result": {"list": list(reversed(_minute_rows(30)))}})

    live = _service(opener).fetch("BTCUSDT", "1m")
    assert live.venue == "bybit"
    assert urlparse(seen[0].full_url).hostname == "api.bybit.com"
    assert parse_qs(urlparse(seen[0].full_url).query)["interval"] == ["1"]
    assert [bar.open_time_ms for bar in live.bars] == sorted(bar.open_time_ms for bar in live.bars)
    assert [bar.closed for bar in live.bars[-2:]] == [True, False]


def test_minute_bars_fall_back_to_binance_and_cache_briefly() -> None:
    hosts = []

    def opener(request, *, timeout):
        host = urlparse(request.full_url).hostname
        hosts.append(host)
        if host == "api.bybit.com":
            raise OSError("blocked")
        return _Response(_minute_rows(30))

    service = _service(opener)
    assert service.fetch("BTCUSDT", "5m").venue == "binance_vision"
    service.fetch("BTCUSDT", "5m")
    assert hosts == ["api.bybit.com", "data-api.binance.vision"]


def test_malformed_rows_are_dropped_and_empty_result_is_an_error() -> None:
    def opener(request, *, timeout):
        return _Response([["x", "1", "1", "1", "1", "1"], [str(NOW_MS), "10", "9", "8", "9", "1"], "bad"])

    with pytest.raises(DataSourceError):
        _service(opener).fetch("BTCUSDT", "1s")
    with pytest.raises(DataSourceError):
        _service(opener).fetch("BTCUSDT", "3m")
    with pytest.raises(DataSourceError):
        LiveKlineService(allow_live_market=False).fetch("BTCUSDT", "1m")


def test_ten_second_buckets_drop_partial_first_bucket_and_keep_last_open() -> None:
    def second(offset: int, price: str, closed: bool = True) -> LiveBar:
        value = Decimal(price)
        return LiveBar(1_000_000_000_000 + offset * 1000, value, value + 1, value - 1, value, Decimal(2), closed)

    # 1_000_000_000_000 ms is a 10s boundary: skip second 0 so the first bucket is partial.
    bars = [second(i, str(100 + i)) for i in range(3, 25)] + [second(25, "125", closed=False)]
    buckets = aggregate_bars(bars, 10)
    assert [b.open_time_ms for b in buckets] == [1_000_000_010_000, 1_000_000_020_000]
    full, forming = buckets
    assert (full.open, full.close, full.high, full.low, full.volume) == (
        Decimal(110), Decimal(119), Decimal(120), Decimal(109), Decimal(20),
    )
    assert full.closed is True
    assert forming.closed is False


def _vm(tmp_path: Path, opener) -> SituationRoomViewModel:
    vm = SituationRoomViewModel(tmp_path, allow_live_market=True)
    vm._live_klines = _service(opener)  # noqa: SLF001 - inject a network-free source
    return vm


def test_live_chart_flags_a_minute_volume_spike_and_never_judges_the_forming_bar(tmp_path: Path) -> None:
    rows = _minute_rows(60, spike_at=55)
    rows[-1][5] = "99999"  # forming bar: huge partial volume must not raise an event

    def opener(request, *, timeout):
        return _Response({"retCode": 0, "result": {"list": list(reversed(rows))}})

    payload = _vm(tmp_path, opener).live_chart_payload("btcusdt", "1m")
    assert payload["status"] == "ok"
    assert len(payload["candles"]) == 60
    assert payload["candles"][-1]["closed"] is False
    anomaly = payload["anomaly"]
    assert anomaly["basis_interval"] == "1m"
    assert anomaly["basis_bars"] == 59
    spike_ms = int(rows[55][0])
    assert spike_ms in {event["timestamp_ms"] for event in anomaly["events"]}
    assert int(rows[-1][0]) not in {event["timestamp_ms"] for event in anomaly["events"]}
    assert [c["timestamp_ms"] for c in payload["candles"] if c["is_volume_spike"]] == [
        event["timestamp_ms"] for event in reversed(anomaly["events"])
    ]


def test_second_chart_judges_anomalies_on_minute_bars(tmp_path: Path) -> None:
    def opener(request, *, timeout):
        query = parse_qs(urlparse(request.full_url).query)
        if query["interval"] == ["1s"]:
            base = NOW_MS // 1000 * 1000
            return _Response([[str(base - (119 - i) * 1000), "100", "100.2", "99.9", "100.1", "1"] for i in range(120)])
        return _Response({"retCode": 0, "result": {"list": list(reversed(_minute_rows(60, spike_at=50)))}})

    payload = _vm(tmp_path, opener).live_chart_payload("BTCUSDT", "1s")
    assert payload["status"] == "ok"
    assert payload["source"] == "Binance 공개 봉"
    assert len(payload["candles"]) == 120
    assert payload["anomaly"]["basis_interval"] == "1m"
    assert payload["anomaly"]["events"]
    assert not any(c["is_volume_spike"] for c in payload["candles"])


def test_live_chart_is_crypto_only_and_reports_failures_without_prices(tmp_path: Path) -> None:
    def failing(request, *, timeout):
        raise OSError("down")

    vm = _vm(tmp_path, failing)
    assert vm.live_chart_payload("KOSPI", "1m")["status"] == "unsupported"
    assert vm.live_chart_payload("BTCUSDT", "2m")["status"] == "unsupported"
    failed = vm.live_chart_payload("BTCUSDT", "1m")
    assert failed["status"] == "error" and failed["candles"] == [] and failed["anomaly"] is None
    offline = SituationRoomViewModel(tmp_path / "offline", allow_live_market=False)
    assert offline.live_chart_payload("BTCUSDT", "1m")["status"] == "unavailable"
