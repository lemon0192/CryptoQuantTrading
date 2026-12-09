import { useEffect, useRef, useState } from "react";
import {
  ColorType, LineStyle, TickMarkType, createChart, type AutoscaleInfoProvider, type IChartApi, type IPriceLine, type ISeriesApi,
  type ISeriesPrimitive, type ISeriesPrimitivePaneRenderer, type LogicalRange,
  type Time, type UTCTimestamp,
} from "lightweight-charts";
import type { FutureScenarioPayload, SituationCandleBar, SituationLiveQuote } from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";
import { formatMarketPrice } from "../utils/situationFormat";

type Stance = FutureScenarioPayload["stance"];
type PriceBand = { support: number; resistance: number };
const defaultBars = 24;
const zoomSteps = [2, 4, 8, 12, 24, 48, 96, 180];
const sessionDate = new Intl.DateTimeFormat("ko-KR", { timeZone: "UTC", dateStyle: "medium" });
const intradayDate = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "short", hourCycle: "h23" });
const intradayTicks = {
  [TickMarkType.Year]: new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", year: "numeric" }),
  [TickMarkType.Month]: new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "short" }),
  [TickMarkType.DayOfMonth]: new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric" }),
  [TickMarkType.Time]: new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }),
  [TickMarkType.TimeWithSeconds]: new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }),
};
const secondsDate = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", dateStyle: "medium", timeStyle: "medium", hourCycle: "h23" });
export interface ChartMarker { timestamp_ms: number; bullish: boolean }

function scenarioBand(series: ISeriesApi<"Candlestick">, colors: Record<Stance, string>) {
  let band: PriceBand | null = null;
  let selected: Stance = "neutral";
  let redraw: (() => void) | undefined;
  const renderer: ISeriesPrimitivePaneRenderer = {
    draw(target) {
      if (!band) return;
      // Read the same price transform the candles and native price lines use on every redraw.
      const upper = series.priceToCoordinate(band.resistance);
      const lower = series.priceToCoordinate(band.support);
      if (upper === null || lower === null) return;
      target.useMediaCoordinateSpace(({ context, mediaSize }) => {
        const clamp = (y: number) => Math.max(0, Math.min(y, mediaSize.height));
        const top = clamp(upper), bottom = clamp(lower);
        for (const [stance, from, to] of [
          ["bullish", 0, top], ["neutral", top, bottom], ["bearish", bottom, mediaSize.height],
        ] as const) {
          if (to <= from) continue;
          context.globalAlpha = stance === selected ? 0.19 : 0.035;
          context.fillStyle = colors[stance];
          context.fillRect(0, from, mediaSize.width, to - from);
        }
      });
    },
  };
  const views = [{ zOrder: () => "bottom" as const, renderer: () => renderer }];
  const primitive: ISeriesPrimitive = {
    attached: ({ requestUpdate }) => { redraw = requestUpdate; },
    detached: () => { redraw = undefined; },
    paneViews: () => views,
  };
  series.attachPrimitive(primitive);
  return {
    setBand: (value: PriceBand | null) => { band = value; redraw?.(); },
    select: (value: Stance) => { selected = value; redraw?.(); },
  };
}

interface ChartParts {
  chart: IChartApi;
  candles: ISeriesApi<"Candlestick">;
  volume: ISeriesApi<"Histogram">;
  zones: ReturnType<typeof scenarioBand>;
  colors: Record<Stance | "muted" | "accent" | "panel", string>;
  scope: string;
  count: number;
  liveLine: IPriceLine | null;
  lastBar: SituationCandleBar | null;
}

export function useBriefMarketChart({ history, scope, intraday, seconds = false, defaultVisible = defaultBars, markers, currency, support, resistance, threshold, selected, liveQuote }: {
  history: SituationCandleBar[];
  scope: string;
  intraday: boolean;
  /** Second bars: show seconds on the time axis and in the crosshair label. */
  seconds?: boolean;
  defaultVisible?: number;
  markers?: ChartMarker[];
  currency?: string;
  support?: number;
  resistance?: number;
  threshold?: number;
  selected: Stance;
  liveQuote?: SituationLiveQuote;
}) {
  const container = useRef<HTMLDivElement>(null);
  const parts = useRef<ChartParts>(null);
  const [visibleCount, setVisibleCount] = useState<number | null>(null);
  const theme = useWorkspaceStore((state) => state.settings.theme_variant);
  const count = history.length;
  const hasData = count > 0;

  useEffect(() => {
    const host = container.current;
    if (!host || !hasData || typeof ResizeObserver === "undefined" || typeof window.matchMedia !== "function") return;
    const css = getComputedStyle(host);
    const token = (name: string) => css.getPropertyValue(`--${name}`).trim();
    const colors = { bullish: token("bull"), bearish: token("bear"), neutral: token("warn"), muted: token("text-muted"), accent: token("accent"), panel: token("bg-panel") };
    const grid = token("border-subtle");
    const chart = createChart(host, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: token("bg-panel") }, textColor: token("text-secondary"), fontFamily: css.fontFamily, attributionLogo: true },
      grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      localization: { locale: "ko-KR" },
      rightPriceScale: { borderColor: grid, scaleMargins: { top: 0.1, bottom: 0.26 } },
      timeScale: { borderColor: grid, fixLeftEdge: true, fixRightEdge: true, lockVisibleTimeRangeOnResize: true },
      handleScroll: { vertTouchDrag: false },
    });
    const volume = chart.addHistogramSeries({ priceScaleId: "volume", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    const candles = chart.addCandlestickSeries({
      upColor: colors.bullish, wickUpColor: colors.bullish, downColor: colors.bearish, wickDownColor: colors.bearish,
      borderUpColor: colors.bullish, borderDownColor: colors.bearish, priceLineStyle: LineStyle.Dotted,
    });
    const zones = scenarioBand(candles, colors);
    parts.current = { chart, candles, volume, zones, colors, scope: "", count: 0, liveLine: null, lastBar: null };
    const scale = chart.timeScale();
    scale.subscribeVisibleLogicalRangeChange(updateCount);
    return () => {
      scale.unsubscribeVisibleLogicalRangeChange(updateCount);
      parts.current = null;
      chart.remove();
    };
    function updateCount(range: LogicalRange | null) {
      setVisibleCount(range ? Math.round(range.to - range.from + 1) : null);
    }
  }, [hasData, theme]);

  useEffect(() => {
    const current = parts.current;
    if (!current) return;
    const { chart, candles, volume, colors } = current;
    chart.applyOptions({
      timeScale: { timeVisible: intraday, secondsVisible: seconds, tickMarkFormatter: (time: Time, kind: TickMarkType) => (
        intraday && typeof time === "number" ? intradayTicks[kind].format(time * 1000) : null
      ) },
      localization: {
        priceFormatter: (price: number) => formatMarketPrice(price, currency),
        timeFormatter: (time: Time) => typeof time === "number" ? (seconds ? secondsDate : intraday ? intradayDate : sessionDate).format(time * 1000) : "",
      },
    });
    // A live chart re-sends its bars every poll: keep following the newest bar only if the reader was already there.
    const scale = chart.timeScale();
    const before = scale.getVisibleLogicalRange();
    const added = history.length - current.count;
    const follow = current.scope === scope && added > 0 && before !== null && before.to >= current.count - 1.5;
    // Delayed fill-in bars are drawn hollow so they are not mistaken for bars built from live executions.
    candles.setData(history.map(({ timestamp_ms, open, high, low, close, delayed }) => ({
      time: Math.floor(timestamp_ms / 1000) as UTCTimestamp, open, high, low, close,
      ...(delayed ? { color: colors.panel, borderColor: close >= open ? colors.bullish : colors.bearish } : {}),
    })));
    current.lastBar = history.at(-1) ?? null;
    current.count = history.length;
    volume.setData(history.map(({ timestamp_ms, volume: value, is_volume_spike }) => ({
      time: Math.floor(timestamp_ms / 1000) as UTCTimestamp,
      value: Number.isFinite(value) ? Math.max(0, value) : 0,
      color: is_volume_spike ? colors.accent : colors.muted,
    })));
    if (current.scope !== scope) {
      current.scope = scope;
      resetRange(chart, history.length, defaultVisible);
    } else if (follow && before) {
      scale.setVisibleLogicalRange({ from: before.from + added, to: before.to + added });
    }
  }, [history, scope, intraday, seconds, defaultVisible, currency, theme]);

  useEffect(() => {
    const current = parts.current;
    if (!current) return;
    const { candles, colors } = current;
    const known = new Set(history.map(({ timestamp_ms }) => Math.floor(timestamp_ms / 1000)));
    candles.setMarkers((markers ?? [])
      .map(({ timestamp_ms, bullish }) => ({ time: Math.floor(timestamp_ms / 1000), bullish }))
      .filter(({ time }) => known.has(time))
      .sort((a, b) => a.time - b.time)
      .map(({ time, bullish }) => ({
        time: time as UTCTimestamp, position: bullish ? "belowBar" as const : "aboveBar" as const,
        shape: "circle" as const, color: bullish ? colors.bullish : colors.bearish, size: 1,
      })));
  }, [markers, history, hasData, theme]);

  useEffect(() => {
    const current = parts.current;
    if (!current || !current.lastBar) return;
    const { candles, lastBar, colors } = current;
    if (current.liveLine) {
      try { candles.removePriceLine(current.liveLine); } catch { /* ignore */ }
      current.liveLine = null;
    }
    const time = Math.floor(lastBar.timestamp_ms / 1000) as UTCTimestamp;
    if (liveQuote?.status === "ok" && typeof liveQuote.price === "number" && Number.isFinite(liveQuote.price) && liveQuote.price > 0) {
      const livePrice = liveQuote.price;
      candles.update({
        time,
        open: lastBar.open,
        high: Math.max(lastBar.high, livePrice),
        low: Math.min(lastBar.low, livePrice),
        close: livePrice,
      });
      current.liveLine = candles.createPriceLine({
        price: livePrice,
        color: colors.accent,
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "실시간",
      });
    } else {
      candles.update({
        time,
        open: lastBar.open,
        high: lastBar.high,
        low: lastBar.low,
        close: lastBar.close,
      });
    }
  }, [liveQuote, history, hasData, theme]);

  useEffect(() => {
    const current = parts.current;
    if (!current) return;
    const { candles, colors, zones } = current;
    const levels: Array<{ price: number; title: string; color: string; lineStyle: LineStyle }> = [];
    if (support !== undefined && resistance !== undefined) {
      levels.push({ price: support, title: "지지선", color: colors.bearish, lineStyle: LineStyle.Solid });
      levels.push({ price: resistance, title: "저항선", color: colors.bullish, lineStyle: LineStyle.Solid });
      zones.setBand({ support, resistance });
    } else zones.setBand(null);
    if (threshold !== undefined && threshold !== support && threshold !== resistance) {
      levels.push({ price: threshold, title: "판단 변경", color: colors.neutral, lineStyle: LineStyle.Dashed });
    }
    const lines = levels.map((level) => candles.createPriceLine({ ...level, axisLabelVisible: true }));
    const autoscaleInfoProvider: AutoscaleInfoProvider = (original) => {
      const info = original();
      if (!info?.priceRange) return info;
      for (const level of levels) {
        info.priceRange.minValue = Math.min(info.priceRange.minValue, level.price);
        info.priceRange.maxValue = Math.max(info.priceRange.maxValue, level.price);
      }
      return info;
    };
    candles.applyOptions({ autoscaleInfoProvider });
    return () => { if (parts.current === current) lines.forEach((line) => candles.removePriceLine(line)); };
  }, [support, resistance, threshold, hasData, theme]);

  useEffect(() => { parts.current?.zones.select(selected); }, [selected, hasData, theme]);

  const visibleBars = visibleCount ?? Math.min(defaultVisible, count);
  const zoomIn = zoomSteps.filter((step) => step < visibleBars - 0.75).at(-1);
  const zoomOut = [...zoomSteps.filter((step) => step < count), count].find((step) => step > visibleBars + 0.75);

  function zoom(next: number | undefined) {
    const scale = parts.current?.chart.timeScale();
    const current = scale?.getVisibleLogicalRange();
    if (!scale || !current || next === undefined || count < 2) return;
    const span = Math.min(count, next) - 1;
    const from = Math.max(0, Math.min(count - 1 - span, current.to - span));
    scale.setVisibleLogicalRange({ from, to: from + span });
  }

  return {
    container, canZoomIn: count > 2 && zoomIn !== undefined, canZoomOut: count > 1 && zoomOut !== undefined,
    zoomIn: () => zoom(zoomIn), zoomOut: () => zoom(zoomOut),
    reset: () => { if (parts.current) resetRange(parts.current.chart, count, defaultVisible); },
  };
}

function resetRange(chart: IChartApi, count: number, visible: number) {
  const scale = chart.timeScale();
  if (count <= visible) scale.fitContent();
  else scale.setVisibleLogicalRange({ from: count - visible, to: count - 1 });
}
