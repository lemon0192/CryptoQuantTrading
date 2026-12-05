export type AnalysisMode = "baze_ai" | "rule_engine" | "offline_fallback" | "budget_fallback";

export interface ReportAnalysis { mode: AnalysisMode; summary: string; watch: string }

export interface ScheduledReport {
  id: string;
  kind: "kr_pre" | "us_pre" | "us_post" | "crypto_weekend";
  label: string;
  scheduled_at: string;
  created_at: string;
  status: "ready" | "partial" | "unavailable";
  missed: boolean;
  analysis: ReportAnalysis | null;
  headlines?: { title: string; source: string; published_at: string }[];
  observations: { symbol: string; observed_at: string; source: string | null; close: number | null; change_pct: number | null }[];
}

export interface ReportsDesk { reports: ScheduledReport[]; collecting: boolean; next_at: string | null; next_label: string | null }

export interface Debate {
  mode: AnalysisMode;
  created_at: string;
  bull_1: string;
  red_1: string;
  bull_2: string;
  red_2: string;
  verdict: string;
}

export interface MarketScore {
  posture: string;
  score: number;
  probabilities: {up: number; flat: number; down: number};
}

export interface MarketExercise {
  id: string;
  preset: string;
  title: string;
  status: "ready" | "unavailable";
  symbol: string;
  instrument_label: string;
  timeframe: string;
  created_at: string;
  known_at: string | null;
  channel: string;
  watch: string;
  baseline: MarketScore | null;
  hypothesis: MarketScore | null;
  desks: {name: string; baseline: number; hypothesis: number; note: string}[];
  market_note: string;
  reversal: string;
  red_team?: string;
  saved_observations?: boolean;
  debate: Debate | null;
}

export interface ExerciseDesk { presets: {id: string; title: string}[]; items: MarketExercise[] }

export interface Holding {
  symbol: string;
  label: string;
  currency: string;
  quantity: string;
  value: number | null;
  status: "missing" | "delayed" | "old";
  quote: { price: string; observed_at: string; received_at: string; source: string } | null;
  context: { label: string; scheduled_at: string; symbol: string; change_pct: number } | null;
  effect: string | null;
}

export interface HoldingDesk {
  items: Holding[];
  totals: { currency: string; value: number }[];
  options: { symbol: string; label: string }[];
  latest_exercise: string | null;
  refresh_failed?: string[];
}
