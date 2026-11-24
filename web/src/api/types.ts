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
  kind: "int" | "decimal" | "str";
  default: number | string;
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
