import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Maximize, Minus, Plus } from "lucide-react";
import { api } from "../api/client";
import type {
  FutureScenarioPayload, LiveChartInterval, SituationCandleBar, SituationLiveAnomaly, SituationLiveQuote, SituationRoomPayload,
} from "../api/types";
import { usePageVisible } from "../hooks/useSituationRealtime";
import { useWorkspaceStore } from "../store/useWorkspaceStore";
import { groupDailyBars, type CalendarPeriod } from "../utils/chartPeriods";
import { alertSeverityPillClass, formatMarketPrice } from "../utils/situationFormat";
import { useBriefMarketChart } from "./useBriefMarketChart";
import "../styles/brief-market-map.css";

const calendarPeriods = [{ value: "day", label: "일봉" }, { value: "week", label: "주봉" }, { value: "month", label: "월봉" }] as const;

function isChartBar({ open, high, low, close, timestamp_ms }: SituationCandleBar) {
  return [open, high, low, close].every(Number.isFinite) && Number.isFinite(new Date(timestamp_ms).getTime());
}

export type ScenarioStance = FutureScenarioPayload["stance"];

const scenarioSummaries: Record<ScenarioStance, { label: string; summary: string }> = {
  bullish: { label: "상승", summary: "저항선 위 돌파" },
  neutral: { label: "횡보", summary: "지지선과 저항선 사이" },
  bearish: { label: "하락", summary: "지지선 아래 이탈" },
};

function hasRealChart(data: SituationRoomPayload) {
  const isExample = data.data_origin === "SEED" || data.brief.freshness?.level === "seed";
  return !isExample && data.data_origin !== "UNAVAILABLE" && data.chart_series.candles.some(isChartBar);
}

/** Scenario probabilities; choosing one highlights its price zone on the chart. */
export function ScenarioPicker({ data, selected, onSelect }: {
  data: SituationRoomPayload;
  selected: ScenarioStance;
  onSelect: (stance: ScenarioStance) => void;
}) {
  if (!hasRealChart(data)) return null;
  const { brief } = data;
  const { support_price: support, resistance_price: resistance } = brief.desk1_technical;
  const hasRange = Number.isFinite(support) && Number.isFinite(resistance) && support < resistance;
  const rows = [
    { stance: "bullish", probability: brief.up_prob_pct },
    { stance: "neutral", probability: brief.flat_prob_pct },
    { stance: "bearish", probability: brief.down_prob_pct },
  ] as const;
  return (
    <section className="ops-scenarios" aria-labelledby="ops-scenarios-title">
      <header>
        <h2 id="ops-scenarios-title">시나리오 확률</h2>
        <Link to="/scenarios">조건 자세히</Link>
      </header>
      <div className="ops-scenario-list" role="group" aria-label="시나리오 선택">
        {rows.map(({ stance, probability }) => (
          <button key={stance} type="button" className={`ops-scenario brief-map-${stance}`} aria-pressed={stance === selected} onClick={() => onSelect(stance)}>
            <span className="ops-scenario-name">{scenarioSummaries[stance].label}</span>
            <strong className="num">{probability}%</strong>
            {hasRange && <small>{scenarioSummaries[stance].summary}</small>}
            <i aria-hidden="true" style={{ width: `${Math.max(0, Math.min(100, probability))}%` }} />
          </button>
        ))}
      </div>
    </section>
  );
}

const liveIntervals: ReadonlyArray<{ value: LiveChartInterval; label: string; seconds: number }> = [
  { value: "1s", label: "1초", seconds: 1 },
  { value: "10s", label: "10초", seconds: 10 },
  { value: "1m", label: "1분", seconds: 60 },
  { value: "5m", label: "5분", seconds: 300 },
  { value: "15m", label: "15분", seconds: 900 },
];
// Domestic stocks whose executions the NH read-only quote API serves.
const nhLiveStocks = new Set(["005930", "000660"]);
const intervalLabel = (value: string) => liveIntervals.find((item) => item.value === value)?.label ?? value;
const kstClock = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const kstClockSeconds = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
const signedPct = new Intl.NumberFormat("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero" });

/** Anomalies judged on closed minute bars while the live chart is open. */
function LiveAnomalyPanel({ anomaly, paused }: { anomaly: SituationLiveAnomaly | null; paused: boolean }) {
  return (
    <section className="live-anomaly" aria-labelledby="live-anomaly-title" data-testid="live-anomaly-panel">
      <header>
        <h3 id="live-anomaly-title">실시간 이상 동향</h3>
        {anomaly ? <span className={alertSeverityPillClass(anomaly.alert_level)}>{anomaly.alert_level}</span> : null}
        {anomaly ? (
          <span className="live-anomaly-basis">
            {intervalLabel(anomaly.basis_interval)}봉 {anomaly.basis_bars}개 기준 · 마지막 확정 봉 {kstClock.format(anomaly.last_closed_ms)}
            {paused ? " · 자동 갱신 꺼짐" : ""}
          </span>
        ) : null}
      </header>
      {!anomaly ? <p className="brief-map-note">이상 동향을 판단할 확정 분봉이 아직 부족해요.</p> : (
        <>
          <p className="live-anomaly-summary">
            {anomaly.summary_line}
            <span> · 직전 확정 봉 거래량 <strong className="num">{anomaly.latest_volume_multiple.toFixed(2)}배</strong></span>
          </p>
          {anomaly.events.length === 0 ? <p className="brief-map-note">최근 60개 봉에서 이상 징후가 없어요.</p> : (
            <ul className="live-anomaly-events">
              {anomaly.events.map((event) => (
                <li key={`${event.timestamp_ms}-${event.kind}`} title={event.explanation}>
                  <time className="num" dateTime={new Date(event.timestamp_ms).toISOString()}>{kstClock.format(event.timestamp_ms)}</time>
                  <span className={alertSeverityPillClass(event.severity)}>{event.severity}</span>
                  <strong>{event.kind_label}</strong>
                  <span className="live-anomaly-figures num">
                    거래량 {event.volume_multiple.toFixed(1)}배 · <span className={event.price_change_pct >= 0 ? "brief-map-bullish" : "brief-map-bearish"}>{signedPct.format(event.price_change_pct)}%</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

type ChartPeriod = CalendarPeriod | "report" | LiveChartInterval;

export function BriefMarketMap({ data, liveQuote, selected }: {
  data: SituationRoomPayload;
  liveQuote?: SituationLiveQuote;
  selected: ScenarioStance;
}) {
  const [chosen, setPeriod] = useState<ChartPeriod>("report");
  const liveSyncEnabled = useWorkspaceStore((state) => state.liveSyncEnabled);
  const pageVisible = usePageVisible();
  const { brief } = data;
  const isDailyReport = data.timeframe === "1d";
  const hasReport = hasRealChart(data);
  const canGoLive = data.theater === "crypto" || nhLiveStocks.has(data.symbol);
  const chosenLive = liveIntervals.find(({ value }) => value === chosen);
  // Live bars exist for crypto and two domestic stocks; another instrument falls back to the report bars.
  const liveInterval = canGoLive && hasReport ? chosenLive : undefined;
  const period: CalendarPeriod | "report" = chosenLive ? "report" : (chosen as CalendarPeriod | "report");
  const activePeriod = isDailyReport && period === "report" ? "day" : period;
  const needsDaily = hasReport && !liveInterval && !isDailyReport && activePeriod !== "report";
  const daily = useQuery({
    queryKey: ["situation-daily-chart", data.symbol],
    queryFn: ({ signal }) => api.getSituationDailyChart(data.symbol, signal),
    enabled: needsDaily,
    staleTime: 60_000,
    retry: false,
  });
  const live = useQuery({
    queryKey: ["situation-live-chart", data.symbol, liveInterval?.value],
    queryFn: ({ signal }) => api.getSituationLiveChart(data.symbol, liveInterval!.value, signal),
    enabled: Boolean(liveInterval),
    refetchInterval: liveInterval && liveSyncEnabled && pageVisible ? (liveInterval.seconds < 60 ? 1_000 : 3_000) : false,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const liveOk = liveInterval && live.data?.status === "ok" ? live.data : undefined;
  const source = !hasReport ? undefined : liveInterval ? liveOk?.candles : needsDaily ? daily.data?.candles : data.chart_series.candles;
  const history = useMemo(() => {
    // Lightweight Charts requires ascending, unique times at second precision.
    const bySecond = new Map<number, SituationCandleBar>();
    for (const bar of source ?? []) {
      if (isChartBar(bar)) bySecond.set(Math.floor(bar.timestamp_ms / 1000), bar);
    }
    const sorted = [...bySecond.values()].sort((a, b) => a.timestamp_ms - b.timestamp_ms);
    return liveInterval || activePeriod === "report" ? sorted : groupDailyBars(sorted, activePeriod);
  }, [source, activePeriod, liveInterval]);
  const latest = history.at(-1);
  const currency = data.instrument?.currency;
  const price = (value: number) => formatMarketPrice(value, currency);
  const { support_price: support, resistance_price: resistance } = brief.desk1_technical;
  const hasRange = Number.isFinite(support) && Number.isFinite(resistance) && support < resistance;
  const threshold = brief.desk6_red_team.invalidation_price;
  const hasThreshold = Number.isFinite(threshold) && threshold !== 0;
  const hasLivePrice = !liveInterval && liveQuote?.status === "ok" && typeof liveQuote.price === "number" && Number.isFinite(liveQuote.price) && liveQuote.price > 0;
  const currentPrice = hasLivePrice ? liveQuote!.price! : latest?.close;
  const anomaly = liveOk?.anomaly ?? null;
  // Marks sit on bars only when the anomaly basis is the bar unit being shown.
  const markers = useMemo(
    () => (anomaly && liveInterval && anomaly.basis_interval === liveInterval.value
      ? anomaly.events.map(({ timestamp_ms, is_bullish_flow }) => ({ timestamp_ms, bullish: is_bullish_flow }))
      : []),
    [anomaly, liveInterval],
  );
  // Report levels can sit far from a live minute range and would flatten the candles, so they are left out.
  const showLevels = !liveInterval;
  const chart = useBriefMarketChart({
    history, scope: `${data.symbol}:${data.timeframe}:${liveInterval?.value ?? activePeriod}`,
    intraday: Boolean(liveInterval) || activePeriod === "report", seconds: Boolean(liveInterval && liveInterval.seconds < 60),
    defaultVisible: liveInterval ? 60 : undefined, markers, currency,
    support: showLevels && hasRange ? support : undefined, resistance: showLevels && hasRange ? resistance : undefined,
    threshold: showLevels && hasThreshold ? threshold : undefined, selected,
    liveQuote: !liveInterval && (activePeriod === "report" || activePeriod === "day") ? liveQuote : undefined,
  });
  const active = scenarioSummaries[selected];
  // One line never repeats a price: a threshold equal to a level is named on that level.
  const thresholdOn = hasThreshold && hasRange ? (threshold === resistance ? "resistance" : threshold === support ? "support" : null) : null;
  const showReadout = Boolean(
    liveInterval || (latest && (hasLivePrice || (needsDaily && daily.data?.origin === "SNAPSHOT") || hasRange || hasThreshold)),
  );
  const liveReceived = liveOk?.received_at ? new Date(liveOk.received_at) : null;

  return (
    <section className={`brief-market-map${liveInterval ? " is-live" : ""}`} aria-labelledby="brief-market-map-title">
      <div className="brief-map-header">
        <div>
          <h2 id="brief-market-map-title">가격 흐름과 대응 시나리오</h2>
          {showReadout ? (
            <p className="brief-map-readout" aria-live={liveInterval ? "off" : "polite"}>
              {liveInterval ? (
                liveOk ? (
                  <>
                    <span className="brief-map-live-tag">{liveSyncEnabled ? `실시간 ${liveInterval.label}봉` : `${liveInterval.label}봉 · 자동 갱신 꺼짐`}</span>
                    <span>{liveOk.source}</span>
                    {liveReceived ? <span className="num">수신 {kstClockSeconds.format(liveReceived)}</span> : null}
                    {typeof liveOk.delayed_until_ms === "number" ? (
                      <span data-testid="live-delayed-note">빈 캔들은 약 20분 늦은 지연 분봉 · <span className="num">{kstClock.format(liveOk.delayed_until_ms)}</span>까지</span>
                    ) : null}
                  </>
                ) : <span>{live.isPending ? "실시간 봉을 불러오고 있어요…" : (live.data?.message || "실시간 봉을 받지 못했어요.")}</span>
              ) : (
                <>
                  {hasLivePrice ? <span className="brief-map-live-tag">마지막 캔들 실시간 반영</span> : null}
                  {needsDaily && daily.data?.origin === "SNAPSHOT" ? <span>(저장 시세)</span> : null}
                  {hasRange ? (
                    <span className="brief-map-levels">
                      <span className="brief-map-bearish">{thresholdOn === "support" ? "지지·폐기선" : "지지"} <strong className="num">{price(support)}</strong></span>
                      <span className="brief-map-bullish">{thresholdOn === "resistance" ? "저항·폐기선" : "저항"} <strong className="num">{price(resistance)}</strong></span>
                    </span>
                  ) : null}
                  {hasThreshold && !thresholdOn ? (
                    <span className="brief-map-threshold">폐기선 <strong className="num">{price(threshold)}</strong></span>
                  ) : null}
                </>
              )}
            </p>
          ) : null}
        </div>
        {hasReport ? (
          <div className="brief-map-toolbar">
            {canGoLive ? (
              <div className="brief-seg-group" role="group" aria-label="실시간 봉 단위">
                {liveIntervals.map(({ value, label }) => <button key={value} type="button" aria-pressed={liveInterval?.value === value} onClick={() => setPeriod(value)}>{label}</button>)}
              </div>
            ) : null}
            <div className="brief-seg-group" role="group" aria-label="차트 봉 단위">
              {!isDailyReport && <button type="button" aria-pressed={!liveInterval && activePeriod === "report"} onClick={() => setPeriod("report")}>보고서 봉</button>}
              {calendarPeriods.map(({ value, label }) => <button key={value} type="button" aria-pressed={!liveInterval && activePeriod === value} onClick={() => setPeriod(value)}>{label}</button>)}
            </div>
            <div className="brief-seg-group" role="group" aria-label="차트 확대·축소">
              <button type="button" aria-label="차트 확대" title="차트 확대" disabled={!chart.canZoomIn} onClick={chart.zoomIn}><Plus size={15} aria-hidden="true" /></button>
              <button type="button" aria-label="차트 축소" title="차트 축소" disabled={!chart.canZoomOut} onClick={chart.zoomOut}><Minus size={15} aria-hidden="true" /></button>
              <button type="button" aria-label="확대 초기화" title="확대 초기화" disabled={!latest} onClick={chart.reset}><Maximize size={13} aria-hidden="true" /></button>
            </div>
          </div>
        ) : null}
      </div>

      {!hasReport ? <p className="brief-map-note">실제 시세를 받으면 차트와 대응 시나리오를 보여드려요.</p> : (
        <>
          {latest ? (
            <figure className="brief-map-figure">
              <div className="brief-map-chart">
                <div ref={chart.container} className="brief-map-plot" />
                <span className="brief-map-chart-summary" role="img" aria-label={`가격 캔들: 마지막 가격 ${price(currentPrice ?? latest.close)}${showLevels && hasRange ? `, 지지선 ${price(support)}, 저항선 ${price(resistance)}, 강조 구간: ${active.summary}` : ""}${showLevels && hasThreshold ? `, 판단 변경 기준선 ${price(threshold)}` : ""}`} />
              </div>
              <figcaption className="brief-map-note brief-map-key">
                {history.some(({ volume }) => volume > 0) ? "하단 막대는 거래량" : ""}
                {liveInterval ? " · 마지막 봉은 아직 진행 중이에요. 지지·저항선과 시나리오 구간은 보고서 봉에서 표시해요." : ""}
                {liveInterval && markers.length > 0 ? " · 동그라미는 이상 동향이 잡힌 봉이에요." : ""}
                {showLevels && hasThreshold && !thresholdOn ? " · 황색 점선은 판단 변경 기준선이에요." : ""}
                {(!liveInterval && (activePeriod === "week" || activePeriod === "month")) ? " · 보유한 일봉으로 묶었어요." : ""}
              </figcaption>
            </figure>
          ) : liveInterval ? (
            <p className="brief-map-note" role="status">{live.isPending ? "실시간 봉을 불러오고 있어요…" : (live.data?.message || "실시간 봉을 받지 못했어요.")} {!live.isFetching && <button className="brief-map-retry" type="button" onClick={() => void live.refetch()}>다시 불러오기</button>}</p>
          ) : <p className="brief-map-note" role="status">{daily.isFetching ? "일봉을 불러오고 있어요…" : "아직 확인할 일봉이 없어요."} {needsDaily && !daily.isFetching && <button className="brief-map-retry" type="button" onClick={() => void daily.refetch()}>다시 불러오기</button>}</p>}

          {liveInterval && liveOk ? <LiveAnomalyPanel anomaly={anomaly} paused={!liveSyncEnabled} /> : null}
          {!liveInterval && (needsDaily || activePeriod === "week" || activePeriod === "month") && <p className="brief-map-note brief-map-key">기준선과 시나리오는 {data.timeframe_label} 보고서 기준이에요.</p>}
        </>
      )}
    </section>
  );
}
