export type ThemeRegion = "all" | "kr" | "us";
export type ThemePeriod = "1d" | "1w" | "1m" | "3m" | "6m" | "1y" | "3y" | "5y";
export type MarketCode = "KS" | "KQ" | "US";
export interface Evidence { source: string; date: string; url: string; reason?: string }
export interface ThemeMatch { id: string; name: string; evidence: Evidence }
export interface ThemeInstrument {
  symbol: string; market: MarketCode; name: string; official_name: string | null; type: "stock" | "etf";
  industry: (Evidence & { label: string; code: string | null }) | null;
  themes: ThemeMatch[]; state: "verified" | "unclassified" | "review";
}
export interface ThemeMember extends ThemeInstrument {
  price: { change: number; relative: number; start: string; end: string; close: number | null; turnover: number | null; turnover_ratio: number | null } | null;
  stale: boolean; received: string | null; price_url: string | null;
}
export interface FundMonth { month: string; sales: number; redemptions: number; net: number; published: string; url: string }
export interface FundWindow {
  end: string; count: number; need: number; net: number | null; ratio: number | null; published: string; months: FundMonth[];
  saved_copy?: boolean;
  base: { month: string; assets: number; published: string; url: string } | null;
}
export interface ThemeFund {
  symbol: string; series: string; currency: "USD"; latest: FundWindow | null; selected: FundWindow | null;
  comparison: FundWindow | null; received: string | null; partial: boolean; saved_copy: boolean;
}
export interface CustomThemeInput { name: string; symbols: string[]; hidden: boolean }
export interface CustomTheme extends CustomThemeInput { id: string; version: number; at: string }
export interface ThemeNoteInput { text: string; date: string; url: string }
export interface ThemeNote extends ThemeNoteInput { id: string; saved: string }
export interface ThemeRow {
  id: string; name: string; parent: string | null; members: ThemeMember[];
  metrics: { total: number; count: number; ranked: boolean; change: number | null; relative: number | null; breadth: number | null; turnover_ratio: number | null };
  funds: ThemeFund[]; custom: CustomTheme | null; review: string | null;
  structure: { published: string; period: string; stage: string; region: string; source: string; text: string; url: string }[];
}
export interface ThemeBenchmark {
  name: string; end: string | null; expected: string; stale: boolean; failed: boolean; received: string | null; url: string | null;
}
export interface ThemeBoard {
  rows: ThemeRow[]; benchmarks: Partial<Record<MarketCode, ThemeBenchmark>>; jobs: string[]; failed: Record<string, number>;
  region: ThemeRegion; period: ThemePeriod; universe: number; observed: number; classified: number;
  customs: CustomTheme[]; archives: string[]; price_source: string; fund_source_url: string;
  funds: ThemeFund[];
}
export interface ThemeSummary {
  gain: { id: string; name: string; relative: number }[]; loss: ThemeSummary["gain"];
  funds: { id: string; symbol: string; latest: FundWindow; saved_copy: boolean }[]; month: string;
  jobs: string[]; benchmarks: ThemeBoard["benchmarks"]; observed: number;
}
