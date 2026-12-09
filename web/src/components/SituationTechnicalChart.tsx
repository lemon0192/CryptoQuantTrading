import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type LogicalRange,
  type MouseEventParams,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type {
  Desk1TechnicalPayload,
  SituationChartAnnotation,
  SituationLiveQuote,
  SituationCandleBar,
} from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";
import { formatMarketPrice } from "../utils/situationFormat";
import type { SituationChartEvent } from "../utils/situationChartTimeline";

function readToken(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

interface Props {
  symbol: string;
  timeframeLabel: string;
  candles: SituationCandleBar[];
  currency?: string;
  daily: boolean;
  desk1: Desk1TechnicalPayload;
  annotations?: SituationChartAnnotation[];
  timelineEvents: SituationChartEvent[];
  liveQuote?: SituationLiveQuote;
  selectedEventKey?: string | null;
  onSelectEvent?: (event: SituationChartEvent) => void;
}

export function SituationTechnicalChart({
  symbol,
  timeframeLabel,
  candles,
  currency,
  daily,
  desk1,
  annotations = [],
  timelineEvents,
  liveQuote,
  selectedEventKey,
  onSelectEvent,
}: Props) {
  const priceRef = useRef<HTMLDivElement | null>(null);
  const volumeRef = useRef<HTMLDivElement | null>(null);
  const rsiRef = useRef<HTMLDivElement | null>(null);
  const candleSeriesRef = useRef<ReturnType<IChartApi["addCandlestickSeries"]> | null>(null);
  const annotationLinesRef = useRef<IPriceLine[]>([]);
  const priceChartRef = useRef<IChartApi | null>(null);
  const lastCandleRef = useRef<SituationCandleBar | null>(null);
  const liveQuoteLineRef = useRef<IPriceLine | null>(null);
  const timelineEventsRef = useRef(timelineEvents);
  const onSelectEventRef = useRef(onSelectEvent);
  const selectedEventKeyRef = useRef(selectedEventKey);
  const [chartInstance, setChartInstance] = useState(0);
  const theme = useWorkspaceStore((s) => s.settings.theme_variant);

  useEffect(() => { timelineEventsRef.current = timelineEvents; }, [timelineEvents]);
  useEffect(() => { onSelectEventRef.current = onSelectEvent; }, [onSelectEvent]);
  useEffect(() => { selectedEventKeyRef.current = selectedEventKey; }, [selectedEventKey]);

  useEffect(() => {
    const priceEl = priceRef.current;
    const volEl = volumeRef.current;
    const rsiEl = rsiRef.current;
    if (
      !priceEl ||
      !volEl ||
      !rsiEl ||
      candles.length === 0 ||
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return;
    }

    const bg = readToken("--bg-surface", "#0d1522");
    const text = readToken("--text-secondary", "#a8b9cf");
    const grid = readToken("--border-subtle", "#22334d");
    const bull = readToken("--bull", "#10b981");
    const bear = readToken("--bear", "#f43f5e");
    const accent = readToken("--accent", "#38bdf8");
    const warn = readToken("--warn", "#f59e0b");
    const brass = readToken("--brass", "#e2b857");

    let priceChart: IChartApi | null = null;
    let volChart: IChartApi | null = null;
    let rsiChart: IChartApi | null = null;
    let ro: ResizeObserver | null = null;
    const rangeHandlers: Array<() => void> = [];
    const crosshairHandlers: Array<() => void> = [];

    try {
      const commonLayout = {
        background: { type: ColorType.Solid, color: bg },
        textColor: text,
        fontFamily: "JetBrains Mono, monospace",
      };
      const commonGrid = {
        vertLines: { color: grid },
        horzLines: { color: grid },
      };
      const timeScale = { timeVisible: !daily, secondsVisible: false, borderColor: grid };

      priceChart = createChart(priceEl, {
        width: priceEl.clientWidth || 680,
        height: priceEl.clientHeight || 330,
        layout: commonLayout,
        grid: commonGrid,
        timeScale,
        localization: { locale: "ko-KR", priceFormatter: (value: number) => formatMarketPrice(value, currency) },
        rightPriceScale: { borderColor: grid },
      });
      priceChartRef.current = priceChart;

      const candleSeries = priceChart.addCandlestickSeries({
        upColor: bull,
        downColor: bear,
        wickUpColor: bull,
        wickDownColor: bear,
        borderVisible: false,
      });
      candleSeriesRef.current = candleSeries;

      const sortedCandles = [...candles].sort((a, b) => a.timestamp_ms - b.timestamp_ms);
      lastCandleRef.current = sortedCandles.at(-1) ?? null;
      const closeByTime = new Map<number, number>();
      const volumeByTime = new Map<number, number>();
      candleSeries.setData(
        sortedCandles.map((c) => ({
          time: Math.floor(c.timestamp_ms / 1000) as UTCTimestamp,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        })),
      );
      for (const candle of sortedCandles) {
        const time = Math.floor(candle.timestamp_ms / 1000);
        closeByTime.set(time, candle.close);
        volumeByTime.set(time, candle.volume);
      }

      if (desk1.sma_fast_points.length > 0) {
        const fastLine = priceChart.addLineSeries({
          color: accent,
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        fastLine.setData(
          desk1.sma_fast_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
      }

      if (desk1.sma_slow_points.length > 0) {
        const slowLine = priceChart.addLineSeries({
          color: warn,
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        slowLine.setData(
          desk1.sma_slow_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
      }

      if (desk1.channel_upper_points.length > 0) {
        const upperLine = priceChart.addLineSeries({
          color: "rgba(148, 163, 184, 0.65)",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        upperLine.setData(
          desk1.channel_upper_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
      }

      if (desk1.channel_lower_points.length > 0) {
        const lowerLine = priceChart.addLineSeries({
          color: "rgba(148, 163, 184, 0.65)",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        lowerLine.setData(
          desk1.channel_lower_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
      }

      // Volume chart
      volChart = createChart(volEl, {
        width: volEl.clientWidth || 680,
        height: 110,
        layout: commonLayout,
        grid: commonGrid,
        timeScale,
        localization: { locale: "ko-KR" },
        rightPriceScale: { borderColor: grid },
      });
      const volSeries = volChart.addHistogramSeries({
        priceFormat: { type: "volume" },
        priceLineVisible: false,
      });
      volSeries.setData(
        sortedCandles.map((c) => ({
          time: Math.floor(c.timestamp_ms / 1000) as UTCTimestamp,
          value: c.volume,
          color: c.is_volume_spike
            ? brass
            : c.bullish
              ? "rgba(16, 185, 129, 0.45)"
              : "rgba(244, 63, 94, 0.45)",
        })),
      );

      // RSI 14 chart
      rsiChart = createChart(rsiEl, {
        width: rsiEl.clientWidth || 680,
        height: 120,
        layout: commonLayout,
        grid: commonGrid,
        timeScale,
        localization: { locale: "ko-KR" },
        rightPriceScale: { borderColor: grid },
      });
      const rsiSeries = rsiChart.addLineSeries({
        color: accent,
        lineWidth: 2,
        priceLineVisible: false,
      });
      if (desk1.rsi_points.length > 0) {
        rsiSeries.setData(
          desk1.rsi_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
        rsiSeries.createPriceLine({
          price: 70,
          color: bear,
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "과열 70",
        });
        rsiSeries.createPriceLine({
          price: 30,
          color: bull,
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "침체 30",
        });
      }

      const rsiByTime = new Map<number, number>(desk1.rsi_points.map((point) => [
        Math.floor(point.timestamp_ms / 1000),
        point.value,
      ]));
      const pricePane = priceChart!;
      const volumePane = volChart!;
      const rsiPane = rsiChart!;

      priceChart.timeScale().fitContent();
      volChart.timeScale().fitContent();
      rsiChart.timeScale().fitContent();

      // Keep all three panes on the same visible candle range and crosshair.
      let syncingRange = false;
      const rangeCharts = [pricePane, volumePane, rsiPane] as const;
      rangeCharts.forEach((source, sourceIndex) => {
        const handler = (range: LogicalRange | null) => {
          if (!range || syncingRange) return;
          syncingRange = true;
          try {
            rangeCharts.forEach((target, targetIndex) => {
              if (targetIndex !== sourceIndex) target.timeScale().setVisibleLogicalRange(range);
            });
          } finally {
            syncingRange = false;
          }
        };
        source.timeScale().subscribeVisibleLogicalRangeChange(handler);
        rangeHandlers.push(() => source.timeScale().unsubscribeVisibleLogicalRangeChange(handler));
      });

      let syncingCrosshair = false;
      const syncCrosshair = (time: Time | null, sourceIndex: number) => {
        if (syncingCrosshair) return;
        syncingCrosshair = true;
        try {
          const second = typeof time === "number" ? time : null;
          if (sourceIndex !== 0) {
            const value = second === null ? undefined : closeByTime.get(second);
            if (value === undefined) pricePane.clearCrosshairPosition();
            else pricePane.setCrosshairPosition(value, second as UTCTimestamp, candleSeries);
          }
          if (sourceIndex !== 1) {
            const value = second === null ? undefined : volumeByTime.get(second);
            if (value === undefined) volumePane.clearCrosshairPosition();
            else volumePane.setCrosshairPosition(value, second as UTCTimestamp, volSeries);
          }
          if (sourceIndex !== 2) {
            const value = second === null ? undefined : rsiByTime.get(second);
            if (value === undefined) rsiPane.clearCrosshairPosition();
            else rsiPane.setCrosshairPosition(value, second as UTCTimestamp, rsiSeries);
          }
        } finally {
          syncingCrosshair = false;
        }
      };
      rangeCharts.forEach((chart, sourceIndex) => {
        const handler = (param: MouseEventParams<Time>) => syncCrosshair(param.time ?? null, sourceIndex);
        chart.subscribeCrosshairMove(handler);
        crosshairHandlers.push(() => chart.unsubscribeCrosshairMove(handler));
      });

      priceChart.subscribeClick((param) => {
        if (typeof param.time !== "number") return;
        const sameBar = timelineEventsRef.current.filter((item) => item.chartTimeSec === param.time);
        if (!sameBar.length) return;
        const currentIndex = sameBar.findIndex((item) => item.key === selectedEventKeyRef.current);
        const next = sameBar[(currentIndex + 1) % sameBar.length];
        onSelectEventRef.current?.(next);
      });

      if (typeof ResizeObserver !== "undefined") {
        ro = new ResizeObserver(() => {
          if (priceChart && priceEl) priceChart.applyOptions({ width: priceEl.clientWidth || 680, height: priceEl.clientHeight || 330 });
          if (volChart && volEl) volChart.applyOptions({ width: volEl.clientWidth || 680 });
          if (rsiChart && rsiEl) rsiChart.applyOptions({ width: rsiEl.clientWidth || 680 });
        });
        ro.observe(priceEl);
      }
      setChartInstance((current) => current + 1);
    } catch {
      // Headless jsdom fallback without HTMLCanvasElement 2D context
    }

    return () => {
      ro?.disconnect();
      rangeHandlers.forEach((unsubscribe) => unsubscribe());
      crosshairHandlers.forEach((unsubscribe) => unsubscribe());
      if (liveQuoteLineRef.current) {
        try { candleSeriesRef.current?.removePriceLine(liveQuoteLineRef.current); } catch { /* chart is being removed */ }
        liveQuoteLineRef.current = null;
      }
      candleSeriesRef.current = null;
      priceChartRef.current = null;
      lastCandleRef.current = null;
      try {
        priceChart?.remove();
        volChart?.remove();
        rsiChart?.remove();
      } catch {
        // ignore cleanup error
      }
    };
  }, [candles, currency, daily, desk1, theme]);

  useEffect(() => {
    const series = candleSeriesRef.current;
    if (!series) return;
    const lines: IPriceLine[] = [];
    for (const annotation of annotations) {
      if (!Number.isFinite(annotation.price) || annotation.price <= 0) continue;
      lines.push(series.createPriceLine({
        price: annotation.price,
        color: annotation.color,
        lineWidth: annotation.kind === "invalidation" ? 2 : 1,
        lineStyle: annotation.kind === "invalidation" ? LineStyle.Dashed : LineStyle.Dotted,
        axisLabelVisible: true,
        title: annotation.label,
      }));
    }
    annotationLinesRef.current = lines;
    return () => {
      for (const line of lines) {
        try { series.removePriceLine(line); } catch { /* chart was already removed */ }
      }
      if (annotationLinesRef.current === lines) annotationLinesRef.current = [];
    };
  }, [annotations, chartInstance]);

  useEffect(() => {
    const series = candleSeriesRef.current;
    if (!series) return;
    const byTime = new Map<number, SituationChartEvent[]>();
    for (const event of timelineEvents) {
      if (event.chartTimeSec === null) continue;
      const rows = byTime.get(event.chartTimeSec) ?? [];
      rows.push(event);
      byTime.set(event.chartTimeSec, rows);
    }
    const accent = readToken("--accent", "#38bdf8");
    const bear = readToken("--bear", "#f43f5e");
    const bull = readToken("--bull", "#10b981");
    const warn = readToken("--warn", "#f59e0b");
    const brass = readToken("--brass", "#e2b857");
    const muted = readToken("--text-muted", "#788ea8");
    const markerCode: Record<SituationChartEvent["kind"], string> = {
      anomaly: "이",
      speech: "발",
      news: "뉴",
      rumor: "첩",
      disclosure: "공",
      macro: "거",
    };
    const markerColor: Record<SituationChartEvent["kind"], string> = {
      anomaly: accent,
      speech: accent,
      news: warn,
      rumor: muted,
      disclosure: brass,
      macro: accent,
    };
    const markers: SeriesMarker<Time>[] = [...byTime.entries()]
      .sort(([left], [right]) => left - right)
      .map(([second, rows]) => {
        const primary = rows.find((item) => item.key === selectedEventKey) ?? rows[0];
        const isSelected = rows.some((item) => item.key === selectedEventKey);
        const color = isSelected
          ? accent
          : primary.kind === "anomaly"
            ? primary.severity === "경계" ? brass : primary.isBullishFlow ? bull : bear
            : markerColor[primary.kind];
        const shape = primary.kind === "anomaly"
          ? primary.isBullishFlow ? "arrowUp" : "arrowDown"
          : primary.kind === "disclosure" || primary.kind === "rumor" ? "square" : "circle";
        return {
          time: second as UTCTimestamp,
          position: primary.kind === "anomaly" && primary.isBullishFlow ? "belowBar" : "aboveBar",
          color,
          shape,
          text: isSelected ? "선택" : `${markerCode[primary.kind]}${rows.length > 1 ? rows.length : ""}`,
        };
      });
    series.setMarkers(markers);
  }, [timelineEvents, selectedEventKey, theme]);

  useEffect(() => {
    if (!selectedEventKey) return;
    const selected = timelineEvents.find((event) => event.key === selectedEventKey);
    const chart = priceChartRef.current;
    if (!selected || selected.chartTimeSec === null || !chart) return;
    const times = [...candles]
      .sort((a, b) => a.timestamp_ms - b.timestamp_ms)
      .map((candle) => Math.floor(candle.timestamp_ms / 1000));
    const index = times.indexOf(selected.chartTimeSec);
    if (index < 0) return;
    const scale = chart.timeScale();
    const visible = scale.getVisibleLogicalRange();
    if (visible && index >= visible.from && index <= visible.to) return;
    const halfWindow = Math.min(18, Math.max(6, Math.floor(times.length / 3)));
    const from = Math.max(0, index - halfWindow);
    const to = Math.min(times.length - 1, index + halfWindow);
    scale.setVisibleLogicalRange({ from, to });
  }, [selectedEventKey, timelineEvents, candles]);

  useEffect(() => {
    const series = candleSeriesRef.current;
    const lastBar = lastCandleRef.current;
    if (!series) return;
    if (liveQuoteLineRef.current) {
      try { series.removePriceLine(liveQuoteLineRef.current); } catch { /* previous chart instance already removed */ }
      liveQuoteLineRef.current = null;
    }
    if (liveQuote?.status === "ok" && typeof liveQuote.price === "number" && Number.isFinite(liveQuote.price) && liveQuote.price > 0) {
      const livePrice = liveQuote.price;
      if (lastBar) {
        series.update({
          time: Math.floor(lastBar.timestamp_ms / 1000) as UTCTimestamp,
          open: lastBar.open,
          high: Math.max(lastBar.high, livePrice),
          low: Math.min(lastBar.low, livePrice),
          close: livePrice,
        });
      }
      liveQuoteLineRef.current = series.createPriceLine({
        price: livePrice,
        color: readToken("--brass", "#e2b857"),
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "실시간 시세",
      });
    } else if (lastBar) {
      series.update({
        time: Math.floor(lastBar.timestamp_ms / 1000) as UTCTimestamp,
        open: lastBar.open,
        high: lastBar.high,
        low: lastBar.low,
        close: lastBar.close,
      });
    }
  }, [liveQuote, candles]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="panel" data-testid="surveillance-price-chart">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              {symbol} · {timeframeLabel} 가격 추세 및 이상 매매 포착도
            </h2>
            <div className="chart-legend-bar" style={{ marginTop: 5 }}>
              <span>
                <span className="legend-swatch" style={{ background: "var(--accent)" }} />
                단기 평균선({desk1.sma_fast_period}봉)
              </span>
              <span>
                <span className="legend-swatch" style={{ background: "var(--warn)" }} />
                장기 평균선({desk1.sma_slow_period}봉)
              </span>
              <span>
                <span
                  className="legend-swatch"
                  style={{ background: "rgba(148, 163, 184, 0.8)" }}
                />
                변동성 가격 통로(20봉 · 2σ)
              </span>
              <span>
                <span className="legend-swatch" style={{ background: "var(--brass)" }} />
                이상 매매 포착 지점
              </span>
            </div>
          </div>
          <span className="pill pill-accent num">최근 {candles.length}개 봉 감시</span>
        </div>
        <div
          ref={priceRef}
          className="surveillance-price-plot"
          style={{
            width: "100%",
            borderRadius: "var(--radius-sm)",
            overflow: "hidden",
            border: "1px solid var(--border-subtle)",
          }}
        />
      </div>

      <div className="grid-2">
        <div className="panel" data-testid="surveillance-volume-chart">
          <div className="panel-header">
            <h3 className="panel-title">거래량 및 대량 체결 폭증 감시</h3>
            <span className="pill pill-brass">금색 막대 = 평균 1.8배 이상 폭증</span>
          </div>
          <div
            ref={volumeRef}
            style={{
              width: "100%",
              minHeight: 110,
              borderRadius: "var(--radius-sm)",
              overflow: "hidden",
              border: "1px solid var(--border-subtle)",
            }}
          />
        </div>

        <div className="panel" data-testid="surveillance-rsi-chart">
          <div className="panel-header">
            <h3 className="panel-title">과열 · 침체 지표 (RSI 14)</h3>
            <span className="pill pill-muted num">
              현재 {desk1.rsi_14 !== null ? desk1.rsi_14.toFixed(1) : "-"} (70 과열 · 30 침체)
            </span>
          </div>
          <div
            ref={rsiRef}
            style={{
              width: "100%",
              minHeight: 120,
              borderRadius: "var(--radius-sm)",
              overflow: "hidden",
              border: "1px solid var(--border-subtle)",
            }}
          />
        </div>
      </div>
    </div>
  );
}
