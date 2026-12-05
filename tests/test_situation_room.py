"""Unit and API tests for the 6-Desk White House Situation Room (PDB) engine & routes."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from cryptoquanttrading.adapters.ai.situation_ai import (
    RETRYABLE_AI_ERROR_MESSAGE,
    SituationGatewayAI,
    strip_markdown_artifacts,
)
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research.situation_room import (
    BriefingWeights,
    ImpactDirection,
    IntelDomain,
    IntelType,
    SituationIntelItem,
    TrustTier,
    analyze_desk1_technical,
    analyze_desk2_anomalies,
    compile_president_daily_brief,
    decode_intel_heuristically,
    run_desk5_cross_refinement,
)
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataSourceError, ValidationError
from cryptoquanttrading.release.integrity_audit import audit_codebase_invariants
from cryptoquanttrading.storage.situation_store import SituationRoomStore
from cryptoquanttrading.ui.situation_vm import (
    SituationRoomViewModel,
    build_fallback_situation_candles,
)
from cryptoquanttrading.web.app import create_app


def _make_candles(
    count: int = 40,
    *,
    trend_step: Decimal = Decimal("15"),
    spike_idx: int | None = None,
    spike_vol_mult: Decimal = Decimal("1"),
    upper_wick_trap_at_end: bool = False,
    lower_wick_absorb_at_end: bool = False,
) -> list[Candle]:
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    tf = Timeframe.HOUR_1
    t0 = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    out: list[Candle] = []
    cur = Decimal("90000")
    for idx in range(count):
        open_t = t0 + tf.duration * idx
        open_p = cur
        close_p = cur + trend_step
        hi_p = max(open_p, close_p) + Decimal("40")
        lo_p = min(open_p, close_p) - Decimal("40")
        vol = Decimal("100")

        if spike_idx is not None and idx == spike_idx:
            vol = Decimal("100") * spike_vol_mult
            close_p = open_p + Decimal("400")
            hi_p = close_p + Decimal("50")

        if upper_wick_trap_at_end and idx == count - 1:
            close_p = open_p - Decimal("80")
            hi_p = open_p + Decimal("900")
            lo_p = close_p - Decimal("30")
            vol = Decimal("260")

        if lower_wick_absorb_at_end and idx == count - 1:
            close_p = open_p + Decimal("90")
            hi_p = close_p + Decimal("30")
            lo_p = open_p - Decimal("950")
            vol = Decimal("270")

        out.append(
            Candle(
                market=market,
                timeframe=tf,
                open_time=open_t,
                open=open_p,
                high=hi_p,
                low=lo_p,
                close=close_p,
                volume=vol,
                available_at=open_t + tf.duration,
            )
        )
        cur = close_p
    return out


def test_core_purity_and_no_live_order_invariants() -> None:
    report = audit_codebase_invariants()
    assert report.passed, f"AST invariant violation: {report.findings}"


def test_desk1_and_desk2_calm_vs_anomaly_point_in_time() -> None:
    calm_candles = _make_candles(36, trend_step=Decimal("10"))
    d1 = analyze_desk1_technical(calm_candles)
    d2_calm = analyze_desk2_anomalies(calm_candles)
    assert d1.sma_fast is not None and d1.sma_slow is not None
    assert "상승" in d1.trend_label
    assert d2_calm.alert_level == "평온"

    # Point-in-time check: future volume explosion at bar 35 must NOT change anomalies up to bar 30
    spiked = _make_candles(36, trend_step=Decimal("10"), spike_idx=35, spike_vol_mult=Decimal("3.4"))
    d2_spiked_full = analyze_desk2_anomalies(spiked)
    assert d2_spiked_full.alert_level == "경계"
    assert any(e.kind == "volume_explosion" for e in d2_spiked_full.events)

    d2_prefix_calm = analyze_desk2_anomalies(calm_candles[:31])
    d2_prefix_spiked = analyze_desk2_anomalies(spiked[:31])
    assert d2_prefix_calm == d2_prefix_spiked


def test_desk5_cross_refinement_matrix_patterns() -> None:
    bull_official = SituationIntelItem(
        intel_id="off_1",
        item_type=IntelType.OFFICIAL_REMARK,
        domain=IntelDomain.LIQUIDITY,
        trust_tier=TrustTier.TIER1_OFFICIAL,
        direction=ImpactDirection.BULLISH,
        impact_score=80,
        speaker_name="미 연준 의장",
        speaker_role="공식 연설",
        source_name="Fed",
        published_at="2026-11-27",
        surface_summary="금리 인하 및 유동성 완화 시사",
        hidden_context="하방 지지 강화 의도",
    )
    rumor_bear = SituationIntelItem(
        intel_id="rum_1",
        item_type=IntelType.FIELD_INTEL,
        domain=IntelDomain.DIPLOMACY,
        trust_tier=TrustTier.TIER3_RUMOR,
        direction=ImpactDirection.BEARISH,
        impact_score=90,
        speaker_name="익명",
        speaker_role="루머",
        source_name="익명 채널",
        published_at="2026-11-27",
        surface_summary="미확인 지정학 충돌 소문",
        hidden_context="미확인 첩보",
    )

    # 1) Distribution trap: bullish official remarks + upper wick distribution / high RSI
    trap_candles = _make_candles(36, trend_step=Decimal("35"), upper_wick_trap_at_end=True)
    d1_trap = analyze_desk1_technical(trap_candles)
    d2_trap = analyze_desk2_anomalies(trap_candles)
    c5_trap = run_desk5_cross_refinement(d1_trap, d2_trap, [bull_official, rumor_bear])
    assert c5_trap.pattern_code == "DISTRIBUTION_TRAP"
    assert c5_trap.quarantined_rumor_count == 1
    assert c5_trap.cross_adjustment < Decimal("0")

    # 2) Absorption under fear: bearish rumor + lower wick buy absorption
    fear_candles = _make_candles(36, trend_step=Decimal("-20"), lower_wick_absorb_at_end=True)
    d1_fear = analyze_desk1_technical(fear_candles)
    d2_fear = analyze_desk2_anomalies(fear_candles)
    c5_fear = run_desk5_cross_refinement(d1_fear, d2_fear, [rumor_bear])
    assert c5_fear.pattern_code == "ABSORPTION_UNDER_FEAR"
    assert c5_fear.cross_adjustment > Decimal("0")


def test_pdb_probabilities_weights_and_heuristic_decoder() -> None:
    with pytest.raises(ValidationError):
        BriefingWeights(chart=40, anomaly=40, official=10, intel=5)

    item = decode_intel_heuristically(
        "익명 카더라 소식통에 따르면 긴급 규제 루머가 돌고 있음",
        intel_id="u1",
        published_at="2026-11-27",
        item_type=IntelType.OFFICIAL_REMARK,
    )
    assert item.trust_tier is TrustTier.TIER3_RUMOR

    candles = _make_candles(40, trend_step=Decimal("20"), spike_idx=38, spike_vol_mult=Decimal("2.5"))
    pdb = compile_president_daily_brief(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
        items=[item],
        weights=BriefingWeights(chart=30, anomaly=30, official=25, intel=15),
    )
    assert pdb.up_prob_pct + pdb.flat_prob_pct + pdb.down_prob_pct == 100
    assert 1 <= pdb.posture_level <= 5
    assert len(pdb.scenarios) == 3
    assert pdb.desk6.invalidation_price > Decimal("0")


def test_gateway_ai_markdown_stripping_and_error_contract() -> None:
    assert strip_markdown_artifacts("### **결론 요약**\n- 첫째 문장입니다.\n- `강조` 표현") == (
        "결론 요약 첫째 문장입니다. 강조 표현"
    )

    def _mock_ok(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, object]:
        assert url.endswith("/chat/completions")
        assert headers["Authorization"] == "Bearer test-secret"
        req_json = json.loads(body.decode("utf-8"))
        if req_json.get("response_format") == {"type": "json_object"}:
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "domain": "liquidity",
                                    "trust_tier": "tier1_official",
                                    "direction": "bullish",
                                    "impact_score": 82,
                                    "speaker_name": "미 재무장관",
                                    "speaker_role": "공식 브리핑",
                                    "surface_summary": "**국채 발행 속도 조절** 시사",
                                    "hidden_context": "시장 금리 안정을 통해 유동성 경색을 막겠다는 뜻입니다.",
                                }
                            )
                        }
                    }
                ]
            }
        return {"choices": [{"message": {"content": "**종합 보고**: 상승 우위이나 지지선 이탈을 경계하세요."}}]}

    ai = SituationGatewayAI(
        api_key="test-secret",
        api_base="https://gateway.example/v1",
        transport=_mock_ok,
    )
    decoded, mode = ai.decode_intel(
        "국채 장기물 발행 물량을 조절하겠다",
        intel_id="ai_1",
        published_at="2026-11-27",
        item_type=IntelType.OFFICIAL_REMARK,
    )
    assert mode == "baze_ai"
    assert "**" not in decoded.surface_summary
    assert decoded.trust_tier is TrustTier.TIER1_OFFICIAL

    def _mock_fail(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, object]:
        raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE)

    ai_bad = SituationGatewayAI(
        api_key="test-secret",
        api_base="https://gateway.example/v1",
        transport=_mock_fail,
    )
    with pytest.raises(DataSourceError, match="AI 요청을 완료하지 못했어요"):
        ai_bad.decode_intel("테스트 문장", intel_id="ai_2", published_at="2026-11-27")


def test_situation_api_endpoints_and_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BAZE_API_KEY", raising=False)
    monkeypatch.delenv("BAZE_API_BASE", raising=False)

    data_dir = tmp_path / "sit_api"
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(data_dir)})
    app = create_app(config=cfg, allow_test_host=True)

    with TestClient(app) as client:
        r0 = client.get("/api/situation")
        assert r0.status_code == 200
        body0 = r0.json()
        assert body0["live_trading_enabled"] is False
        assert body0["symbol"] == "BTCUSDT"
        assert len(body0["brief"]["scenarios"]) == 3
        assert len(body0["brief"]["desk4_all_intel"]) >= 4

        # Switch context to ETHUSDT 4h
        r_ctx = client.put("/api/situation/context", json={"symbol": "ETHUSDT", "timeframe": "4h"})
        assert r_ctx.status_code == 200
        assert r_ctx.json()["symbol"] == "ETHUSDT"
        assert r_ctx.json()["timeframe"] == "4h"

        # Adjust weights
        r_w = client.put(
            "/api/situation/weights",
            json={"chart": 35, "anomaly": 25, "official": 25, "intel": 15},
        )
        assert r_w.status_code == 200
        assert r_w.json()["brief"]["weights"]["chart"] == 35

        # Submit new official remark & rumor
        r_intel = client.post(
            "/api/situation/intel",
            json={
                "raw_text": "연준 의장이 금리 인하 여지를 공식 확인하며 유동성 완화를 시사함",
                "item_type": "official_remark",
                "speaker_name": "제롬 파월",
                "speaker_role": "미 연준 의장",
                "source_name": "FOMC 기자회견",
                "use_ai": False,
            },
        )
        assert r_intel.status_code == 200
        intel_list = r_intel.json()["brief"]["desk4_all_intel"]
        assert any("제롬 파월" in it["speaker_name"] for it in intel_list)

        # Ask Chief of Staff
        r_ask = client.post(
            "/api/situation/ask",
            json={"question": "방금 접수된 연준 발언과 이상 매매를 합치면 내일 장은 어때?"},
        )
        assert r_ask.status_code == 200
        qa = r_ask.json()["qa_messages"]
        assert any("내일 장은 어때?" in m["content"] for m in qa)
        assert qa[-1]["role"] == "assistant"

        # Trigger refresh background task
        app.state.session.situation_vm._candle_fetcher = lambda sym, tf: _make_candles(48)
        app.state.session.situation_vm._collector._http_get = lambda url, t: "<rss><channel></channel></rss>"
        r_ref = client.post("/api/situation/refresh")
        assert r_ref.status_code == 202
        tid = r_ref.json()["task"]["task_id"]
        for _ in range(50):
            st = client.get(f"/api/tasks/{tid}").json()["status"]
            if st in {"succeeded", "failed"}:
                assert st == "succeeded"
                break
            time.sleep(0.03)

    # Re-open store & VM from disk to verify persistence across restarts
    reloaded_store = SituationRoomStore(data_dir)
    saved = reloaded_store.load_state()
    assert saved["symbol"] == "ETHUSDT"
    assert saved["timeframe"] == "4h"
    reloaded_vm = SituationRoomViewModel(data_dir, allow_live_market=False)
    reloaded_payload = reloaded_vm.payload()
    assert any("제롬 파월" in it["speaker_name"] for it in reloaded_payload["brief"]["desk4_all_intel"])
    assert any("내일 장은 어때?" in m["content"] for m in reloaded_payload["qa_messages"])


def test_p11_invalidation_closed_bar_only_decay_freshness_consensus_and_delta(tmp_path: Path) -> None:
    from cryptoquanttrading.core.research.situation_room import (
        build_timeframe_consensus,
        compute_intel_decay,
        evaluate_data_freshness,
        evaluate_invalidation_watch,
    )

    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    closed_candles = _make_candles(20)
    # Append an incomplete bar (available_at in the future) whose close crashes below support
    last_open = closed_candles[-1].open_time + timedelta(hours=1)
    incomplete_bar = Candle(
        market=market,
        timeframe=Timeframe.HOUR_1,
        open_time=last_open,
        open=Decimal("88000"),
        high=Decimal("88100"),
        low=Decimal("70000"),
        close=Decimal("71000"),
        volume=Decimal("500"),
        available_at=last_open + timedelta(hours=1),
    )
    as_of = last_open + timedelta(minutes=20)
    watch = evaluate_invalidation_watch(
        [*closed_candles, incomplete_bar],
        composite_score=Decimal("30"),
        invalidation_price=Decimal("85000"),
        support_price=Decimal("85000"),
        resistance_price=Decimal("92000"),
        as_of=as_of,
    )
    assert watch.skipped_incomplete_bars == 1
    assert watch.status == "safe"
    assert Decimal(str(watch.checked_closed_close)) == closed_candles[-1].close

    # Half-life decay: rumor (6h) decays faster than official (72h)
    ref = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
    _, off_pct = compute_intel_decay(TrustTier.TIER1_OFFICIAL, "2026-11-27 00:00 UTC", as_of=ref)
    _, rum_pct = compute_intel_decay(TrustTier.TIER3_RUMOR, "2026-11-27 00:00 UTC", as_of=ref)
    assert off_pct > rum_pct
    assert rum_pct <= 30

    # SEED / stale data suppresses extreme posture levels (1 and 5)
    seed_freshness = evaluate_data_freshness(
        closed_candles, timeframe="1h", data_origin="SEED", as_of=ref
    )
    assert seed_freshness.extremes_suppressed is True
    bull_items = [
        SituationIntelItem(
            intel_id="off_max",
            item_type=IntelType.OFFICIAL_REMARK,
            domain=IntelDomain.LIQUIDITY,
            trust_tier=TrustTier.TIER1_OFFICIAL,
            direction=ImpactDirection.BULLISH,
            impact_score=95,
            speaker_name="연준 의장",
            speaker_role="의장",
            source_name="공식",
            published_at="2026-11-27 11:30 UTC",
            surface_summary="대규모 완화 시사",
            hidden_context="완화",
        )
    ]
    strong_candles = _make_candles(
        48, trend_step=Decimal("45"), spike_idx=47, spike_vol_mult=Decimal("2.5")
    )
    seed_brief = compile_president_daily_brief(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=strong_candles,
        items=bull_items,
        data_origin="SEED",
        as_of=strong_candles[-1].available_at + timedelta(minutes=5),
    )
    assert seed_brief.posture_level <= 4

    # Multi-timeframe consensus
    consensus = build_timeframe_consensus(
        {
            "15m": strong_candles,
            "1h": strong_candles,
            "4h": strong_candles,
            "1d": strong_candles,
        },
        as_of=strong_candles[-1].available_at + timedelta(minutes=5),
    )
    assert consensus.total_count == 4
    assert consensus.aligned_count >= 3
    assert consensus.dominant_stance == "bullish"

    # AI cache, fast/reasoning model split, and daily budget fallback
    sent_models: list[str] = []

    def _tier_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict[str, object]:
        del url, headers, timeout
        parsed = json.loads(body.decode("utf-8"))
        sent_models.append(str(parsed.get("model", "")))
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "domain": "market",
                                "trust_tier": "tier2_credible",
                                "direction": "bullish",
                                "impact_score": 72,
                                "speaker_name": "속보",
                                "speaker_role": "시장",
                                "surface_summary": "ETF 순유입 확대",
                                "hidden_context": "기관 현물 수요가 견조합니다.",
                            }
                        )
                    }
                }
            ]
        }

    ai = SituationGatewayAI(
        api_key="test-key",
        api_base="https://gateway.example/v1",
        fast_model="fast-mini",
        reasoning_model="deep-pro",
        daily_limit=1,
        transport=_tier_transport,
    )
    _, m1 = ai.decode_intel(
        "현물 ETF 자금 순유입 확대",
        intel_id="c1",
        published_at="2026-11-27 10:00 UTC",
        item_type=IntelType.MARKET_NEWS,
    )
    assert m1 == "baze_ai"
    assert sent_models == ["fast-mini"]

    # Identical text hits SHA-256 cache even when daily_limit=1 is already reached
    _, m2 = ai.decode_intel(
        "현물 ETF 자금 순유입 확대",
        intel_id="c2",
        published_at="2026-11-27 10:05 UTC",
        item_type=IntelType.MARKET_NEWS,
    )
    assert m2 == "baze_ai_cached"
    assert len(sent_models) == 1

    # Different text after budget exhaustion falls back safely to deterministic rules
    _, m3 = ai.decode_intel(
        "완전히 새로운 공직자 발언 문장 테스트",
        intel_id="c3",
        published_at="2026-11-27 10:10 UTC",
        item_type=IntelType.OFFICIAL_REMARK,
    )
    assert m3 == "budget_fallback"

    # ViewModel delta, evidence links, source statuses, and consensus wiring
    vm = SituationRoomViewModel(
        tmp_path / "vm_p11",
        candle_fetcher=lambda sym, tf: _make_candles(
            48, trend_step=Decimal("45"), spike_idx=47, spike_vol_mult=Decimal("2.5")
        ),
        http_get=lambda url, t: "<rss><channel></channel></rss>",
        allow_live_market=True,
    )
    p1 = vm.payload()
    assert "기준선 저장" in str(p1["brief_delta"])
    assert len(p1["brief"]["desk5_verification"]["evidence_links"]) >= 1
    assert p1["brief"]["desk6_red_team"]["invalidation_watch"]["status"] in {"safe", "approaching", "breached"}
    assert len(p1["source_statuses"]) >= 1

    # Adding a strong bearish remark updates brief_delta vs initial baseline
    vm.submit_intel(
        raw_text="긴급 관세 인상과 전쟁 위기 고조 및 대규모 자금 유출 경보",
        item_type_str="official_remark",
        speaker_name="재무장관",
        use_ai=False,
    )
    vm.submit_intel(
        raw_text="추가 금리 인상 및 긴축 정책 공식 발표",
        item_type_str="official_remark",
        speaker_name="연준 총재",
        use_ai=False,
    )
    p2 = vm.payload()
    assert "지난 보고 대비:" in str(p2["brief_delta"])
    assert p2["timeframe_consensus"]["total_count"] >= 1


def test_market_receipt_belongs_to_selected_context(tmp_path: Path) -> None:
    def fetch(symbol: str, timeframe: Timeframe) -> list[Candle]:
        if symbol == "BTCUSDT" and timeframe is Timeframe.HOUR_1:
            return _make_candles(48)
        return []

    vm = SituationRoomViewModel(tmp_path, candle_fetcher=fetch)
    first = vm.payload()["source_statuses"][0]["received_at_utc"]
    assert datetime.fromisoformat(first).utcoffset() == timedelta(0)

    fallback = vm.set_context("QQQ", "1d")
    assert fallback["data_origin"] == "SEED"
    assert fallback["source_statuses"][0]["received_at_utc"] is None
    assert vm.set_context("BTCUSDT", "1h")["source_statuses"][0]["received_at_utc"] == first


def test_context_switch_does_not_wait_for_market_and_reuses_completed_bars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)})
    app = create_app(config=cfg, allow_test_host=True)
    vm = app.state.session.situation_vm
    vm._allow_live_market = True
    started, release = Event(), Event()
    calls = []

    def fetch(symbol: str, timeframe: Timeframe) -> tuple[str, list[Candle], str, datetime, str]:
        calls.append((symbol, timeframe))
        started.set()
        if not release.wait(timeout=5):
            raise RuntimeError("test did not release the provider")
        return timeframe.value, build_fallback_situation_candles(symbol, timeframe), "test", datetime.now(UTC), "LIVE"

    monkeypatch.setattr(vm, "_fetch_tf_candles", fetch)
    eth = {"symbol": "ETHUSDT", "timeframe": "1h"}
    btc = {"symbol": "BTCUSDT", "timeframe": "1h"}
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
        initial = client.put("/api/situation/context", json=eth).json()
        assert initial["symbol"] == "ETHUSDT"
        assert initial["data_origin"] == "SEED"
        assert initial["market_update_needed"] is True
        assert initial["live_trading_enabled"] is False
        assert not started.is_set()
        source = pool.submit(client.post, "/api/situation/context/market", json=eth)
        try:
            assert started.wait(timeout=3)
            switch = pool.submit(client.put, "/api/situation/context", json=btc)
            assert switch.result(timeout=3).json()["symbol"] == "BTCUSDT"
            assert source.running()
        finally:
            release.set()
        assert source.result(timeout=3).status_code == 204
        assert client.get("/api/situation").json()["symbol"] == "BTCUSDT"
        cached = client.put("/api/situation/context", json=eth).json()
        assert cached["data_origin"] == "LIVE"
        assert cached["market_update_needed"] is False
        assert cached["source_statuses"][0]["received_at_utc"]
        assert calls == [("ETHUSDT", Timeframe.HOUR_1)]


def test_daily_chart_fetch_does_not_switch_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(config=AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)}), allow_test_host=True)
    vm = app.state.session.situation_vm
    vm._allow_live_market = True
    calls = []

    def fetch(symbol: str, timeframe: Timeframe) -> tuple[str, list[Candle], str, datetime, str]:
        calls.append((symbol, timeframe))
        return timeframe.value, build_fallback_situation_candles(symbol, timeframe), "bybit", datetime.now(UTC), "LIVE"

    monkeypatch.setattr(vm, "_fetch_tf_candles", fetch)
    with TestClient(app) as client:
        report = client.put("/api/situation/context", json={"symbol": "BTCUSDT", "timeframe": "1h"}).json()
        missing = client.get("/api/situation/chart/daily", params={"symbol": "ETHUSDT"})
        assert missing.json() == {"candles": [], "origin": "UNAVAILABLE"}
        chart = client.get("/api/situation/chart/daily", params={"symbol": "BTCUSDT"}).json()
        assert chart["origin"] == "LIVE"
        assert len(chart["candles"]) >= 10
        assert client.get("/api/situation/chart/daily", params={"symbol": "BTCUSDT"}).json() == chart
        updated = client.get("/api/situation").json()
        assert updated["timeframe"] == "1h"
        assert updated["chart_series"] == report["chart_series"]
        assert calls == [("BTCUSDT", Timeframe.DAY_1)]


def test_context_daily_source_and_retry_do_not_replace_previous_bars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)})
    app = create_app(config=cfg, allow_test_host=True)
    vm = app.state.session.situation_vm
    vm._allow_live_market = True
    received_at = datetime.now(UTC) - timedelta(minutes=6)
    bars = build_fallback_situation_candles("QQQ", Timeframe.DAY_1)
    calls = []

    def fetch(symbol: str, timeframe: Timeframe) -> tuple[str, list[Candle], str, datetime, str]:
        calls.append((symbol, timeframe))
        return timeframe.value, bars if len(calls) == 1 else [], "stooq", received_at, "DELAYED"

    monkeypatch.setattr(vm, "_fetch_tf_candles", fetch)
    daily = {"symbol": "QQQ", "timeframe": "1d"}
    intraday = {"symbol": "QQQ", "timeframe": "4h"}
    with TestClient(app) as client:
        selected = client.put("/api/situation/context", json=intraday).json()
        assert selected["timeframe"] == "1d"
        assert selected["supported_timeframes"] == [{"value": "1d", "label": "일간 흐름"}]
        assert selected["market_update_needed"] is True
        assert client.post("/api/situation/context/market", json=intraday).status_code == 204
        assert not calls
        assert client.post("/api/situation/context/market", json=daily).status_code == 204
        prior = client.get("/api/situation").json()
        assert prior["is_delayed"] is True
        assert client.put("/api/situation/context", json=daily).json()["market_update_needed"] is True
        assert client.post("/api/situation/context/market", json=daily).status_code == 204
        failed = client.get("/api/situation").json()
        assert failed["source_statuses"][0]["status"] == "refresh_failed"
        assert failed["source_statuses"][0]["received_at_utc"] == prior["source_statuses"][0]["received_at_utc"]
        assert failed["chart_series"] == prior["chart_series"]
        assert client.put("/api/situation/context", json=daily).json()["market_update_needed"] is False
        assert client.post("/api/situation/context/market", json=daily).status_code == 204
        assert calls == [("QQQ", Timeframe.DAY_1)] * 2


def test_daily_watchlist_missing_data_then_reuses_last_real_quotes_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path)})
    app = create_app(config=cfg, allow_test_host=True)
    vm = app.state.session.situation_vm
    vm._allow_live_market = True
    received_at = datetime.now(UTC)
    bars = build_fallback_situation_candles("005930", Timeframe.DAY_1, now=received_at - timedelta(days=1))
    bars = [replace(bar, open=Decimal("195000"), high=Decimal("196000"), low=Decimal("191000"), close=Decimal("193200")) for bar in bars]
    monkeypatch.setattr(vm, "_fetch_tf_candles", lambda _sym, tf: (tf.value, bars, "yahoo", received_at, "DELAYED"))
    with TestClient(app) as client:
        request = {"symbol": "005930", "timeframe": "1d"}
        blank = client.put("/api/situation/context", json=request).json()
        assert blank["data_origin"] == "UNAVAILABLE"
        assert blank["chart_series"]["candles"] == []
        assert blank["brief"]["scenarios"] == []
        assert blank["brief"]["freshness"]["level"] == "unavailable"
        assert blank["live_trading_enabled"] is False
        assert client.post("/api/situation/context/market", json=request).status_code == 204
        current = client.get("/api/situation").json()
        assert current["data_origin"] == "DELAYED"
        assert "193,200원" in current["brief"]["vip_summary"]["essence"]
        assert "원" in current["brief"]["scenarios"][0]["target_zone"]
        assert current["instrument"]["currency"] == "KRW"

    after_restart = create_app(config=cfg, allow_test_host=True).state.session.situation_vm.payload()
    assert after_restart["symbol"] == "005930"
    assert after_restart["data_origin"] == "SNAPSHOT"
    assert after_restart["is_delayed"] is True
    assert after_restart["chart_series"] == current["chart_series"]
    assert after_restart["source_statuses"][0]["received_at_utc"] == received_at.isoformat()
    assert "Yahoo Finance" in after_restart["source_statuses"][0]["name"]


def test_failed_market_refresh_keeps_the_previous_receipt(tmp_path: Path) -> None:
    available = True

    def fetch(symbol: str, timeframe: Timeframe) -> list[Candle]:
        return _make_candles(48) if available and timeframe is Timeframe.HOUR_1 else []

    vm = SituationRoomViewModel(tmp_path, candle_fetcher=fetch, http_get=lambda *_: "<rss><channel/></rss>")
    first = vm.payload()["source_statuses"][0]
    available = False
    vm.refresh_all()
    failed = vm.payload()["source_statuses"][0]
    assert failed["status"] == "refresh_failed"
    assert failed["received_at_utc"] == first["received_at_utc"]

    available = True
    vm.refresh_all()
    recovered = vm.payload()["source_statuses"][0]
    assert recovered["status"] == "ok"
    assert recovered["received_at_utc"] > failed["received_at_utc"]
