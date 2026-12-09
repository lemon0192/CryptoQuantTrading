from __future__ import annotations

import io
import json
import urllib.error
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.adapters.exchanges.live_klines import LiveBar, fetch_yahoo_minute_bars
from cryptoquanttrading.adapters.nh_plug import NhLiveBarService, NhPlugReadOnlySource
from cryptoquanttrading.errors import DataSourceError

NOW = datetime(2026, 12, 9, 1, 19, 30, tzinfo=UTC)  # 10:19:30 KST


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _Server:
    def __init__(self, rows=None, reject_first_quote=False):
        self.calls: list[tuple[str, str]] = []
        self.rows = rows or []
        self.reject = reject_first_quote
        self.tokens = 0

    def __call__(self, request, timeout):
        url = request.full_url
        path = url.split(":8443", 1)[1].split("?", 1)[0]
        self.calls.append((request.get_method(), path))
        if path == "/oauth2/token":
            self.tokens += 1
            return _Response(json.dumps({"access_token": f"tok{self.tokens}", "expires_in": 86400}).encode())
        if self.reject:
            self.reject = False
            raise urllib.error.HTTPError(url, 401, "no", None, None)
        assert request.get_header("Authorization") == f"Bearer tok{self.tokens}"
        if path.endswith("currentPrice"):
            body = {"Output_0": {"stck_prpr": 182200, "prdy_ctrt": 2.57, "prdy_vrss_sign": "", "stck_prdy_clpr": 187000}, "rsp_cd": "00000"}
        else:
            body = {"Output_0": self.rows, "rsp_cd": "00000"}
        return _Response(json.dumps(body).encode())


@pytest.fixture(autouse=True)
def _keys(monkeypatch):
    monkeypatch.setenv("NHPLUG_APP_KEY", "test-key")
    monkeypatch.setenv("NHPLUG_APP_SECRET", "test-secret")


def _source(server, tmp_path, clock=lambda: NOW):
    return NhPlugReadOnlySource(token_dir=tmp_path, opener=server, clock=clock)


def test_quote_signs_a_fall_and_reuses_the_token_across_processes(tmp_path):
    server = _Server()
    quote = _source(server, tmp_path).fetch("005930")
    assert (quote.price, quote.change_pct, quote.currency) == (Decimal("182200"), Decimal("-2.57"), "KRW")
    # A new process must read the saved token instead of issuing another one.
    _source(server, tmp_path).fetch("000660")
    assert server.tokens == 1
    saved = (tmp_path / ".nhplug_token.dpapi").read_text(encoding="utf-8")
    assert "tok1" not in saved or not saved.startswith("dpapi:")


def test_only_token_and_quote_paths_are_ever_requested(tmp_path):
    server = _Server()
    source = _source(server, tmp_path)
    source.fetch("005930")
    source.fetch_executions("005930")
    assert {path for _method, path in server.calls} == {
        "/oauth2/token", "/krstock/quote/v1/currentPrice", "/krstock/quote/v1/currentExecution",
    }
    with pytest.raises(DataSourceError):
        source._quote("/krstock/order/v1/cashBuy", {})
    with pytest.raises(DataSourceError):
        source.fetch("KOSPI")
    assert len(server.calls) == 3


def test_a_rejected_token_is_reissued_once(tmp_path):
    server = _Server(reject_first_quote=True)
    assert _source(server, tmp_path).fetch("005930").price == Decimal("182200")
    assert server.tokens == 2


def test_missing_keys_and_error_text_never_leak_credentials(tmp_path, monkeypatch):
    def failing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 500, "boom", None, None)

    with pytest.raises(DataSourceError) as caught:
        _source(failing, tmp_path).fetch("005930")
    assert "test-secret" not in str(caught.value) and caught.value.__cause__ is None
    monkeypatch.delenv("NHPLUG_APP_SECRET")
    assert not NhPlugReadOnlySource.is_configured()


def _row(clock: str, price: int, volume: int, cumulative: int) -> dict[str, object]:
    return {"bsop_hour": clock, "stck_prpr": price, "cntg_vol": volume, "acml_vol": cumulative}


def test_bars_accumulate_across_polls_without_counting_a_trade_twice(tmp_path):
    server = _Server(rows=[_row("10:19:11", 101, 3, 110), _row("10:19:11", 103, 2, 107), _row("10:19:05", 100, 5, 105)])
    now = [NOW]
    ticks = [0.0]
    service = NhLiveBarService(_source(server, tmp_path, lambda: now[0]), monotonic=lambda: ticks[0], clock=lambda: now[0])
    seconds = service.fetch("005930", "1s").bars
    assert [(b.open, b.high, b.close, b.volume) for b in seconds] == [(100, 100, 100, 5), (103, 103, 101, 5)]
    assert all(bar.closed for bar in seconds)
    # The minute that was already running at the first poll is incomplete, so it is not drawn.
    assert service.fetch("005930", "1m").bars == ()

    ticks[0], now[0] = 5.0, NOW + timedelta(seconds=40)
    server.rows = [_row("10:20:02", 105, 4, 114), *server.rows]
    minute = service.fetch("005930", "1m").bars
    assert [(b.open, b.volume, b.closed) for b in minute] == [(105, 4, False)]
    assert sum(b.volume for b in service.fetch("005930", "1s").bars) == 14
    assert "누락" not in service.fetch("005930", "1m").venue

    # Executions between two polls were never seen: that minute is no longer a trustworthy bar.
    ticks[0] = 10.0
    server.rows = [_row("10:20:09", 106, 1, 400)]
    assert service.fetch("005930", "1m").bars == ()
    assert "누락" in service.fetch("005930", "1s").venue


def test_delayed_minutes_fill_only_what_the_tape_did_not_see(tmp_path):
    def minute(clock: str, volume: int) -> LiveBar:
        hour, mins = (int(part) for part in clock.split(":"))
        at = datetime(2026, 12, 9, hour - 9, mins, tzinfo=UTC)
        return LiveBar(int(at.timestamp() * 1000), Decimal(90), Decimal(95), Decimal(89), Decimal(92), Decimal(volume), True, True)

    yahoo = [minute(f"10:{m:02d}", 1000 + m) for m in range(10, 21)]  # 10:10 .. 10:20
    yahoo.append(LiveBar(int(datetime(2026, 12, 8, 1, 0, tzinfo=UTC).timestamp() * 1000), *[Decimal(1)] * 5, True, True))
    server = _Server(rows=[_row("10:19:50", 100, 5, 105)])
    now, ticks = [NOW + timedelta(seconds=25)], [0.0]
    service = NhLiveBarService(
        _source(server, tmp_path, lambda: now[0]), backfill=lambda _symbol: yahoo,
        monotonic=lambda: ticks[0], clock=lambda: now[0],
    )
    service.fetch("005930", "1m")
    ticks[0], now[0] = 5.0, NOW + timedelta(seconds=95)  # 10:21:05
    server.rows = [_row("10:20:40", 104, 7, 119), _row("10:20:02", 105, 7, 112), *server.rows]
    live = service.fetch("005930", "1m")
    by_time = {datetime.fromtimestamp(b.open_time_ms / 1000, UTC).strftime("%M"): b for b in live.bars}
    # 10:19 began before the first poll, so the delayed bar stands in; 10:20 was seen whole, so the live bar wins.
    assert (by_time["19"].delayed, by_time["19"].volume) == (True, Decimal(1019))
    assert (by_time["20"].delayed, by_time["20"].volume, by_time["20"].closed) == (False, Decimal(14), True)
    assert len(live.bars) == 11 and "Yahoo" in live.venue
    assert live.delayed_until_ms == by_time["19"].open_time_ms

    five = service.fetch("005930", "5m").bars
    assert [(b.volume, b.delayed, b.closed) for b in five] == [
        (Decimal(1010 + 1011 + 1012 + 1013 + 1014), True, True),
        (Decimal(1015 + 1016 + 1017 + 1018 + 1019), True, True),
        (Decimal(14), False, False),
    ]
    # Second bars are never filled from the delayed source.
    assert not any(bar.delayed for bar in service.fetch("005930", "1s").bars)


def test_yahoo_minute_bars_skip_empty_volume_and_the_forming_bar():
    payload = {"chart": {"result": [{
        "timestamp": [1796778000, 1796778060, 1796778120, 1796778180],
        "indicators": {"quote": [{
            "open": [100, 101, None, 103], "high": [102, 102, None, 104], "low": [99, 100, None, 102],
            "close": [101, 101, None, 103], "volume": [500, None, None, 900],
        }]},
    }]}}
    seen: list[str] = []

    def opener(request, timeout):
        seen.append(request.full_url)
        assert request.get_method() == "GET"
        return _Response(json.dumps(payload).encode())

    bars = fetch_yahoo_minute_bars("005930", opener=opener)
    assert [(b.open_time_ms, b.volume, b.delayed, b.closed) for b in bars] == [(1796778000000, Decimal(500), True, True)]
    assert "005930.KS" in seen[0] and "interval=1m" in seen[0]
    with pytest.raises(DataSourceError):
        fetch_yahoo_minute_bars("KOSPI", opener=opener)
