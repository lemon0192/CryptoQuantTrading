export type ThemeVariant = "dark_slate" | "light" | "beige" | "high_contrast";

export type WorkspaceTabId =
  | "data_catalog"
  | "backtest"
  | "charts"
  | "research"
  | "blind_replay"
  | "paper_risk";

export interface WorkspaceTabMeta {
  id: WorkspaceTabId;
  index: number;
  step_badge: string;
  short_label: string;
  label: string;
  shortcut: string;
  description: string;
  icon_name: string;
}

export interface ApiErrorBody {
  message: string;
  detail: string;
  recoverable: boolean;
  code?: string;
}

export interface TaskRecord {
  task_id: string;
  label: string;
  kind: string;
  status: "running" | "succeeded" | "failed" | "cancelled";
  percent: number;
  message: string;
  error: ApiErrorBody | null;
  result: Record<string, unknown> | null;
  created_at: string;
}

export interface AppMetadata {
  live_trading_enabled: false;
  simulation_only: true;
  simulation_banner_text: string;
  data_dir_path: string;
  workspace_tabs: WorkspaceTabMeta[];
  shortcut_hints: Array<{ keys: string; label: string }>;
  settings_load_warning: string | null;
}

export interface UISettingsPayload {
  theme_variant: ThemeVariant;
  font_scale: number;
  high_contrast: boolean;
  reduce_motion: boolean;
  active_tab: WorkspaceTabId;
  sidebar_collapsed: boolean;
  simulation_only: true;
}

export interface SelectionPayload {
  selected_snapshot_id: string;
  active_tab: WorkspaceTabId;
  active_tab_index: number;
  active_run_id: string;
  cockpit_mode: boolean;
}

export interface SnapshotSummary {
  snapshot_id: string;
  symbol: string;
  timeframe: string;
  row_count: number;
  missing_count: number;
  parquet_sha256: string;
  short_hash: string;
  created_at: string;
  start_ms: number;
  end_ms: number;
}

export interface SnapshotChoice {
  snapshot_id: string;
  symbol: string;
  timeframe: string;
  row_count: number;
  missing_count: number;
  short_id: string;
  display_label: string;
}

export interface CandleRow {
  open_ms: number;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  available_ms?: number;
}

export interface StrategyFieldSpec {
  key: string;
  label: string;
  default: number | string;
  help_text?: string;
  integer?: boolean;
  minimum?: number | string;
  maximum?: number | string;
  kind?: "int" | "decimal" | "str";
  min_value?: number | string;
  max_value?: number | string;
  step?: number | string;
  unit?: string;
  hint?: string;
}

export interface StrategyFormSpec {
  strategy_id: string;
  title: string;
  description: string;
  fields: StrategyFieldSpec[];
}

export interface BacktestRunSummary {
  run_id: string;
  snapshot_id: string;
  strategy_id: string;
  symbol: string;
  timeframe: string;
  initial_equity: string;
  final_equity: string;
  cumulative_return: string;
  cumulative_return_pct: string;
  max_drawdown: string;
  max_drawdown_pct: string;
  sharpe_ratio: string;
  sortino_ratio: string;
  win_rate: string;
  completed_trade_count: number;
  total_fees: string;
  net_pnl: string;
  candle_count: number;
  fill_count: number;
}

export interface RenderCandle {
  open_ms: number;
  open: number;
  high: number;
  low: number;
  close: number;
  bullish: boolean;
}

export interface RenderMarker {
  bar_pos: number;
  timestamp_ms: number;
  price: number;
  is_buy: boolean;
  fill_id: string;
  qty_text: string;
  price_text: string;
  fee_text: string;
}

export interface RenderPoint {
  x_pos: number;
  timestamp_ms: number;
  value: number;
  exact_text: string;
}

export interface ChartFramePayload {
  total_bars_available: number;
  window_start: number;
  window_end: number;
  candles: RenderCandle[];
  markers: RenderMarker[];
  equity_points: RenderPoint[];
  drawdown_points: RenderPoint[];
  min_price: number;
  max_price: number;
  min_equity: number;
  max_equity: number;
  max_drawdown_pct: number;
  latest_equity_text: string;
  max_drawdown_text: string;
  cumulative_return_text: string;
  blind_cutoff_applied: boolean;
  visible_until_iso: string;
}

export interface ExperimentSummary {
  experiment_id: string;
  experiment_name: string;
  strategy_id: string;
  strategy_version: string;
  snapshot_id: string;
  model_version: string | null;
  prompt_version: string | null;
  seed: number;
  spec_hash: string;
  result_digest: string;
  recorded_at: string;
  summary_line: string;
}

export interface EvidenceRow {
  evidence_id: string;
  category: string;
  source_name: string;
  summary: string;
  source_url: string;
  published_at: string;
  observed_at: string;
  admissible: boolean;
  exclusion_reason: string;
}

export interface ScenarioRow {
  name: string;
  trigger_condition: string;
  invalidation: string;
  implied_bias: string;
}

export interface RevisionRow {
  forecast_id: string;
  revision: number;
  as_of: string;
  decision_kind: string;
  target_weight: string;
  reason: string;
}

export interface ResearchStatePayload {
  active_experiment_id: string;
  active_experiment_detail: Record<string, unknown>;
  fact_evidence: EvidenceRow[];
  rumor_evidence: EvidenceRow[];
  scenario_rows: ScenarioRow[];
  revision_rows: RevisionRow[];
  analyst_status_text: string;
  active_forecast_id: string;
  suggested_forecast_id: string;
  suggested_experiment_name: string;
  last_export_files: Record<string, { filename: string; download_url: string }>;
}

export interface BlindSessionPayload {
  started: boolean;
  phase: string;
  masked_display: Record<string, unknown>;
  chart_frame: ChartFramePayload | null;
  sma_fast_text: string;
  sma_slow_text: string;
  predictions: Array<Record<string, unknown>>;
  scorecard: Record<string, unknown>;
}

export interface PaperStatePayload {
  wallet: Record<string, unknown>;
  health: Record<string, unknown>;
  decision_history: Array<Record<string, unknown>>;
  audit_records: Array<Record<string, unknown>>;
  coordinator_mode: string;
  mode_cards: Array<{ mode: string; title: string; description: string; selected: boolean }>;
  emergency_stop_active: boolean;
  emergency_status_text: string;
  live_order_controls_present: false;
}

export interface CockpitPayload {
  summary: Record<string, unknown>;
  feed_filter: string;
  feed_rows: Array<Record<string, unknown>>;
  copilot_history: Array<{ role: string; text: string }>;
  audit_logs: Array<{ status: string; time: string; detail: string }>;
  macro_pins: Array<Record<string, unknown>>;
  chart_frame: ChartFramePayload | null;
  live_trading_enabled: false;
}

export interface DashboardSnapshotPreview extends SnapshotChoice {
  latest_close?: number;
  change_pct?: number;
  candles: RenderCandle[];
}

export interface DashboardPayload {
  live_trading_enabled: false;
  simulation_only: true;
  snapshot_count: number;
  active_snapshot: DashboardSnapshotPreview | null;
  run_count: number;
  latest_run: BacktestRunSummary | null;
  recent_runs: BacktestRunSummary[];
  latest_chart_frame: ChartFramePayload | null;
  research: {
    experiment_count: number;
    fact_count: number;
    rumor_count: number;
    analyst_status_text: string;
    active_forecast_id: string;
  };
  blind: {
    started: boolean;
    phase: string;
    prediction_count: number;
    scorecard: Record<string, unknown>;
  };
  paper: {
    wallet: Record<string, unknown>;
    health: Record<string, unknown>;
    coordinator_mode: string;
    emergency_stop_active: boolean;
    emergency_status_text: string;
    recent_decisions: Array<Record<string, unknown>>;
    audit_count: number;
  };
  cockpit: {
    summary: Record<string, unknown>;
    recent_feeds: Array<Record<string, unknown>>;
  };
}

export interface IndicatorPoint {
  timestamp_ms: number;
  value: number;
}

export interface Desk1TechnicalPayload {
  latest_close: number;
  price_change_pct: number;
  sma_fast_period: number;
  sma_slow_period: number;
  sma_fast: number | null;
  sma_slow: number | null;
  rsi_14: number | null;
  channel_upper: number | null;
  channel_middle: number | null;
  channel_lower: number | null;
  channel_position_pct: number | null;
  support_price: number;
  resistance_price: number;
  trend_label: string;
  trend_detail: string;
  rsi_label: string;
  rsi_detail: string;
  channel_label: string;
  channel_detail: string;
  summary_line: string;
  technical_score: number;
  sma_fast_points: IndicatorPoint[];
  sma_slow_points: IndicatorPoint[];
  channel_upper_points: IndicatorPoint[];
  channel_lower_points: IndicatorPoint[];
  rsi_points: IndicatorPoint[];
}

export interface SituationAnomalyEvent {
  timestamp_ms: number;
  iso_time: string;
  kind: string;
  kind_label: string;
  severity: "관심" | "주의" | "경계" | string;
  is_bullish_flow: boolean;
  price: number;
  volume_multiple: number;
  price_change_pct: number;
  explanation: string;
}

export interface Desk2AnomalyPayload {
  alert_level: "평온" | "관심" | "주의" | "경계" | string;
  flow_bias_label: string;
  latest_volume_multiple: number;
  recent_anomaly_count: number;
  summary_line: string;
  flow_score: number;
  events: SituationAnomalyEvent[];
}

export interface SituationIntelItemPayload {
  intel_id: string;
  item_type: "official_remark" | "market_news" | "field_intel";
  item_type_label: string;
  domain: "liquidity" | "diplomacy" | "policy" | "market";
  domain_label: string;
  trust_tier: "tier1_official" | "tier2_credible" | "tier3_rumor";
  trust_tier_label: string;
  direction: "bullish" | "neutral" | "bearish";
  direction_label: string;
  impact_score: number;
  decay_pct?: number;
  speaker_name: string;
  speaker_role: string;
  source_name: string;
  published_at: string;
  surface_summary: string;
  hidden_context: string;
  is_example: boolean;
  is_rumor: boolean;
  cross_check_note: string;
}

export interface EvidenceLinkPayload {
  ref_id: string;
  category_label: string;
  title: string;
  reason: string;
  stance: "bullish" | "neutral" | "bearish" | string;
}

export interface Desk5VerificationPayload {
  pattern_code: string;
  pattern_title: string;
  alignment_status: string;
  summary_verdict: string;
  detail_explanation: string;
  official_score: number;
  intel_score: number;
  verified_count: number;
  official_count: number;
  quarantined_rumor_count: number;
  cross_adjustment: number;
  evidence_links?: EvidenceLinkPayload[];
}

export interface InvalidationWatchPayload {
  status: "safe" | "approaching" | "breached" | string;
  status_label: string;
  headline: string;
  detail: string;
  distance_pct: number;
  checked_closed_close: number;
  checked_bar_time: string;
  skipped_incomplete_bars: number;
}

export interface Desk6RedTeamPayload {
  dissent_headline: string;
  dissent_detail: string;
  blind_spots: string[];
  invalidation_price: number;
  invalidation_rule: string;
  invalidation_watch?: InvalidationWatchPayload;
  pattern_sample_count?: number | null;
  sample_sufficiency_warning?: string;
  confidence_cap_pct?: number | null;
  red_team_rules_triggered?: string[];
}

export interface DataFreshnessPayload {
  level: "fresh" | "aging" | "stale" | "seed" | string;
  label: string;
  stale_minutes: number;
  confidence_multiplier: number;
  extremes_suppressed: boolean;
  notice: string;
}

export interface FeedSourceStatusPayload {
  name: string;
  kind: string;
  status: "ok" | "cached" | "fallback" | "circuit_open" | "error" | "seed" | string;
  item_count: number;
  last_ok_at: string;
  message: string;
}

export interface TimeframeVotePayload {
  timeframe: string;
  label: string;
  stance: "bullish" | "neutral" | "bearish" | string;
  stance_label: string;
  score: number;
  closed_bars: number;
}

export interface TimeframeConsensusPayload {
  dominant_stance: "bullish" | "neutral" | "bearish" | string;
  aligned_count: number;
  total_count: number;
  summary_line: string;
  votes: TimeframeVotePayload[];
}

export interface AiStatsPayload {
  configured: boolean;
  daily_used: number;
  daily_limit: number;
  budget_exhausted: boolean;
  cache_hits: number;
  fast_model: string;
  reasoning_model: string;
  tier_policy?: Array<{ tier: string; label: string; cost: string; scope: string }>;
}

export interface PeriodicReportPayload {
  report_id: string;
  slot_key: string;
  slot_label: string;
  scheduled_for_utc: string;
  generated_at_utc: string;
  is_missed_catchup: boolean;
  symbol: string;
  posture_level: number;
  headline: string;
  summary: string;
}

export interface HoldingExposurePayload {
  holding_id: string;
  symbol: string;
  display_name: string;
  weight_pct: number;
  risk_level: string;
  impact_summary: string;
  action_hint: string;
}

export interface WarGameResultPayload {
  scenario_prompt: string;
  is_simulation: boolean;
  isolation_notice: string;
  baseline_posture_level: number;
  simulated_posture_level: number;
  simulated_posture_label: string;
  simulated_up_pct: number;
  simulated_flat_pct: number;
  simulated_down_pct: number;
  desk_impacts: string[];
  recommended_contingency: string;
}

export interface StaffDebatePayload {
  symbol: string;
  generated_at_utc: string;
  mode: string;
  turns: Array<{ round_no: number; speaker: string; stance: string; argument: string }>;
  winner_stance: string;
  verdict_headline: string;
  action_guideline: string;
}

export interface NewsClusterPayload {
  cluster_id: string;
  representative_id: string;
  representative_title: string;
  domain: string;
  direction: string;
  item_ids: string[];
  duplicate_count: number;
}

export interface FutureScenarioPayload {
  code: string;
  title: string;
  stance: "bullish" | "neutral" | "bearish";
  probability_pct: number;
  trigger_condition: string;
  target_zone: string;
  vip_action: string;
  invalidation_line: string;
}

export interface BriefingWeightsPayload {
  chart: number;
  anomaly: number;
  official: number;
  intel: number;
}

export interface PresidentBriefPayload {
  symbol: string;
  timeframe: string;
  posture_level: number;
  posture_label: string;
  posture_tag: string;
  composite_score: number;
  up_prob_pct: number;
  flat_prob_pct: number;
  down_prob_pct: number;
  vip_summary: {
    essence: string;
    crosscheck: string;
    directive: string;
  };
  desk1_technical: Desk1TechnicalPayload;
  desk2_anomaly: Desk2AnomalyPayload;
  desk3_official_remarks: SituationIntelItemPayload[];
  desk4_all_intel: SituationIntelItemPayload[];
  desk5_verification: Desk5VerificationPayload;
  desk6_red_team: Desk6RedTeamPayload;
  scenarios: FutureScenarioPayload[];
  weights: BriefingWeightsPayload;
  freshness?: DataFreshnessPayload;
}

export interface SituationCandleBar {
  timestamp_ms: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  bullish: boolean;
  is_volume_spike: boolean;
}

export interface SituationQaMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  symbol: string;
  timeframe: string;
  source_mode: string;
  created_at: string;
}

export interface InstrumentSpecPayload {
  symbol: string;
  display_name_ko: string;
  asset_class: string;
  asset_class_label: string;
  theater: string;
  theater_label: string;
  venue: string;
  currency: string;
  calendar_code: string;
  tick_size: string;
  lot_size: string;
}

export interface SessionStatusPayload {
  calendar_code: string;
  state: string;
  state_label: string;
  is_trading_active: boolean;
  is_regular: boolean;
  local_timezone: string;
  local_time_str: string;
  kst_time_str: string;
  as_of_utc: string;
  holiday_name?: string;
  early_close_reason?: string;
}

export interface TheaterSessionPayload extends SessionStatusPayload {
  theater: string;
  theater_label: string;
  is_delayed?: boolean;
}

export interface EventStandbyItemPayload {
  event_id: string;
  category: string;
  title_ko: string;
  impact: string;
  scheduled_utc: string;
  scheduled_kst: string;
  hours_until: number;
  is_standby: boolean;
  description_ko: string;
}

export interface EventStandbyPayload {
  is_standby: boolean;
  standby_label: string;
  widen_scenario_dispersion: boolean;
  standby_events: EventStandbyItemPayload[];
  next_event: EventStandbyItemPayload | null;
}

export interface VipAgendaItemPayload {
  agenda_id: string;
  tag: string;
  title: string;
  detail: string;
  tone: string;
}

export interface CrossMarketPayload {
  coupling: {
    regime: string;
    regime_label: string;
    correlation: number;
    btc_change_pct: number;
    qqq_change_pct: number;
    breakdown_detected: boolean;
    summary_line: string;
  };
  headwind: {
    headwind_active: boolean;
    us10y_level: number | null;
    us10y_change_bp: number;
    dxy_level: number | null;
    dxy_change_pct: number;
    status_label: string;
    summary_line: string;
  };
  kimchi_premium: {
    premium_pct: number | null;
    status_label: string;
    tone: string;
    summary_line: string;
  };
  vip_agendas: VipAgendaItemPayload[];
}

export interface InspectorateDeskScorecardPayload {
  desk_key: string;
  desk_label: string;
  judged_count: number;
  hit_count: number;
  hit_rate_pct: number | null;
  current_weight: number;
  suggested_weight: number;
}

export interface InspectorateWeightProposalPayload {
  proposal_id: string;
  has_changes: boolean;
  current_weights: Record<string, number>;
  suggested_weights: Record<string, number>;
  rationale: string;
  status: "pending" | "approved" | "deferred" | "rejected" | string;
}

export interface InspectorateMissPayload {
  forecast_id: string;
  symbol: string;
  timeframe: string;
  issued_at_utc: string;
  brier_score: number;
  realized_return_pct: number;
  miss_root_cause: string;
}

export interface InspectorateApprovalPayload {
  approval_id: string;
  target_type: string;
  target_id: string;
  decision: "approved" | "deferred" | "rejected" | string;
  vip_stance: "none" | "up" | "flat" | "down" | string;
  memo: string;
  created_at_utc: string;
}

export interface InspectorateForecastRowPayload {
  forecast_id: string;
  symbol: string;
  timeframe: string;
  theater: string;
  pattern_code: string;
  issued_at_utc: string;
  expires_at_utc: string;
  horizon_bars: number;
  anchor_close: number;
  up_prob_pct: number;
  flat_prob_pct: number;
  down_prob_pct: number;
  predicted_top: string;
  posture_level: number;
  vip_stance: string;
  integrity_ok: boolean;
  grading: {
    realized_outcome: string;
    realized_close: number;
    realized_return_pct: number;
    brier_score: number;
    is_hit: boolean;
    vip_hit: boolean | null;
    miss_root_cause: string;
  } | null;
}

export interface InspectorateReportPayload {
  period_label: string;
  total_issued: number;
  graded_count: number;
  pending_count: number;
  hit_rate_pct: number | null;
  avg_brier_score: number | null;
  brier_skill_vs_uniform: number | null;
  vip_judged_count: number;
  vip_hit_rate_pct: number | null;
  top_misses: InspectorateMissPayload[];
  desk_scorecards: InspectorateDeskScorecardPayload[];
  weight_proposal: InspectorateWeightProposalPayload;
  recent_forecasts: InspectorateForecastRowPayload[];
  approvals: InspectorateApprovalPayload[];
}

export interface DisclosureRecordPayload {
  disclosure_id: string;
  symbol: string;
  company_name: string;
  source: string;
  source_label: string;
  form_type: string;
  title: string;
  summary: string;
  published_at_utc: string;
  available_at_utc: string;
  trust_tier: string;
  trust_tier_label: string;
  category: string;
  category_label: string;
  direction: string;
  impact_score: number;
  is_dilution: boolean;
  is_insider_sell: boolean;
  url: string;
  is_example: boolean;
}

export interface KrSupplyPayload {
  symbol: string;
  regime: string;
  regime_label: string;
  severity: string;
  score: number;
  fx_foreign_outflow_alert: boolean;
  summary_line: string;
  foreign_net_krw_100m: number;
  institution_net_krw_100m: number;
  retail_net_krw_100m: number;
  short_ratio_pct: number;
  credit_balance_change_pct: number;
  usdkrw_change_pct: number;
  is_example: boolean;
}

export interface CrossCheckFindingPayload {
  code: string;
  key: string;
  title: string;
  triggered: boolean;
  tone: string;
  detail: string;
}

export interface UsToKrPreOpenBriefPayload {
  headline: string;
  us_session_summary: string;
  kr_outlook_tone: string;
  key_watchpoints: string[];
  generated_at_utc: string;
}

export interface MarketOverviewSymbolPayload {
  symbol: string;
  label: string;
  price: number;
  currency: string;
  change_pct: number;
  active: boolean;
}

export interface MarketOverviewPayload {
  theater: string;
  title: string;
  benchmark_symbol: string;
  benchmark_label: string;
  benchmark_price: number;
  benchmark_currency: string;
  benchmark_change_pct: number;
  tone: "bull" | "bear" | "neutral" | string;
  session_label: string;
  is_trading_active: boolean;
  active: boolean;
  summary_line: string;
  symbols: MarketOverviewSymbolPayload[];
}

export interface SituationRoomPayload {
  live_trading_enabled: false;
  simulation_only: true;
  symbol: string;
  symbol_label: string;
  supported_symbols: Array<{ value: string; label: string }>;
  timeframe: string;
  timeframe_label: string;
  supported_timeframes: Array<{ value: string; label: string }>;
  theater?: string;
  theater_label?: string;
  instrument?: InstrumentSpecPayload;
  session_status?: SessionStatusPayload;
  theater_sessions?: TheaterSessionPayload[];
  market_overviews?: MarketOverviewPayload[];
  is_delayed?: boolean;
  event_standby?: EventStandbyPayload;
  cross_market?: CrossMarketPayload;
  disclosures?: DisclosureRecordPayload[];
  kr_supply?: KrSupplyPayload;
  cross_checks_7_12?: CrossCheckFindingPayload[];
  kr_preopen_brief?: UsToKrPreOpenBriefPayload;
  periodic_reports?: PeriodicReportPayload[];
  missed_report_count?: number;
  holdings_exposure?: HoldingExposurePayload[];
  last_war_game?: WarGameResultPayload | null;
  last_debate?: StaffDebatePayload | null;
  news_clusters?: NewsClusterPayload[];
  inspectorate?: InspectorateReportPayload;
  data_origin: string;
  data_origin_label: string;
  market_venue?: string;
  last_refreshed_at: string;
  ai_enabled: boolean;
  ai_stats?: AiStatsPayload;
  feed_warnings: string[];
  source_statuses?: FeedSourceStatusPayload[];
  brief_delta?: string;
  timeframe_consensus?: TimeframeConsensusPayload;
  brief: PresidentBriefPayload;
  chart_series: {
    candles: SituationCandleBar[];
  };
  executive_memo: string;
  qa_messages: SituationQaMessage[];
}
