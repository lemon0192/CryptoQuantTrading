import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  type IChartApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { ChartFramePayload, RenderCandle } from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

function readCssToken(name: string, fallback: string): string {
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

interface SingleChartProps {
  title: string;
  subtitle?: string;
  height?: number;
  frame: ChartFramePayload;
  kind: "candles" | "equity" | "drawdown";
}

export function SingleChart({ title, subtitle, height = 260, frame, kind }: SingleChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const theme = useWorkspaceStore((s) => s.settings.theme_variant);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const bg = readCssToken("--bg-surface", "#0d1420");
    const text = readCssToken("--text-secondary", "#a2b3c9");
    const grid = readCssToken("--border-subtle", "#213047");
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
      return () => {
        chart?.remove();
      };
    }
  }, [frame, height, kind, theme]);

  return (
    <div className="panel" style={{ padding: "12px 14px" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "baseline",
          gap: 8,
          marginBottom: 8,
          flexWrap: "wrap",
        }}
      >
        <div style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--text-primary)" }}>
          {title}
        </div>
        {subtitle ? (
          <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{subtitle}</div>
        ) : null}
      </div>
      <div ref={containerRef} data-testid={`chart-${kind}`} style={{ width: "100%", height }} />
    </div>
  );
}

export function SnapshotCandleChart({
  candles,
  title = "시세 캔들 흐름",
  subtitle,
  height = 260,
}: {
  candles: RenderCandle[];
  title?: string;
  subtitle?: string;
  height?: number;
}) {
  const frame: ChartFramePayload = {
    total_bars_available: candles.length,
    window_start: 0,
    window_end: candles.length,
    candles,
    markers: [],
    equity_points: [],
    drawdown_points: [],
    min_price: 0,
    max_price: 0,
    min_equity: 0,
    max_equity: 0,
    max_drawdown_pct: 0,
    latest_equity_text: "",
    max_drawdown_text: "",
    cumulative_return_text: "",
    blind_cutoff_applied: false,
    visible_until_iso: "",
  };
  return <SingleChart title={title} subtitle={subtitle} height={height} frame={frame} kind="candles" />;
}

export function CandleOnlyChart({
  frame,
  title = "미래가 가려진 캔들 차트",
  subtitle,
  height = 320,
}: {
  frame: ChartFramePayload;
  title?: string;
  subtitle?: string;
  height?: number;
}) {
  return <SingleChart title={title} subtitle={subtitle} height={height} frame={frame} kind="candles" />;
}

export function ThreeTierCharts({ frame }: { frame: ChartFramePayload }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <SingleChart
        title="1단 · 가격 움직임과 사고판 위치"
        subtitle="초록 화살표(▲)가 산 곳, 빨강 화살표(▼)가 판 곳입니다"
        height={300}
        frame={frame}
        kind="candles"
      />
      <SingleChart
        title="2단 · 내 가상 자산 변화"
        subtitle="선이 위로 갈수록 돈이 불어났고, 아래로 가면 손실 구간입니다"
        height={190}
        frame={frame}
        kind="equity"
      />
      <SingleChart
        title="3단 · 고점 대비 하락폭 (위험도)"
        subtitle="가장 좋았을 때 대비 얼마나 빠졌는지 보여줍니다 (0%에 가까울수록 안정적)"
        height={170}
        frame={frame}
        kind="drawdown"
      />
    </div>
  );
}
