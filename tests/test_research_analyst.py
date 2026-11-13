"""Tests for P6-G AIContextAnalyst port, safety gates, and optional local LLM adapter."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from cryptoquanttrading.adapters.ai import OptionalLocalLLMContextAnalyst
from cryptoquanttrading.core.forecasts import DecisionKind
from cryptoquanttrading.core.research import (
    AnalysisRequest,
    AnalystOutcomeStatus,
    EvidenceLedger,
    EvidenceRecord,
    LedgerClaimCategory,
    MockContextAnalyst,
    RuleBasedContextAnalyst,
    evaluate_context_safely,
)
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ConfigError, StrategyError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_AS_OF = datetime(2026, 2, 1, 12, tzinfo=UTC)


def _ledger_with_mixed_evidence() -> EvidenceLedger:
    return EvidenceLedger(
        [
            EvidenceRecord(
                evidence_id="fact-1",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="bybit_candles",
                snapshot_id="snap-btc-001",
                published_at=_AS_OF - timedelta(hours=2),
                observed_at=_AS_OF - timedelta(hours=2),
                summary="Spot close broke above 24h consolidation range.",
                quantitative_data={"close_return_24h": Decimal("0.0420")},
            ),
            EvidenceRecord(
                evidence_id="rumor-1",
                category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
                source_name="social_rumor",
                source_url="https://example.invalid/rumor",
                published_at=_AS_OF - timedelta(minutes=20),
                observed_at=_AS_OF - timedelta(minutes=20),
                summary="Unverified whale rumor.",
            ),
            EvidenceRecord(
                evidence_id="future-1",
                category=LedgerClaimCategory.VERIFIED_FACT,
                source_name="bybit_candles",
                snapshot_id="snap-btc-future",
                published_at=_AS_OF + timedelta(hours=1),
                observed_at=_AS_OF + timedelta(hours=1),
                summary="Future post-horizon candle.",
            ),
        ]
    )


def _base_request(
    ledger: EvidenceLedger | None = None,
    *,
    quant_snapshot: dict[str, object] | None = None,
    timeout_seconds: Decimal = Decimal("5"),
) -> AnalysisRequest:
    snap: dict[str, object] = (
        quant_snapshot
        if quant_snapshot is not None
        else {
            "trend_score": Decimal("0.32"),
            "trend_direction": "bullish",
            "close_return_24h": Decimal("0.0420"),
            "allow_risk_on": True,
            "drawdown_halted": False,
        }
    )
    return AnalysisRequest(
        forecast_id="fc-p6g-001",
        as_of=_AS_OF,
        market=_BTC,
        timeframe=Timeframe.HOUR_1,
        horizon=timedelta(hours=24),
        thresholds={"down_below": Decimal("-0.02"), "up_above": Decimal("0.02")},
        quantitative_snapshot=snap,
        evidence_ledger=ledger or _ledger_with_mixed_evidence(),
        allowed_strategy_ids=("sma_cross", "donchian_breakout"),
        max_target_weight=Decimal("0.50"),
        risk_policy_version="policy-v1",
        timeout_seconds=timeout_seconds,
    )


def _valid_thesis_dict(
    *,
    cited_ids: list[str] | None = None,
    decision_kind: str = "SELECT_STRATEGY",
    strategy_id: str | None = "sma_cross",
    target_weight: str = "0.30",
    probabilities: dict[str, str] | None = None,
    claimed_metrics: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "summary": "Constructive momentum backed by verified 24h breakout volume.",
        "probabilities": probabilities or {"up": "0.55", "down": "0.20", "sideways": "0.25"},
        "scenarios": {
            "bull": {
                "name": "bull",
                "trigger_condition": "Hourly close above range high",
                "invalidation": "Close back inside 24h range",
                "implied_bias": "bullish",
            },
            "bear": {
                "name": "bear",
                "trigger_condition": "Breakdown below support",
                "invalidation": "Reclaim midpoint",
                "implied_bias": "bearish",
            },
            "sideways": {
                "name": "sideways",
                "trigger_condition": "Narrow volatility compression",
                "invalidation": "Confirmed directional breakout",
                "implied_bias": "neutral",
            },
        },
        "cited_evidence_ids": cited_ids if cited_ids is not None else ["fact-1"],
        "invalidation": "Break below prior swing low invalidates thesis",
        "decision_kind": decision_kind,
        "selected_strategy_id": strategy_id,
        "target_weight": target_weight,
        "entry_trigger": "Next closed 1h candle confirms trend alignment",
        "rationale": "Factual price action aligns with positive trend score.",
        "claimed_metrics": (
            claimed_metrics if claimed_metrics is not None else {"close_return_24h": "0.0420"}
        ),
    }


def test_rule_based_context_analyst_runs_offline_and_filters_rumors_and_future() -> None:
    req = _base_request()
    outcome = evaluate_context_safely(req, RuleBasedContextAnalyst())

    assert outcome.status is AnalystOutcomeStatus.ACCEPTED
    assert not outcome.abstained
    assert outcome.admissible_evidence_ids == ("fact-1",)
    assert {ex.record.evidence_id for ex in outcome.excluded_evidence} == {"rumor-1", "future-1"}
    assert outcome.forecast.decision.kind is DecisionKind.SELECT_STRATEGY
    assert outcome.forecast.decision.selected_strategy_id == "sma_cross"
    assert outcome.forecast.action_plan is not None
    assert outcome.forecast.action_plan.simulation_only is True
    assert len(outcome.forecast.scenarios) == 3


def test_zero_admissible_evidence_forces_safe_wait_abstention() -> None:
    only_blocked = EvidenceLedger(
        [
            EvidenceRecord(
                evidence_id="rumor-only",
                category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
                source_name="rumor_feed",
                source_url="https://example.invalid/r",
                published_at=_AS_OF - timedelta(minutes=10),
                observed_at=_AS_OF - timedelta(minutes=10),
                summary="Unverified rumor only.",
            )
        ]
    )
    req = _base_request(ledger=only_blocked)
    outcome = evaluate_context_safely(req, RuleBasedContextAnalyst())

    assert outcome.status is AnalystOutcomeStatus.ABSTAINED_NO_EVIDENCE
    assert outcome.abstained
    assert outcome.forecast.decision.kind is DecisionKind.WAIT
    assert outcome.forecast.decision.target_weight == Decimal("0")


def test_analyst_timeout_bad_schema_and_elapsed_budget_fallback_to_wait() -> None:
    req = _base_request(timeout_seconds=Decimal("1"))

    def _raise_timeout(_ctx: object) -> str:
        raise TimeoutError("simulated timeout")

    out_timeout = evaluate_context_safely(req, MockContextAnalyst(_raise_timeout))
    assert out_timeout.status is AnalystOutcomeStatus.ABSTAINED_ON_TIMEOUT
    assert out_timeout.forecast.decision.kind is DecisionKind.WAIT

    ticks = iter([100.0, 102.5])
    out_budget = evaluate_context_safely(
        req,
        MockContextAnalyst(json.dumps(_valid_thesis_dict())),
        monotonic_fn=lambda: next(ticks),
    )
    assert out_budget.status is AnalystOutcomeStatus.ABSTAINED_ON_TIMEOUT
    assert out_budget.forecast.decision.kind is DecisionKind.WAIT

    out_schema = evaluate_context_safely(req, MockContextAnalyst("{not valid json"))
    assert out_schema.status is AnalystOutcomeStatus.ABSTAINED_ON_SCHEMA_ERROR
    assert out_schema.forecast.decision.kind is DecisionKind.WAIT
    assert out_schema.raw_response_digest is not None


def test_hallucinated_rumor_citation_or_unknown_id_forces_wait_abstention() -> None:
    req = _base_request()
    seen_admissible: list[str] = []

    def _leak_hunter(ctx: object) -> dict[str, object]:
        seen_admissible.extend(rec.evidence_id for rec in ctx.admissible_evidence)  # type: ignore[attr-defined]
        return _valid_thesis_dict(cited_ids=["rumor-1"])

    out_rumor = evaluate_context_safely(req, MockContextAnalyst(_leak_hunter))
    assert seen_admissible == ["fact-1"]  # rumor & future never passed into LLM context
    assert out_rumor.status is AnalystOutcomeStatus.ABSTAINED_ON_EVIDENCE_ERROR
    assert out_rumor.forecast.decision.kind is DecisionKind.WAIT

    out_fake = evaluate_context_safely(
        req, MockContextAnalyst(_valid_thesis_dict(cited_ids=["fabricated-999"]))
    )
    assert out_fake.status is AnalystOutcomeStatus.ABSTAINED_ON_EVIDENCE_ERROR
    assert out_fake.forecast.decision.kind is DecisionKind.WAIT


def test_quantitative_contradiction_and_disallowed_strategy_force_wait_abstention() -> None:
    req = _base_request()

    contradicting_num = _valid_thesis_dict(claimed_metrics={"close_return_24h": "0.2500"})
    out_num = evaluate_context_safely(req, MockContextAnalyst(contradicting_num))
    assert out_num.status is AnalystOutcomeStatus.ABSTAINED_ON_QUANT_CONFLICT
    assert out_num.forecast.decision.kind is DecisionKind.WAIT

    halted_req = _base_request(
        quant_snapshot={
            "trend_score": Decimal("0.30"),
            "allow_risk_on": False,
            "drawdown_halted": True,
        }
    )
    out_halted = evaluate_context_safely(halted_req, MockContextAnalyst(_valid_thesis_dict()))
    assert out_halted.status is AnalystOutcomeStatus.ABSTAINED_ON_QUANT_CONFLICT
    assert out_halted.forecast.decision.kind is DecisionKind.WAIT

    bad_strat = _valid_thesis_dict(strategy_id="unapproved_magic_bot")
    out_policy = evaluate_context_safely(req, MockContextAnalyst(bad_strat))
    assert out_policy.status is AnalystOutcomeStatus.ABSTAINED_ON_POLICY_ERROR
    assert out_policy.forecast.decision.kind is DecisionKind.WAIT

    with pytest.raises(StrategyError):
        AnalysisRequest(
            forecast_id="bad",
            as_of=_AS_OF,
            market=_BTC,
            timeframe=Timeframe.HOUR_1,
            horizon=timedelta(hours=1),
            thresholds={"down_below": Decimal("-0.01"), "up_above": Decimal("0.01")},
            quantitative_snapshot={},
            evidence_ledger=req.evidence_ledger,
            allowed_strategy_ids=("nonexistent_strategy",),
        )


def test_optional_local_llm_adapter_works_with_local_http_mock_and_fails_safely_when_down() -> None:
    with pytest.raises(ConfigError, match="blocked"):
        OptionalLocalLLMContextAnalyst(endpoint_url="https://api.openai.com/v1/chat/completions")

    thesis_json = json.dumps(_valid_thesis_dict())

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            payload = json.dumps({"response": thesis_json}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        adapter = OptionalLocalLLMContextAnalyst(
            model_name="qwen2.5:local-test",
            endpoint_url=f"http://127.0.0.1:{port}/api/generate",
            timeout_seconds=3.0,
        )
        req = _base_request()
        outcome = evaluate_context_safely(req, adapter)
        assert outcome.status is AnalystOutcomeStatus.ACCEPTED
        assert outcome.forecast.model_version == "qwen2.5:local-test"
        assert outcome.forecast.decision.selected_strategy_id == "sma_cross"
    finally:
        server.shutdown()
        server.server_close()

    # Now port is closed -> must safely abstain with WAIT instead of raising!
    closed_outcome = evaluate_context_safely(req, adapter)
    assert closed_outcome.status is AnalystOutcomeStatus.ABSTAINED_ON_ADAPTER_ERROR
    assert closed_outcome.forecast.decision.kind is DecisionKind.WAIT
