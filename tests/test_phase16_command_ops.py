from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from cryptoquanttrading.adapters.ai.situation_ai import SituationGatewayAI
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research.command_ops import (
    HoldingPosition,
    build_periodic_report,
    cluster_intel_items,
    due_periodic_slots,
    evaluate_holdings_exposure,
    simulate_war_game,
)
from cryptoquanttrading.core.research.disclosures import DisclosureSource, classify_disclosure
from cryptoquanttrading.core.research.situation_room import (
    ImpactDirection,
    IntelDomain,
    IntelType,
    SituationIntelItem,
    TrustTier,
    compile_president_daily_brief,
)
from cryptoquanttrading.domain import Timeframe
from cryptoquanttrading.errors import DataSourceError
from cryptoquanttrading.release import audit_codebase_invariants
from cryptoquanttrading.ui.situation_vm import build_fallback_situation_candles
from cryptoquanttrading.web.app import create_app


def test_periodic_24h_slots_and_missed_catchup() -> None:
    # Friday 07:00 UTC -> Sunday 02:00 UTC covers US pre/post + weekend crypto slots
    since = datetime(2026, 11, 20, 7, 0, tzinfo=UTC)
    now = datetime(2026, 11, 22, 2, 0, tzinfo=UTC)
    slots = due_periodic_slots(since_utc=since, now_utc=now)
    keys = {s.slot_key for s in slots}
    assert "us_preopen" in keys
    assert "us_postclose" in keys
    assert "weekend_crypto" in keys

    candles = build_fallback_situation_candles("BTCUSDT", Timeframe.HOUR_1, now=now)
    brief = compile_president_daily_brief(
        symbol="BTCUSDT", timeframe="1h", candles=candles, items=()
    )
    rep = build_periodic_report(slots[0], brief, generated_at_utc=now, is_missed_catchup=True)
    assert "[부재중 보고]" in rep.headline
    assert rep.is_missed_catchup is True


def test_war_game_is_isolated_from_live_brief() -> None:
    candles = build_fallback_situation_candles("BTCUSDT", Timeframe.HOUR_1)
    brief = compile_president_daily_brief(
        symbol="BTCUSDT", timeframe="1h", candles=candles, items=()
    )
    res = simulate_war_game("FOMC가 기준금리를 0.5%p 올리면?", brief)
    assert res.is_simulation is True
    assert "분리" in res.isolation_notice
    assert res.simulated_up_pct + res.simulated_flat_pct + res.simulated_down_pct == 100
    assert res.simulated_down_pct > 0


def test_ai_outage_and_budget_exhaustion_fallbacks_and_clustering() -> None:
    candles = build_fallback_situation_candles("BTCUSDT", Timeframe.HOUR_1)
    brief = compile_president_daily_brief(
        symbol="BTCUSDT", timeframe="1h", candles=candles, items=()
    )
    items = [
        SituationIntelItem(
            intel_id="a1",
            item_type=IntelType.OFFICIAL_REMARK,
            domain=IntelDomain.LIQUIDITY,
            trust_tier=TrustTier.TIER1_OFFICIAL,
            direction=ImpactDirection.BULLISH,
            impact_score=80,
            speaker_name="연준 의장",
            speaker_role="의장",
            source_name="연준",
            published_at="2026-12-01 00:00 UTC",
            surface_summary="연준 금리 인하 속도 조절 완화 발언",
            hidden_context="유동성 완화",
        ),
        SituationIntelItem(
            intel_id="a2",
            item_type=IntelType.MARKET_NEWS,
            domain=IntelDomain.LIQUIDITY,
            trust_tier=TrustTier.TIER2_CREDIBLE,
            direction=ImpactDirection.BULLISH,
            impact_score=60,
            speaker_name="외신",
            speaker_role="보도",
            source_name="외신",
            published_at="2026-12-01 00:05 UTC",
            surface_summary="연준 금리 인하 속도 완화 발언 보도",
            hidden_context="유사 보도",
        ),
    ]
    clusters = cluster_intel_items(items)
    assert len(clusters) == 1
    assert clusters[0].representative_id == "a1"
    assert clusters[0].duplicate_count == 1

    # Total AI outage fallback
    def _boom(_u: str, _h: dict[str, str], _b: bytes, _t: float) -> dict[str, object]:
        raise DataSourceError("outage")

    ai_outage = SituationGatewayAI(
        api_key="dummy", api_base="https://example.invalid/v1", transport=_boom
    )
    debate = ai_outage.generate_staff_debate(brief=brief, items=items)
    assert debate.mode == "rule"
    assert len(debate.turns) == 4

    # Budget exhaustion fallback
    ai_zero_budget = SituationGatewayAI(
        api_key="dummy", api_base="https://example.invalid/v1", daily_limit=0, transport=_boom
    )
    debate2 = ai_zero_budget.generate_staff_debate(brief=brief, items=items)
    assert debate2.mode == "rule"
    assert ai_zero_budget.stats()["budget_exhausted"] is True
    assert len(ai_zero_budget.stats()["tier_policy"]) == 4


def test_holdings_exposure_and_phase16_api_zero_orders(tmp_path: Path) -> None:
    candles = build_fallback_situation_candles("005930", Timeframe.DAY_1)
    brief = compile_president_daily_brief(
        symbol="005930", timeframe="1d", candles=candles, items=()
    )
    disc = classify_disclosure(
        disclosure_id="dil-1",
        symbol="005930",
        company_name="삼성전자",
        source=DisclosureSource.DART,
        form_type="주요사항",
        title="유상증자 결정",
        published_at_utc=datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
    )
    alerts = evaluate_holdings_exposure(
        [HoldingPosition(holding_id="h1", symbol="005930", display_name="삼성전자", weight_pct=Decimal("30"))],
        brief=brief,
        disclosures=[disc],
        rate_dollar_headwind=True,
    )
    assert alerts[0].risk_level == "경계"

    inv = audit_codebase_invariants()
    assert inv.passed is True, inv.findings

    cfg = AppConfig.from_env({"CQT_DATA_DIR": str(tmp_path / "data")})
    app = create_app(config=cfg, allow_test_host=True)
    with TestClient(app) as client:
        wg = client.post("/api/situation/wargame", json={"scenario_prompt": "환율 1,450원 돌파"})
        assert wg.status_code == 200
        assert wg.json()["last_war_game"]["is_simulation"] is True

        deb = client.post("/api/situation/debate")
        assert deb.status_code == 200
        assert len(deb.json()["last_debate"]["turns"]) == 4

        h_add = client.post(
            "/api/situation/holdings",
            json={"symbol": "BTCUSDT", "weight_pct": 25.0, "display_name": "비트코인"},
        )
        assert h_add.status_code == 200
        holdings = h_add.json()["holdings_exposure"]
        assert len(holdings) == 1
        hid = holdings[0]["holding_id"]

        h_del = client.delete(f"/api/situation/holdings/{hid}")
        assert h_del.status_code == 200
        assert h_del.json()["holdings_exposure"] == []
        assert h_del.json()["live_trading_enabled"] is False
