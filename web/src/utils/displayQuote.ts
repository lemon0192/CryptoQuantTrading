import type { SituationLiveQuote, SituationRoomPayload } from "../api/types";

export interface DisplayQuote {
  /** A real (non-example) analyzed bar exists, so a price may be shown. */
  hasPrice: boolean;
  hasLiveQuote: boolean;
  hasLivePrice: boolean;
  price: number | null;
  currency: string | undefined;
  /** Fractional change (0.01 = 1%), or null when it cannot be computed. */
  change: number | null;
  changeIsLive: boolean;
  isDelayed: boolean;
  isExample: boolean;
}

/**
 * Decide which price the UI may present as the current one.
 * Example (seed) candles and unavailable data never yield a price.
 */
export function resolveDisplayQuote(
  data: SituationRoomPayload,
  liveQuote: SituationLiveQuote | undefined,
  liveSyncEnabled: boolean,
): DisplayQuote {
  const latestBar = data.chart_series.candles.at(-1);
  const previousBar = data.chart_series.candles.at(-2);
  const isExample = data.data_origin === "SEED" || data.brief.freshness?.level === "seed";
  const hasPrice = latestBar !== undefined && Number.isFinite(new Date(latestBar.timestamp_ms).getTime()) &&
    Number.isFinite(latestBar.close) && !isExample && data.data_origin !== "UNAVAILABLE";
  const hasLiveQuote = liveSyncEnabled && liveQuote?.status === "ok" && typeof liveQuote.price === "number" &&
    Number.isFinite(liveQuote.price) && liveQuote.price > 0 && data.data_origin !== "UNAVAILABLE";
  const hasLivePrice = hasPrice && hasLiveQuote;
  const price = hasLivePrice ? liveQuote!.price! : (hasPrice ? latestBar!.close : null);

  const liveChange = hasLivePrice && typeof liveQuote?.change_pct === "number" && Number.isFinite(liveQuote.change_pct)
    ? liveQuote.change_pct / 100
    : null;
  const barChange = hasPrice && price !== null && previousBar && Number.isFinite(previousBar.close) && previousBar.close !== 0
    ? (price - previousBar.close) / Math.abs(previousBar.close)
    : null;

  return {
    hasPrice,
    hasLiveQuote,
    hasLivePrice,
    price,
    currency: (hasLivePrice && liveQuote?.currency) || data.instrument?.currency,
    change: liveChange ?? barChange,
    changeIsLive: liveChange !== null,
    // A live broker or exchange price replaces the delayed daily bar; only the US live source is itself delayed.
    isDelayed: hasLivePrice ? data.theater === "us_equity" : data.is_delayed || data.data_origin === "DELAYED",
    isExample,
  };
}

export const signedPercent = new Intl.NumberFormat("ko-KR", {
  style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero",
});
