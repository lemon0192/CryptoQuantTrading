import type { FundWindow, ThemeFund, ThemePeriod } from "../api/themeTypes";

const signed = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2, minimumFractionDigits: 2, signDisplay: "exceptZero" });
const numbers = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 1 });
const kst = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" });
const month = new Intl.DateTimeFormat("ko-KR", { timeZone: "UTC", year: "numeric", month: "long" });
export const themePeriods: readonly { id: ThemePeriod; name: string }[] = [
  { id: "1d", name: "1일" }, { id: "1w", name: "1주" }, { id: "1m", name: "1개월" }, { id: "3m", name: "3개월" },
  { id: "6m", name: "6개월" }, { id: "1y", name: "1년" }, { id: "3y", name: "3년" }, { id: "5y", name: "5년" },
];
export const marketName = { KS: "코스피", KQ: "코스닥", US: "미국 상장" };
export const signedValue = (value: number | null, unit = "%") => value == null ? "—" : `${signed.format(value)}${unit}`;
export const tone = (value: number | null) => (value ?? 0) > 0 ? "theme-positive" : (value ?? 0) < 0 ? "theme-negative" : "";
export const quantity = (value: number) => numbers.format(value);
export const marketMoney = (value: number, currency: "USD" | "KRW") => new Intl.NumberFormat("ko-KR", { style: "currency", currency }).format(value);
export const timestamp = (value: string | null) => value ? `${kst.format(new Date(value))} (한국 시간)` : "수신 기록 없음";
export const monthName = (value: string) => month.format(new Date(value + "T00:00:00Z"));
export const usd = (value: number | null) => value == null ? "—" : Math.abs(value) >= 1e8
  ? `${value > 0 ? "+" : "−"}${quantity(Math.abs(value) / 1e8)}억 달러`
  : new Intl.NumberFormat("ko-KR", { style: "currency", currency: "USD", maximumFractionDigits: 0, signDisplay: "exceptZero" }).format(value);
export const flowWindow = (fund: ThemeFund, period: ThemePeriod): FundWindow | null =>
  period === "1d" || period === "1w" ? fund.latest : fund.selected;
