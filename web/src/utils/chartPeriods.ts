import type { SituationCandleBar } from "../api/types";

export type CalendarPeriod = "day" | "week" | "month";

const dayMs = 86_400_000;

export function groupDailyBars(source: SituationCandleBar[], period: CalendarPeriod): SituationCandleBar[] {
  if (period === "day") return source;
  const groups = new Map<number, SituationCandleBar>();
  for (const bar of source) {
    const date = new Date(bar.timestamp_ms);
    const day = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate());
    const key = period === "week" ? day - ((date.getUTCDay() + 6) % 7) * dayMs
      : Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1);
    const volume = Number.isFinite(bar.volume) ? Math.max(0, bar.volume) : 0;
    const current = groups.get(key);
    if (!current) {
      groups.set(key, { ...bar, timestamp_ms: key, volume, is_volume_spike: false });
    } else {
      current.high = Math.max(current.high, bar.high);
      current.low = Math.min(current.low, bar.low);
      current.close = bar.close;
      current.volume += volume;
      current.bullish = current.close >= current.open;
    }
  }
  return [...groups.values()];
}
