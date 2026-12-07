"""Read-only current quote and structured chart annotation contracts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlparse

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.adapters.market_quotes import KisReadOnlyQuoteSource, SituationQuoteService


class _Response:
    def __init__(self, body: dict[str, object]) -> None:
        self._body = json.dumps(body).encode("utf-8")

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, _size: int) -> bytes:
        return self._body


def test_crypto_quote_uses_public_read_only_ticker_and_normalizes_change() -> None:
    requests = []

    def opener(request, *, timeout):
        requests.append((request, timeout))
        assert request.get_method() == "GET"
        return _Response({
            "retCode": 0,
            "time": 1_796_000_000_000,
            "result": {"list": [{"symbol": "BTCUSDT", "lastPrice": "91000.5", "price24hPcnt": "0.0125"}]},
        })

    quote = SituationQuoteService(allow_live_market=True, opener=opener).fetch("BTCUSDT")

    assert quote["status"] == "ok"
    assert quote["price"] == 91000.5
    assert quote["change_pct"] == 1.25
    assert quote["source"] == "Bybit 현물 공개 시세"
    assert len(requests) == 1
    assert urlparse(requests[0][0].full_url).path.endswith("/v5/market/tickers")


def test_kis_quote_caches_token_and_only_calls_quote_routes(monkeypatch) -> None:
    monkeypatch.setenv("KIS_APP_KEY", "test-app-key")
    monkeypatch.setenv("KIS_APP_SECRET", "test-app-secret")
    calls = []
    now = datetime(2026, 12, 6, 3, 0, tzinfo=UTC)

    def opener(request, *, timeout):
        calls.append(request)
        parsed = urlparse(request.full_url)
        if parsed.path.endswith("/oauth2/tokenP"):
            assert request.get_method() == "POST"
            return _Response({"access_token": "in-memory-token", "expires_in": 86400})
        assert request.get_method() == "GET"
        assert request.get_header("Authorization") == "Bearer in-memory-token"
        return _Response({"rt_cd": "0", "output": {"bstp_nmix_prpr": "5241.55", "bstp_nmix_prdy_ctrt": "0.42"}})

    source = KisReadOnlyQuoteSource(opener=opener, clock=lambda: now)
    quote = source.fetch("KOSPI")
    second = source.fetch("KOSDAQ")

    assert quote.price == Decimal("5241.55")
    assert quote.change_pct == Decimal("0.42")
    assert quote.currency == "PTS"
    assert quote.time_label.startswith("KIS 조회 응답 시각")
    assert second.symbol == "KOSDAQ"
    assert sum(urlparse(call.full_url).path.endswith("/oauth2/tokenP") for call in calls) == 1
    assert all("/uapi/domestic-stock/v1/quotations/inquire-index-price" in call.full_url for call in calls[1:])


def test_kis_missing_credentials_returns_unconfigured_without_network(monkeypatch) -> None:
    monkeypatch.delenv("KIS_APP_KEY", raising=False)
    monkeypatch.delenv("KIS_APP_SECRET", raising=False)
    service = SituationQuoteService(allow_live_market=True, opener=lambda *_args, **_kwargs: None)

    quote = service.fetch("005930")

    assert quote["status"] == "unconfigured"
    assert quote["price"] is None


def test_us_equity_quote_uses_yahoo_delayed_endpoint() -> None:
    calls = []

    def opener(request, *, timeout):
        calls.append((request.full_url, timeout))
        assert request.get_method() == "GET"
        return _Response({
            "chart": {
                "result": [
                    {
                        "meta": {
                            "regularMarketPrice": 512.4,
                            "chartPreviousClose": 508.0,
                            "regularMarketTime": 1_796_000_000,
                        }
                    }
                ]
            }
        })

    quote = SituationQuoteService(allow_live_market=True, opener=opener).fetch("QQQ")

    assert quote["status"] == "ok"
    assert quote["price"] == 512.4
    assert quote["currency"] == "USD"
    assert quote["source"] == "Yahoo Finance 공개 시세 (지연)"
    assert abs(float(quote["change_pct"]) - ((512.4 - 508.0) / 508.0 * 100)) < 0.01
    assert len(calls) == 1
    assert "/v8/finance/chart/QQQ" in calls[0][0]


def test_chart_ai_annotations_must_reference_known_anchors_and_cannot_set_price() -> None:
    def transport(_url, _headers, body, _timeout):
        request = json.loads(body)
        assert request["response_format"] == {"type": "json_object"}
        content = json.dumps({
            "annotations": [
                {"anchor_id": "support", "label": "임의 좌표", "detail": "새 가격을 만들어 내는 항목입니다", "price": 1},
                {"anchor_id": "unknown", "label": "미등록 선", "detail": "등록되지 않은 기준선입니다"},
                {"anchor_id": "resistance", "label": "상단 저항", "detail": "제공된 저항 기준을 확인하는 구간입니다"},
            ]
        })
        return {"choices": [{"message": {"content": content}}]}

    ai = SituationGatewayAI(
        api_key="test-key",
        api_base="https://gateway.example/v1",
        transport=transport,
        daily_limit=3,
    )
    anchors = [
        {"anchor_id": "support", "kind": "support", "price": 88_000, "label": "지지선", "source": "desk1", "detail": "기존 분석 기준"},
        {"anchor_id": "resistance", "kind": "resistance", "price": 92_000, "label": "저항선", "source": "desk1", "detail": "기존 분석 기준"},
    ]

    rows, mode = ai.generate_chart_annotations(symbol="BTCUSDT", timeframe="1h", anchors=anchors)

    assert mode == "ai"
    assert rows == [{"anchor_id": "resistance", "label": "상단 저항", "detail": "제공된 저항 기준을 확인하는 구간입니다"}]
    assert "price" not in rows[0]
