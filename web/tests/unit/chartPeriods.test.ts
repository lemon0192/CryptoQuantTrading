import { describe, expect, it } from "vitest";
import type { SituationCandleBar } from "../../src/api/types";
import { groupDailyBars } from "../../src/utils/chartPeriods";

function bar(date: string, open: number, high: number, low: number, close: number, volume: number): SituationCandleBar {
  return { timestamp_ms: Date.parse(date), open, high, low, close, volume, bullish: close >= open, is_volume_spike: true };
}

describe("groupDailyBars", () => {
  const candles = [
    bar("2026-11-27", 11, 14, 9, 12, 5),
    bar("2026-11-30", 12, 17, 11, 16, 7),
    bar("2026-12-01", 16, 19, 15, 17, 8),
  ];

  it("starts weeks on Monday and combines market candles across month boundaries", () => {
    const week = groupDailyBars(candles, "week");
    expect(week.map(({ timestamp_ms }) => timestamp_ms)).toEqual([Date.parse("2026-11-23"), Date.parse("2026-11-30")]);
    expect(week[1]).toMatchObject({ open: 12, high: 19, low: 11, close: 17, volume: 15, is_volume_spike: false });
    expect(candles[1].close).toBe(16);
  });

  it("keeps calendar months separate and doesn't invent missing sessions", () => {
    const month = groupDailyBars(candles, "month");
    expect(month.map(({ timestamp_ms }) => timestamp_ms)).toEqual([Date.parse("2026-11-01"), Date.parse("2026-12-01")]);
    expect(month[0]).toMatchObject({ open: 11, high: 17, low: 9, close: 16, volume: 12 });
    expect(groupDailyBars(candles, "day")).toEqual(candles);
  });
});
