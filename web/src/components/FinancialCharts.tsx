import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  type IChartApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { ChartFramePayload } from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

function readCssToken(name: string, fallback: string): string {
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

interface SingleChartProps {
  title: string;
  height?: number;
  frame: ChartFramePayload;
  kind: "candles" | "equity" | "drawdown";
}

function SingleChart({ title, height = 260, frame, kind }: SingleChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const theme = useWorkspaceStore((s) => s.settings.theme_variant);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const bg = readCssToken("--bg-surface", "#0f1622");
    const text = readCssToken("--text-secondary", "#9eb0c7");
    const grid = readCssToken("--border-subtle", "#243247");
    const bull = readCssToken("--bull", "#10b981");
    const bear = readCssToken("--bear", "#f43f5e");
    const accent = readCssToken("--accent", "#38bdf8");

    let chart: IChartApi | null = null;
    try {
      chart = createChart(el, {
        width: el.clientWidth || 640,
        height,
        layout: {
          background: { type: ColorType.Solid, color: bg },
          textColor: text,
          fontFamily: "JetBrains Mono, monospace",
        },
        grid: {
          vertLines: { color: grid },
          horzLines: { color: grid },
        },
        timeScale: {
          timeVisible: true,
          secondsVisible: false,
          borderColor: grid,
        },
        rightPriceScale: { borderColor: grid },
      });

      if (kind === "candles") {
        const series = chart.addCandlestickSeries({
          upColor: bull,
          downColor: bear,
          wickUpColor: bull,
          wickDownColor: bear,
          borderVisible: false,
        });
        const data = frame.candles.map((c) => ({
          time: Math.floor(c.open_ms / 1000) as UTCTimestamp,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        }));
        series.setData(data);

        if (frame.markers.length > 0) {
          const markers: SeriesMarker<Time>[] = frame.markers.map((m) => ({
            time: Math.floor(m.timestamp_ms / 1000) as UTCTimestamp,
            position: m.is_buy ? "belowBar" : "aboveBar",
            color: m.is_buy ? bull : bear,
            shape: m.is_buy ? "arrowUp" : "arrowDown",
            text: m.is_buy ? "매수" : "매도",
          }));
          series.setMarkers(markers);
        }
      } else if (kind === "equity") {
        const area = chart.addAreaSeries({
          lineColor: accent,
          topColor: "rgba(56, 189, 248, 0.28)",
          bottomColor: "rgba(56, 189, 248, 0.02)",
          lineWidth: 2,
        });
        area.setData(
          frame.equity_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: p.value,
          })),
        );
      } else {
        const dd = chart.addAreaSeries({
          lineColor: bear,
          topColor: "rgba(244, 63, 94, 0.04)",
          bottomColor: "rgba(244, 63, 94, 0.35)",
          lineWidth: 2,
        });
        dd.setData(
          frame.drawdown_points.map((p) => ({
            time: Math.floor(p.timestamp_ms / 1000) as UTCTimestamp,
            value: -Math.abs(p.value),
          })),
        );
      }

      chart.timeScale().fitContent();

      const ro = new ResizeObserver((entries) => {
        for (const entry of entries) {
          if (entry.contentRect.width > 0) {
            chart?.applyOptions({ width: Math.floor(entry.contentRect.width) });
          }
        }
      });
      ro.observe(el);

      return () => {
        ro.disconnect();
        chart?.remove();
      };
    } catch {
      // jsdom or headless environment without canvas context
      return () => {
        chart?.remove();
      };
    }
  }, [frame, height, kind, theme]);

  return (
    <div className="panel" style={{ padding: "10px 12px" }}>
      <div
        style={{
          fontSize: "0.84rem",
          fontWeight: 700,
          color: "var(--text-secondary)",
          marginBottom: 8,
        }}
      >
        {title}
      </div>
      <div ref={containerRef} data-testid={`chart-${kind}`} style={{ width: "100%", height }} />
    </div>
  );
}

export function CandleOnlyChart({
  frame,
  title = "블라인드 캔들 (미래 차단)",
  height = 320,
}: {
  frame: ChartFramePayload;
  title?: string;
  height?: number;
}) {
  return <SingleChart title={title} height={height} frame={frame} kind="candles" />;
}

export function ThreeTierCharts({ frame }: { frame: ChartFramePayload }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <SingleChart title="1단 · 캔들 및 매매 타점" height={300} frame={frame} kind="candles" />
      <SingleChart title="2단 · 자산 곡선 (Equity)" height={190} frame={frame} kind="equity" />
      <SingleChart title="3단 · 낙폭 (Drawdown %)" height={170} frame={frame} kind="drawdown" />
    </div>
  );
}
