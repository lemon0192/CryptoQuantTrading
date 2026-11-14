"""Tests for Phase 10 Macro Intelligence AI, RSS/FRED Collectors, Multi-LLM & Cockpit UI."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.adapters.ai import (
    LLMConfigStore,
    LLMProviderConfig,
    LLMProviderKind,
    MultiProviderMacroLLM,
)
from cryptoquanttrading.adapters.macro import (
    MacroFeedCollector,
    parse_fred_liquidity_csv,
    parse_rss_feed_xml,
)
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.core.research import (
    AIContextAnalyst,
    AnalysisRequest,
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
    MacroDirection,
    MacroDomain,
    MacroDomainWeights,
    MacroIntelItem,
    MacroWeightedFallbackAnalyst,
    evaluate_context_safely,
    synthesize_macro_verdict,
)
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.ui.bridge import ResearchAppController, create_qml_engine
from cryptoquanttrading.ui.macro_vm import MacroCockpitViewModel
from cryptoquanttrading.ui.paper_vm import PaperRiskViewModel


def test_macro_weighted_verdict_contrasts_facts_vs_rumors() -> None:
    now = datetime(2026, 11, 14, 8, 0, tzinfo=UTC)
    items = [
        MacroIntelItem(
            intel_id="f-liq",
            domain=MacroDomain.LIQUIDITY,
            category=LedgerClaimCategory.VERIFIED_FACT,
            direction=MacroDirection.BULLISH,
            impact_score=Decimal("0.80"),
            source_name="FRED",
            summary="M2 & Fed liquidity expanding",
            published_at=now,
        ),
        MacroIntelItem(
            intel_id="r-geo-1",
            domain=MacroDomain.DIPLOMACY,
            category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
            direction=MacroDirection.BEARISH,
            impact_score=Decimal("-0.75"),
            source_name="RumorWire",
            summary="Unconfirmed tariff stall rumor",
            published_at=now,
        ),
        MacroIntelItem(
            intel_id="r-geo-2",
            domain=MacroDomain.DIPLOMACY,
            category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
            direction=MacroDirection.BEARISH,
            impact_score=Decimal("-0.70"),
            source_name="RumorWire",
            summary="Unconfirmed strait tension rumor",
            published_at=now,
        ),
    ]
    verdict = synthesize_macro_verdict(
        items,
        MacroDomainWeights(liquidity=40, diplomacy=40, news=10, market=10),
        symbol="BTCUSDT",
        timeframe="1h",
    )
    assert verdict.rumor_conflict_count == 2
    assert verdict.target_weight_pct <= 25
    assert len(verdict.fact_summaries) == 1
    assert len(verdict.rumor_summaries) == 2

    # Fallback AIContextAnalyst compatibility check
    ledger = EvidenceLedger()
    ledger.append(
        EvidenceRecord(
            evidence_id="ev-m2",
            category=LedgerClaimCategory.VERIFIED_FACT,
            source_name="FRED",
            summary="Global M2 liquidity expansion confirmed",
            source_url="https://fred.stlouisfed.org/series/WM2NS",
            published_at=now - timedelta(hours=1),
            observed_at=now,
        )
    )
    analyst: AIContextAnalyst = MacroWeightedFallbackAnalyst()
    outcome = evaluate_context_safely(
        AnalysisRequest(
            forecast_id="fc-macro-1",
            as_of=now,
            market=Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT"),
            timeframe=Timeframe.HOUR_1,
            horizon=timedelta(hours=4),
            thresholds={"up": Decimal("0.02"), "down": Decimal("-0.02")},
            quantitative_snapshot={"trend_score": Decimal("0.40"), "allow_risk_on": True},
            evidence_ledger=ledger,
            availability_mode=AvailabilityMode.STRICT_OBSERVED,
        ),
        analyst,
    )
    assert outcome.forecast.probabilities["up"] > outcome.forecast.probabilities["down"]


def test_multi_provider_llm_gemini_openai_ollama_and_safe_fallback(tmp_path: Path) -> None:
    store = LLMConfigStore(tmp_path)
    cfg = LLMProviderConfig(
        provider=LLMProviderKind.GEMINI,
        model_name="gemini-2.5-pro",
        llm_secret="secret-key-xyz-9999",
    )
    saved_path = store.save(cfg)
    assert saved_path.exists()
    masked = store.load_or_default().masked_summary()
    assert masked["has_key"] is True
    assert "secret-key-xyz" not in str(masked["masked_key"])

    seen_calls: list[tuple[str, dict[str, str]]] = []

    def _gemini_transport(
        url: str, headers: dict[str, str], _body: bytes, _timeout: float
    ) -> dict[str, object]:
        seen_calls.append((url, headers))
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": (
                                    '{"target_weight_pct": 42, '
                                    '"regime_label": "유동성 완화 · 지정학 경계", '
                                    '"confidence_label": "중립", '
                                    '"narrative": "유동성이 하방을 받치나 외교 첩보 충돌로 42% 권고.", '
                                    '"invalidation_rule": "외교 제재 확정 시 전량 현금"}'
                                )
                            }
                        ]
                    }
                }
            ]
        }

    items = MacroFeedCollector(http_get=lambda _u, _t: "").collect_all().items
    llm = MultiProviderMacroLLM(cfg, transport=_gemini_transport)
    verdict, note = llm.synthesize(items, MacroDomainWeights())
    assert note is None
    assert verdict.target_weight_pct == 42
    assert verdict.regime_label == "유동성 완화 · 지정학 경계"
    assert "generateContent" in seen_calls[0][0]
    assert seen_calls[0][1]["x-goog-api-key"] == "secret-key-xyz-9999"

    # OpenAI format test
    oa_cfg = LLMProviderConfig(
        provider=LLMProviderKind.OPENAI,
        model_name="gpt-4.1-mini",
        llm_secret="sk-test-token",
    )
    oa_llm = MultiProviderMacroLLM(
        oa_cfg,
        transport=lambda _u, _h, _b, _t: {
            "choices": [{"message": {"content": '{"target_weight_pct": 30}'}}]
        },
    )
    oa_verdict, oa_note = oa_llm.synthesize(items, MacroDomainWeights())
    assert oa_note is None
    assert oa_verdict.target_weight_pct == 30

    # Ollama failure safe fallback test
    ol_cfg = LLMProviderConfig.default_for(LLMProviderKind.OLLAMA)
    ol_llm = MultiProviderMacroLLM(
        ol_cfg,
        transport=lambda _u, _h, _b, _t: (_ for _ in ()).throw(TimeoutError("offline")),
    )
    fb_verdict, fb_note = ol_llm.synthesize(items, MacroDomainWeights())
    assert fb_note is not None and "폴백" in fb_note
    assert 0 <= fb_verdict.target_weight_pct <= 85


def test_macro_feed_collector_parses_rss_and_fred_csv() -> None:
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Fed liquidity expansion continues as rate cut bets grow</title>
        <link>https://example.com/fed</link>
        <pubDate>Fri, 14 Nov 2026 07:00:00 +0000</pubDate>
      </item>
      <item>
        <title>Unconfirmed rumor of new tariff sanctions halts talks</title>
        <link>https://example.com/tariff</link>
        <pubDate>Fri, 14 Nov 2026 07:30:00 +0000</pubDate>
      </item>
    </channel></rss>"""
    parsed_rss = parse_rss_feed_xml(
        rss_xml,
        source_name="TestRSS",
        default_domain=MacroDomain.NEWS,
        default_category=LedgerClaimCategory.INTERPRETATION,
    )
    assert len(parsed_rss) == 2
    assert parsed_rss[0].domain is MacroDomain.LIQUIDITY
    assert parsed_rss[0].direction is MacroDirection.BULLISH
    assert parsed_rss[1].domain is MacroDomain.DIPLOMACY
    assert parsed_rss[1].is_rumor is True
    assert parsed_rss[1].direction is MacroDirection.BEARISH

    fred_csv = "DATE,RRPONTSYD\n2026-11-01,250.0\n2026-11-08,195.0\n"
    fred_item, headline = parse_fred_liquidity_csv(
        fred_csv, source_name="FRED RRP", series_code="RRP"
    )
    assert fred_item is not None
    assert fred_item.direction is MacroDirection.BULLISH
    assert "RRP" in headline

    def _mock_get(url: str, _timeout: float) -> str:
        if "fred.stlouisfed.org" in url:
            return fred_csv
        if "bbci" in url:
            raise TimeoutError("simulated timeout")
        return rss_xml

    snap = MacroFeedCollector(http_get=_mock_get).collect_all()
    assert len(snap.items) >= 3
    assert any("건너뜀" in w for w in snap.warnings)


def test_macro_cockpit_viewmodel_and_riskgate_block(tmp_path: Path) -> None:
    paper_vm = PaperRiskViewModel(tmp_path)
    vm = MacroCockpitViewModel(tmp_path, paper_vm)

    assert vm.symbol == "BTCUSDT"
    vm.set_global_context("ETHUSDT", "4h")
    assert vm.symbol == "ETHUSDT"
    assert vm.timeframe is Timeframe.HOUR_4

    vm.add_user_intel(
        summary="미확인 관세 첩보 확산",
        domain_text="diplomacy",
        is_rumor=True,
        direction_text="bearish",
    )
    reply = vm.ask_copilot("외교 더 보수적으로 봐줘")
    assert "55%" in reply
    assert vm.weights.diplomacy == 55

    # Dynamic AI Regime Weighting tilts weights around anchor and restores anchor when turned off
    anchor_diplomacy = vm.weights.diplomacy
    vm.set_auto_weight_mode(True)
    summary_auto = vm.summary_payload()
    assert summary_auto["auto_weight_mode"] is True
    assert summary_auto["weight_reason"]
    assert vm.weights.total == 100

    vm.set_auto_weight_mode(False)
    summary_manual = vm.summary_payload()
    assert summary_manual["auto_weight_mode"] is False
    assert vm.weights.diplomacy == anchor_diplomacy

    # Normal apply passes through RiskGate policy limit (<= 50%)
    wallet = vm.apply_recommended_weight()
    assert 0 <= wallet.current_weight_pct <= 50

    # Emergency Stop must block new weight application
    paper_vm.trigger_emergency_stop("test halt")
    prev_pct = wallet.current_weight_pct
    vm.set_weights(80, 10, 5, 5)
    blocked = vm.apply_recommended_weight()
    assert blocked.current_weight_pct == prev_pct
    assert vm.audit_rows()[0]["status"] == "차단됨"


def test_cockpit_qml_ui_renders_without_warnings(tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QCoreApplication, QObject
        from PySide6.QtGui import QGuiApplication
    except ImportError as exc:
        if os.environ.get("CQT_REQUIRE_UI_DEPS") == "1":
            pytest.fail(f"PySide6 required: {exc}")
        pytest.skip(f"PySide6 missing: {exc}")

    if QGuiApplication.instance() is None:
        QGuiApplication(["pytest-cockpit"])

    cfg = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    ctrl = ResearchAppController(config=cfg)
    engine, _ = create_qml_engine(config=cfg, controller=ctrl)
    try:
        win = engine.rootObjects()[0]
        cockpit_view = win.findChild(QObject, "macroCockpitView")
        cockpit_plot = win.findChild(QObject, "cockpitCandlePlot")
        assert cockpit_view is not None
        assert cockpit_plot is not None
        assert ctrl.cockpitMode is True

        ctrl.cockpit.setGlobalContext("SOLUSDT", "1d")
        QCoreApplication.processEvents()
        assert ctrl.cockpit.summary["symbol"] == "SOLUSDT"

        ctrl.setAdvancedMode(True)
        QCoreApplication.processEvents()
        assert ctrl.advancedMode is True
    finally:
        ctrl.shutdown()
        del engine
