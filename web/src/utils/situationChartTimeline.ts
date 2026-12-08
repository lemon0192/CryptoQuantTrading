import type {
  EventStandbyItemPayload,
  KoreaDisclosuresPayload,
  SituationAnomalyEvent,
  SituationCandleBar,
  SituationIntelItemPayload,
} from "../api/types";

export type SituationChartEventKind = "anomaly" | "speech" | "news" | "rumor" | "disclosure" | "macro";

export interface SituationChartEvent {
  key: string;
  kind: SituationChartEventKind;
  kindLabel: string;
  title: string;
  summary: string;
  source: string;
  timestampMs: number | null;
  dateOnly: string | null;
  chartTimeSec: number | null;
  receivedAt: string | null;
  severity: string | null;
  isScheduled: boolean;
  isBullishFlow: boolean | null;
  price: number | null;
  volumeMultiple: number | null;
  url: string | null;
}

interface ParsedEventTime {
  timestampMs: number | null;
  dateOnly: string | null;
}

const oneDayMs = 24 * 60 * 60 * 1000;

export function parseSituationEventTime(value: string | null | undefined): ParsedEventTime {
  const text = value?.trim();
  if (!text) return { timestampMs: null, dateOnly: null };
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return { timestampMs: null, dateOnly: text };

  // A timestamp without a timezone is ambiguous. Do not interpret it using the
  // browser's local timezone and accidentally move the event to another candle.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2}|\sUTC)$/i.test(text);
  if (!hasZone) return { timestampMs: null, dateOnly: null };

  const normalized = text
    .replace(/\sUTC$/i, "Z")
    .replace(/^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})/, "$1T$2");
  const timestampMs = Date.parse(normalized);
  return Number.isFinite(timestampMs)
    ? { timestampMs, dateOnly: null }
    : { timestampMs: null, dateOnly: null };
}

function nearestCandleTime(
  parsed: ParsedEventTime,
  candles: SituationCandleBar[],
  daily: boolean,
): number | null {
  if (candles.length === 0) return null;
  const bars = [...candles]
    .filter((bar) => Number.isFinite(bar.timestamp_ms))
    .sort((a, b) => a.timestamp_ms - b.timestamp_ms);
  if (bars.length === 0) return null;

  if (parsed.dateOnly && daily) {
    const matchingDay = bars.find((bar) => new Date(bar.timestamp_ms).toISOString().slice(0, 10) === parsed.dateOnly);
    return matchingDay ? Math.floor(matchingDay.timestamp_ms / 1000) : null;
  }
  if (parsed.timestampMs === null) return null;

  const first = bars[0].timestamp_ms;
  const last = bars[bars.length - 1].timestamp_ms;
  if (parsed.timestampMs < first || parsed.timestampMs > last) return null;

  let low = 0;
  let high = bars.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (bars[middle].timestamp_ms < parsed.timestampMs) low = middle + 1;
    else high = middle;
  }

  const candidates = [bars[low - 1], bars[low]].filter((bar): bar is SituationCandleBar => Boolean(bar));
  const nearest = candidates.reduce((best, candidate) =>
    Math.abs(candidate.timestamp_ms - parsed.timestampMs!) < Math.abs(best.timestamp_ms - parsed.timestampMs!)
      ? candidate
      : best,
  );

  const intervals = bars.slice(1).map((bar, index) => bar.timestamp_ms - bars[index].timestamp_ms)
    .filter((interval) => interval > 0)
    .sort((a, b) => a - b);
  const medianInterval = intervals.length ? intervals[Math.floor(intervals.length / 2)] : oneDayMs;
  const tolerance = daily ? Math.max(medianInterval * 1.5, oneDayMs) : Math.max(medianInterval * 1.5, 60_000);
  if (Math.abs(nearest.timestamp_ms - parsed.timestampMs) > tolerance) return null;
  return Math.floor(nearest.timestamp_ms / 1000);
}

function event(
  row: Omit<SituationChartEvent, "chartTimeSec"> & { parsedTime?: ParsedEventTime },
  candles: SituationCandleBar[],
  daily: boolean,
): SituationChartEvent {
  const { parsedTime, ...value } = row;
  return {
    ...value,
    chartTimeSec: value.isScheduled ? null : nearestCandleTime(parsedTime ?? value, candles, daily),
  };
}

export function buildSituationChartTimeline(input: {
  anomalies: SituationAnomalyEvent[];
  intelligence: SituationIntelItemPayload[];
  disclosures?: KoreaDisclosuresPayload | null;
  scheduled: EventStandbyItemPayload[];
  candles: SituationCandleBar[];
  daily: boolean;
}): { events: SituationChartEvent[]; unplaced: SituationChartEvent[]; scheduled: SituationChartEvent[] } {
  const { anomalies, intelligence, disclosures, scheduled, candles, daily } = input;
  const actualEvents: SituationChartEvent[] = [];

  for (const item of anomalies) {
    const parsedTime = { timestampMs: item.timestamp_ms, dateOnly: null };
    actualEvents.push(event({
      key: `anomaly-${item.timestamp_ms}-${item.kind}`,
      kind: "anomaly",
      kindLabel: "이상 매매",
      title: item.kind_label,
      summary: item.explanation,
      source: "제2본부 이상 매매 감시",
      timestampMs: item.timestamp_ms,
      dateOnly: null,
      receivedAt: null,
      severity: item.severity,
      isScheduled: false,
      isBullishFlow: item.is_bullish_flow,
      price: item.price,
      volumeMultiple: item.volume_multiple,
      url: null,
      parsedTime,
    }, candles, daily));
  }

  for (const item of intelligence) {
    if (item.is_example) continue;
    const parsedTime = parseSituationEventTime(item.published_at);
    const sourceLooksMacro = /\bFRED\b|\bECOS\b|거시 지표|경제 통계/i.test(item.source_name);
    const kind: SituationChartEventKind = item.is_rumor || item.trust_tier === "tier3_rumor"
      ? "rumor"
      : sourceLooksMacro
        ? "macro"
        : item.item_type === "official_remark" ? "speech" : "news";
    actualEvents.push(event({
      key: `intel-${item.intel_id}`,
      kind,
      kindLabel: kind === "speech" ? "공식 발언" : kind === "rumor" ? "미확인 첩보" : kind === "macro" ? "거시 자료" : "보도",
      title: kind === "speech" ? item.speaker_name || item.surface_summary : item.surface_summary,
      summary: kind === "speech" ? item.surface_summary : item.cross_check_note || item.item_type_label,
      source: item.source_name || "출처 미제공",
      timestampMs: parsedTime.timestampMs,
      dateOnly: parsedTime.dateOnly,
      receivedAt: null,
      severity: item.trust_tier_label,
      isScheduled: false,
      isBullishFlow: null,
      price: null,
      volumeMultiple: null,
      url: null,
      parsedTime,
    }, candles, daily));
  }

  if (disclosures && disclosures.status !== "error") {
    for (const item of disclosures.items) {
      const parsedTime = parseSituationEventTime(item.published_at);
      actualEvents.push(event({
        key: `disclosure-${item.receipt}`,
        kind: "disclosure",
        kindLabel: "DART 공시",
        title: item.title,
        summary: `${item.category}${item.correction ? " · 정정 공시" : ""}${item.dilution_risk ? " · 희석 가능성 확인" : ""}`,
        source: "금융감독원 DART",
        timestampMs: parsedTime.timestampMs,
        dateOnly: parsedTime.dateOnly,
        receivedAt: disclosures.received_at,
        severity: null,
        isScheduled: false,
        isBullishFlow: null,
        price: null,
        volumeMultiple: null,
        url: item.url || null,
        parsedTime,
      }, candles, daily));
    }
  }

  const scheduledEvents = scheduled.map((item) => {
    const parsedTime = parseSituationEventTime(item.scheduled_utc);
    return event({
      key: `macro-${item.event_id}`,
      kind: "macro",
      kindLabel: "거시 일정",
      title: item.title_ko,
      summary: item.description_ko,
      source: "상황실 일정표",
      timestampMs: parsedTime.timestampMs,
      dateOnly: parsedTime.dateOnly,
      receivedAt: null,
      severity: item.impact,
      isScheduled: true,
      isBullishFlow: null,
      price: null,
      volumeMultiple: null,
      url: null,
      parsedTime,
    }, candles, daily);
  }).sort((a, b) => (a.timestampMs ?? 0) - (b.timestampMs ?? 0));

  const events = actualEvents.filter((item) => item.chartTimeSec !== null)
    .sort((a, b) => (b.timestampMs ?? 0) - (a.timestampMs ?? 0));
  const unplaced = actualEvents.filter((item) => item.chartTimeSec === null)
    .sort((a, b) => (b.timestampMs ?? 0) - (a.timestampMs ?? 0));
  return { events, unplaced, scheduled: scheduledEvents };
}

export function formatSituationChartEventTime(item: SituationChartEvent): string {
  if (item.dateOnly) return `${item.dateOnly} · 시각 미상`;
  if (item.timestampMs === null) return "시각 확인 안 됨";
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(item.timestampMs);
}
