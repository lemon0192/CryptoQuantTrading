import type {
  ApiErrorBody,
  AppMetadata,
  BacktestRunSummary,
  BlindSessionPayload,
  ChartFramePayload,
  CockpitPayload,
  ConnectionCheck,
  ConnectionsPayload,
  DashboardPayload,
  ExperimentSummary,
  PaperStatePayload,
  ResearchStatePayload,
  KoreaDisclosuresPayload,
  KoreaOpeningPayload,
  SelectionPayload,
  SituationCandleBar,
  SituationLiveChart,
  SituationLiveQuote,
  SituationRoomPayload,
  SnapshotChoice,
  SnapshotSummary,
  StrategyFormSpec,
  TaskRecord,
  UISettingsPayload,
} from "./types";
import type { ExerciseDesk, HoldingDesk, MarketExercise, ReportAnalysis, ReportsDesk } from "./deskTypes";
import type { CustomTheme, CustomThemeInput, ThemeBoard, ThemeInstrument, ThemeNote, ThemeNoteInput, ThemePeriod, ThemeRegion, ThemeSummary } from "./themeTypes";

export class ApiClientError extends Error {
  status: number;
  detail: string;
  recoverable: boolean;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.detail = body.detail;
    this.recoverable = body.recoverable;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  const text = await res.text();
  const parsed = text ? (JSON.parse(text) as unknown) : {};
  if (!res.ok) {
    const errBody = parsed as Partial<ApiErrorBody>;
    throw new ApiClientError(res.status, {
      message: errBody.message ?? `요청에 실패했어요 (HTTP ${res.status})`,
      detail: errBody.detail ?? "",
      recoverable: errBody.recoverable ?? true,
      code: errBody.code,
    });
  }
  return parsed as T;
}

export const api = {
  themeBoard: (region: ThemeRegion, period: ThemePeriod, signal?: AbortSignal) =>
    requestJson<ThemeBoard>(`/api/situation/themes?region=${region}&period=${period}`, { signal }),
  themeSummary: async ({ signal }: { signal: AbortSignal }) => {
    const data = await requestJson<ThemeSummary>("/api/situation/themes/summary", { signal });
    if (!data || ![data.gain, data.loss, data.funds, data.jobs].every(Array.isArray)) throw new Error("테마 요약 형식이 올바르지 않아요.");
    return data;
  },
  themeRefresh: () => requestJson<{ started: boolean }>("/api/situation/themes/refresh", { method: "POST" }),
  themeArchive: (at: string, signal?: AbortSignal) =>
    requestJson<ThemeBoard>(`/api/situation/themes/archive?at=${encodeURIComponent(at)}`, { signal }),
  themeSearch: (q: string, signal?: AbortSignal) =>
    requestJson<{ items: ThemeInstrument[]; status: "local" | "searched" | "unavailable" }>(`/api/situation/themes/search?q=${encodeURIComponent(q)}`, { signal }),
  saveTheme: (input: CustomThemeInput, id?: string) =>
    requestJson<CustomTheme>(`/api/situation/themes/custom${id ? `/${encodeURIComponent(id)}` : ""}`, { method: id ? "PUT" : "POST", body: JSON.stringify(input) }),
  themeNotes: (id: string, signal?: AbortSignal) =>
    requestJson<{ items: ThemeNote[] }>(`/api/situation/themes/${encodeURIComponent(id)}/notes`, { signal }),
  saveThemeNote: (id: string, input: ThemeNoteInput) =>
    requestJson<ThemeNote>(`/api/situation/themes/${encodeURIComponent(id)}/notes`, { method: "POST", body: JSON.stringify(input) }),
  getApp: () => requestJson<AppMetadata>("/api/app"),
  getDashboard: () => requestJson<DashboardPayload>("/api/dashboard"),
  getSettings: () => requestJson<UISettingsPayload>("/api/settings"),
  getConnections: () => requestJson<ConnectionsPayload>("/api/settings/connections"),
  checkConnection: (source: string) => requestJson<ConnectionCheck>("/api/settings/connections/check", {
    method: "POST",
    body: JSON.stringify({ source }),
  }),
  putSettings: (body: Partial<UISettingsPayload>) =>
    requestJson<UISettingsPayload>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  getSelection: () => requestJson<SelectionPayload>("/api/selection"),
  putSelection: (body: {
    selected_snapshot_id?: string;
    active_tab?: string;
    active_tab_index?: number;
    cockpit_mode?: boolean;
  }) =>
    requestJson<SelectionPayload>("/api/selection", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  getTask: (taskId: string) => requestJson<TaskRecord>(`/api/tasks/${encodeURIComponent(taskId)}`),
  cancelTask: (taskId: string) =>
    requestJson<TaskRecord>(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, { method: "POST" }),

  // 1. Catalog
  getSnapshots: () =>
    requestJson<{
      snapshots: SnapshotSummary[];
      snapshot_choices: SnapshotChoice[];
      selected_snapshot_id: string;
      quality_summary_text: string;
    }>("/api/catalog/snapshots"),
  getPresetRange: (days: number) =>
    requestJson<{ start: string; end: string }>(`/api/catalog/preset-range?days=${days}`),
  startQualityCheck: (body: { symbol: string; timeframe: string; start_iso: string; end_iso: string }) =>
    requestJson<{ task: TaskRecord }>("/api/catalog/quality", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  startCollectSnapshot: (body: {
    symbol: string;
    timeframe: string;
    start_iso: string;
    end_iso: string;
    allow_gaps: boolean;
  }) =>
    requestJson<{ task: TaskRecord }>("/api/catalog/collect", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  startSampleSnapshot: () =>
    requestJson<{ task: TaskRecord }>("/api/catalog/sample-snapshot", { method: "POST" }),
  previewSnapshot: (snapshotId: string, limit = 20) =>
    requestJson<{
      snapshot: Record<string, unknown>;
      rows: Array<Record<string, unknown>>;
      quality_summary_text: string;
    }>(`/api/catalog/snapshots/${encodeURIComponent(snapshotId)}/preview?limit=${limit}`),

  // 2. Backtest
  getStrategies: () =>
    requestJson<{
      strategies: Array<Record<string, unknown>>;
      strategy_forms: StrategyFormSpec[];
    }>("/api/backtest/strategies"),
  previewParameters: (strategyId: string, values: Record<string, unknown>) =>
    requestJson<{ valid: boolean; parameters_text: string; error: string }>(
      "/api/backtest/parameters-preview",
      {
        method: "POST",
        body: JSON.stringify({ strategy_id: strategyId, values }),
      },
    ),
  startBacktest: (body: {
    snapshot_id: string;
    strategy_id: string;
    values?: Record<string, unknown>;
    parameters_text?: string;
    max_weight: string;
    initial_cash: string;
    fee_bps: string;
    slippage_bps: string;
    include_stress: boolean;
  }) =>
    requestJson<{ task: TaskRecord }>("/api/backtest/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getBacktestRuns: () =>
    requestJson<{
      runs: BacktestRunSummary[];
      active_run_id: string;
      latest_summary: BacktestRunSummary | null;
      latest_trades: Array<Record<string, unknown>>;
    }>("/api/backtest/runs"),
  getBacktestRun: (runId: string) =>
    requestJson<{
      run_id: string;
      summary: BacktestRunSummary;
      trades: Array<Record<string, unknown>>;
    }>(`/api/backtest/runs/${encodeURIComponent(runId)}`),

  // 3. Charts
  getChartRun: (
    runId: string,
    maxBars = 1200,
    window?: { start?: number; end?: number },
  ) => {
    const params = new URLSearchParams({ max_bars: String(maxBars) });
    if (window?.start !== undefined) params.set("window_start", String(window.start));
    if (window?.end !== undefined) params.set("window_end", String(window.end));
    return requestJson<{
      run_id: string;
      summary: BacktestRunSummary;
      frame: ChartFramePayload;
    }>(`/api/charts/runs/${encodeURIComponent(runId)}?${params.toString()}`);
  },
  getComparison: (runIds?: string[]) => {
    const qs = runIds && runIds.length > 0 ? `?run_ids=${encodeURIComponent(runIds.join(","))}` : "";
    return requestJson<{ rows: BacktestRunSummary[]; warnings: string[] }>(
      `/api/charts/comparison${qs}`,
    );
  },

  // 4. Research
  getResearchState: () => requestJson<ResearchStatePayload>("/api/research/state"),
  getExperiments: () =>
    requestJson<{ experiments: ExperimentSummary[]; active_experiment_id: string }>(
      "/api/research/experiments",
    ),
  getExperimentDetail: (id: string) =>
    requestJson<Record<string, unknown>>(`/api/research/experiments/${encodeURIComponent(id)}`),
  archiveExperiment: (body: {
    run_id?: string;
    experiment_name: string;
    model_version?: string;
    prompt_version?: string;
  }) =>
    requestJson<{ task: TaskRecord }>("/api/research/experiments", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  addEvidence: (body: {
    summary: string;
    source_name: string;
    is_fact: boolean;
    source_url?: string;
  }) =>
    requestJson<ResearchStatePayload>("/api/research/evidence", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  runScenarios: (body: { forecast_id: string; trend_direction: string; symbol?: string }) =>
    requestJson<{ task: TaskRecord }>("/api/research/scenarios", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  reviseForecast: (body: { reason: string; decision_kind: string; weight_text: string }) =>
    requestJson<ResearchStatePayload>("/api/research/forecasts/active/revisions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  exportReports: (body: { run_id?: string; prefix?: string }) =>
    requestJson<{ task: TaskRecord }>("/api/research/exports", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // 5. Blind Replay
  getBlindSession: () => requestJson<BlindSessionPayload>("/api/blind/session"),
  startBlindSession: (body: {
    snapshot_id: string;
    initial_bars: number;
    blind_mode: boolean;
    blind_label: string;
  }) =>
    requestJson<BlindSessionPayload>("/api/blind/sessions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  lockBlindPrediction: (body: {
    forecast_id: string;
    up_prob: string;
    down_prob: string;
    flat_prob: string;
    invalidation: string;
    rationale: string;
  }) =>
    requestJson<BlindSessionPayload>("/api/blind/predictions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  revealNextBar: () =>
    requestJson<BlindSessionPayload>("/api/blind/reveal", { method: "POST" }),

  // 6. Paper Risk
  getPaperState: () => requestJson<PaperStatePayload>("/api/paper/state"),
  setPaperMode: (mode: string) =>
    requestJson<PaperStatePayload>("/api/paper/mode", {
      method: "PUT",
      body: JSON.stringify({ mode }),
    }),
  triggerEmergencyStop: (reason: string) =>
    requestJson<PaperStatePayload>("/api/paper/emergency-stop", {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  clearEmergencyStop: (operatorId = "human_risk_owner") =>
    requestJson<PaperStatePayload>("/api/paper/emergency-stop/clear", {
      method: "POST",
      body: JSON.stringify({ operator_id: operatorId }),
    }),
  stepPaper: (body: { snapshot_id: string; max_steps: number; simulated_lag_seconds: number }) =>
    requestJson<{ task: TaskRecord }>("/api/paper/step", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  simulateOutage: (sourceName: string, reason: string) =>
    requestJson<PaperStatePayload>("/api/paper/outage-simulation", {
      method: "POST",
      body: JSON.stringify({ source_name: sourceName, reason }),
    }),

  // 7. Macro Cockpit
  getCockpit: () => requestJson<CockpitPayload>("/api/cockpit"),
  setCockpitContext: (symbol: string, timeframe: string) =>
    requestJson<CockpitPayload>("/api/cockpit/context", {
      method: "PUT",
      body: JSON.stringify({ symbol, timeframe }),
    }),
  setCockpitFeedFilter: (domainFilter: string) =>
    requestJson<CockpitPayload>("/api/cockpit/feed-filter", {
      method: "PUT",
      body: JSON.stringify({ domain_filter: domainFilter }),
    }),
  setCockpitWeights: (w: { liquidity: number; diplomacy: number; news: number; market: number }) =>
    requestJson<CockpitPayload>("/api/cockpit/weights", {
      method: "PUT",
      body: JSON.stringify(w),
    }),
  setCockpitAutoWeight: (enabled: boolean) =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/auto-weight", {
      method: "PUT",
      body: JSON.stringify({ enabled }),
    }),
  refreshCockpitFeeds: () =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/feeds/refresh", { method: "POST" }),
  fetchCockpitCandles: () =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/candles/fetch", { method: "POST" }),
  addCockpitIntel: (body: {
    summary: string;
    domain: string;
    is_rumor: boolean;
    direction: string;
  }) =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/intel", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  configureCockpitLlm: (body: {
    provider: string;
    model_name: string;
    endpoint_url: string;
    llm_secret: string;
  }) =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/llm-config", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  askCopilot: (question: string) =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/copilot", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  recomputeCockpitVerdict: () =>
    requestJson<{ task: TaskRecord }>("/api/cockpit/verdict/recompute", { method: "POST" }),
  applyCockpitWeight: () =>
    requestJson<CockpitPayload>("/api/cockpit/apply-weight", { method: "POST" }),
  stepCockpitBar: () => requestJson<CockpitPayload>("/api/cockpit/step-bar", { method: "POST" }),
  toggleCockpitEmergency: () =>
    requestJson<CockpitPayload>("/api/cockpit/emergency-toggle", { method: "POST" }),

  // White House Situation Room (PDB)
  getSituation: () => requestJson<SituationRoomPayload>("/api/situation"),
  getSituationLiveQuote: (symbol: string, signal?: AbortSignal) =>
    requestJson<SituationLiveQuote>(`/api/situation/live-quote?symbol=${encodeURIComponent(symbol)}`, { signal }),
  generateSituationChartAnnotations: () =>
    requestJson<SituationRoomPayload>("/api/situation/chart/annotations", { method: "POST" }),
  getDeskReports: (signal?: AbortSignal) => requestJson<ReportsDesk>("/api/situation/desk/reports", { signal }),
  analyzeDeskReport: (slot: string) => requestJson<ReportAnalysis>("/api/situation/desk/reports/analysis", {
    method: "POST", body: JSON.stringify({ slot }),
  }),
  getDeskExercises: (signal?: AbortSignal) => requestJson<ExerciseDesk>("/api/situation/desk/exercises", { signal }),
  runDeskExercise: (input: { preset: string; symbol: string; timeframe: string }) => requestJson<MarketExercise>("/api/situation/desk/exercises", {
    method: "POST", body: JSON.stringify(input),
  }),
  startDeskDebate: (id: string) => requestJson<MarketExercise>(`/api/situation/desk/exercises/${encodeURIComponent(id)}/debate`, { method: "POST" }),
  getDeskHoldings: (signal?: AbortSignal) => requestJson<HoldingDesk>("/api/situation/desk/holdings", { signal }),
  saveDeskHolding: ({ symbol, quantity }: { symbol: string; quantity: string }) =>
    requestJson<HoldingDesk>(`/api/situation/desk/holdings/${encodeURIComponent(symbol)}`, { method: "PUT", body: JSON.stringify({ quantity }) }),
  removeDeskHolding: (symbol: string) => requestJson<HoldingDesk>(`/api/situation/desk/holdings/${encodeURIComponent(symbol)}`, { method: "DELETE" }),
  refreshDeskHoldings: () => requestJson<HoldingDesk>("/api/situation/desk/holdings/refresh", { method: "POST" }),
  getKoreaDisclosures: (symbol: string, refresh = false, signal?: AbortSignal) =>
    requestJson<KoreaDisclosuresPayload>(`/api/situation/korea/disclosures?symbol=${encodeURIComponent(symbol)}&refresh=${refresh}`, { signal }),
  getKoreaOpening: (refresh = false, signal?: AbortSignal) =>
    requestJson<KoreaOpeningPayload>(`/api/situation/korea/opening?refresh=${refresh}`, { signal }),
  getSituationDailyChart: (symbol: string, signal: AbortSignal) =>
    requestJson<{ candles: SituationCandleBar[]; origin: string }>(
      `/api/situation/chart/daily?symbol=${encodeURIComponent(symbol)}`, { signal },
    ),
  getSituationLiveChart: (symbol: string, interval: string, signal: AbortSignal) =>
    requestJson<SituationLiveChart>(
      `/api/situation/chart/live?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(interval)}`, { signal },
    ),
  setSituationContext: (symbol: string, timeframe: string) =>
    requestJson<SituationRoomPayload & { market_update_needed: boolean }>("/api/situation/context", {
      method: "PUT",
      body: JSON.stringify({ symbol, timeframe }),
    }),
  refreshContextMarket: (symbol: string, timeframe: string) =>
    requestJson<void>("/api/situation/context/market", {
      method: "POST",
      body: JSON.stringify({ symbol, timeframe }),
    }),
  setSituationWeights: (weights: {
    chart: number;
    anomaly: number;
    official: number;
    intel: number;
  }) =>
    requestJson<SituationRoomPayload>("/api/situation/weights", {
      method: "PUT",
      body: JSON.stringify(weights),
    }),
  refreshSituation: () =>
    requestJson<{ task: TaskRecord }>("/api/situation/refresh", { method: "POST" }),
  submitSituationIntel: (body: {
    raw_text: string;
    item_type: "official_remark" | "market_news" | "field_intel";
    speaker_name?: string;
    speaker_role?: string;
    source_name?: string;
    use_ai?: boolean;
  }) =>
    requestJson<SituationRoomPayload>("/api/situation/intel", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteSituationIntel: (intelId: string) =>
    requestJson<SituationRoomPayload>(
      `/api/situation/intel/${encodeURIComponent(intelId)}`,
      { method: "DELETE" },
    ),
  askSituationStaff: (question: string) =>
    requestJson<SituationRoomPayload>("/api/situation/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  generateSituationMemo: () =>
    requestJson<SituationRoomPayload>("/api/situation/memo", { method: "POST" }),
  lockInspectorateForecast: (body: { vip_stance?: string; horizon_bars?: number }) =>
    requestJson<SituationRoomPayload>("/api/situation/inspectorate/lock", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  gradeInspectorateForecasts: () =>
    requestJson<SituationRoomPayload>("/api/situation/inspectorate/grade", { method: "POST" }),
  approveInspectorateProposal: (body: {
    target_type: "weight_proposal" | "forecast_call";
    target_id: string;
    decision: "approved" | "deferred" | "rejected";
    vip_stance?: "none" | "up" | "flat" | "down";
    memo?: string;
  }) =>
    requestJson<SituationRoomPayload>("/api/situation/inspectorate/approve", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
