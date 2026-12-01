"""Pydantic request schemas for the CryptoQuantTrading web API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SettingsUpdateRequest(BaseModel):
    theme_variant: str | None = None
    font_scale: float | None = None
    high_contrast: bool | None = None
    reduce_motion: bool | None = None
    active_tab: str | None = None
    sidebar_collapsed: bool | None = None


class SelectionUpdateRequest(BaseModel):
    selected_snapshot_id: str | None = None
    active_tab: str | None = None
    active_tab_index: int | None = None
    cockpit_mode: bool | None = None


class CatalogQualityRequest(BaseModel):
    symbol: str = Field(..., min_length=1)
    timeframe: str = Field(..., min_length=1)
    start_iso: str = Field(..., min_length=1)
    end_iso: str = Field(..., min_length=1)


class CatalogCollectRequest(CatalogQualityRequest):
    allow_gaps: bool = False


class ParametersPreviewRequest(BaseModel):
    strategy_id: str = Field(..., min_length=1)
    values: dict[str, Any] = Field(default_factory=dict)


class BacktestRunRequest(BaseModel):
    snapshot_id: str = Field(..., min_length=1)
    strategy_id: str = Field(..., min_length=1)
    values: dict[str, Any] | None = None
    parameters_text: str | None = None
    max_weight: str = "1"
    initial_cash: str = "10000"
    fee_bps: str = "10"
    slippage_bps: str = "5"
    include_stress: bool = False


class ArchiveExperimentRequest(BaseModel):
    run_id: str | None = None
    experiment_name: str = ""
    model_version: str = "rule-v1"
    prompt_version: str = "prompt-v1"


class EvidenceCreateRequest(BaseModel):
    summary: str = ""
    source_name: str = ""
    is_fact: bool | None = None
    category: str | None = None
    source_url: str = ""
    snapshot_id: str = ""
    evidence_id: str = ""
    published_at_iso: str = ""
    observed_at_iso: str = ""


class ScenarioRunRequest(BaseModel):
    forecast_id: str = ""
    as_of_iso: str = ""
    symbol: str = "BTCUSDT"
    trend_direction: str = "neutral"


class ForecastRevisionRequest(BaseModel):
    reason: str = ""
    decision_kind: str = "WAIT"
    strategy_id: str = ""
    weight_text: str = "0"
    revised_at_iso: str = ""


class ReportExportRequest(BaseModel):
    run_id: str | None = None
    prefix: str = "report"


class BlindStartRequest(BaseModel):
    snapshot_id: str = ""
    initial_bars: int = 4
    blind_mode: bool = True
    blind_label: str = "BLIND-ASSET-01"


class BlindPredictionRequest(BaseModel):
    forecast_id: str = ""
    up_prob: str = "0.4"
    down_prob: str = "0.3"
    flat_prob: str = "0.3"
    invalidation: str = ""
    rationale: str = ""


class PaperModeRequest(BaseModel):
    mode: str = Field(..., min_length=1)


class PaperEmergencyStopRequest(BaseModel):
    reason: str = "관리자 수동 비상 정지"


class PaperClearEmergencyRequest(BaseModel):
    operator_id: str = "human_risk_owner"


class PaperStepRequest(BaseModel):
    snapshot_id: str = ""
    max_steps: int = 1
    simulated_lag_seconds: int = 0


class PaperOutageRequest(BaseModel):
    source_name: str = "bybit_public"
    reason: str = "시뮬레이션 피드 지연"


class CockpitContextRequest(BaseModel):
    symbol: str
    timeframe: str


class CockpitFeedFilterRequest(BaseModel):
    domain_filter: str = "all"


class CockpitWeightsRequest(BaseModel):
    liquidity: int
    diplomacy: int
    news: int
    market: int


class CockpitAutoWeightRequest(BaseModel):
    enabled: bool


class CockpitIntelRequest(BaseModel):
    summary: str = ""
    domain: str = "news"
    is_rumor: bool = False
    direction: str = "neutral"


class CockpitLlmConfigRequest(BaseModel):
    provider: str = "fallback"
    model_name: str = ""
    endpoint_url: str = ""
    llm_secret: str = ""


class CockpitCopilotRequest(BaseModel):
    question: str = ""


class SituationContextRequest(BaseModel):
    symbol: str = Field(..., min_length=1)
    timeframe: str = Field(..., min_length=1)


class SituationWeightsRequest(BaseModel):
    chart: int = 25
    anomaly: int = 25
    official: int = 30
    intel: int = 20


class SituationIntelSubmitRequest(BaseModel):
    raw_text: str = ""
    item_type: str = "official_remark"
    speaker_name: str = ""
    speaker_role: str = ""
    source_name: str = ""
    use_ai: bool = True


class SituationAskRequest(BaseModel):
    question: str = ""


class InspectorateLockRequest(BaseModel):
    vip_stance: str = "none"
    horizon_bars: int = 24


class InspectorateApprovalRequest(BaseModel):
    target_type: str = "weight_proposal"
    target_id: str = ""
    decision: str = "approved"
    vip_stance: str = "none"
    memo: str = ""


class SituationWarGameRequest(BaseModel):
    scenario_prompt: str = ""


class SituationHoldingRequest(BaseModel):
    symbol: str = ""
    weight_pct: float = 10.0
    display_name: str = ""
    avg_price: str = ""
    memo: str = ""
