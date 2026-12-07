import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Maximize, Minus, Plus } from "lucide-react";
import { api } from "../api/client";
import type { FutureScenarioPayload, SituationCandleBar, SituationLiveQuote, SituationRoomPayload } from "../api/types";
import { groupDailyBars, type CalendarPeriod } from "../utils/chartPeriods";
import { formatMarketPrice } from "../utils/situationFormat";
import { useBriefMarketChart } from "./useBriefMarketChart";
import "../styles/brief-market-map.css";

const calendarPeriods = [{ value: "day", label: "일봉" }, { value: "week", label: "주봉" }, { value: "month", label: "월봉" }] as const;

function isChartBar({ open, high, low, close, timestamp_ms }: SituationCandleBar) {
  return [open, high, low, close].every(Number.isFinite) && Number.isFinite(new Date(timestamp_ms).getTime());
}

export function BriefMarketMap({ data, liveQuote }: { data: SituationRoomPayload; liveQuote?: SituationLiveQuote }) {
  const [selected, setSelected] = useState<FutureScenarioPayload["stance"]>("neutral");
  const [period, setPeriod] = useState<CalendarPeriod | "report">("report");
  const { brief, data_origin: origin } = data;
  const isExample = origin === "SEED" || brief.freshness?.level === "seed";
  const isDailyReport = data.timeframe === "1d";
  const activePeriod = isDailyReport && period === "report" ? "day" : period;
  const hasReport = !isExample && origin !== "UNAVAILABLE" && data.chart_series.candles.some(isChartBar);
  const needsDaily = hasReport && !isDailyReport && activePeriod !== "report";
  const daily = useQuery({
    queryKey: ["situation-daily-chart", data.symbol],
    queryFn: ({ signal }) => api.getSituationDailyChart(data.symbol, signal),
    enabled: needsDaily,
    staleTime: 60_000,
    retry: false,
  });
  const source = hasReport ? (needsDaily ? daily.data?.candles : data.chart_series.candles) : undefined;
  const history = useMemo(() => {
    // Lightweight Charts requires ascending, unique times at second precision.
    const bySecond = new Map<number, SituationCandleBar>();
    for (const bar of source ?? []) {
      if (isChartBar(bar)) bySecond.set(Math.floor(bar.timestamp_ms / 1000), bar);
    }
    const sorted = [...bySecond.values()].sort((a, b) => a.timestamp_ms - b.timestamp_ms);
    return activePeriod === "report" ? sorted : groupDailyBars(sorted, activePeriod);
  }, [source, activePeriod]);
  const latest = history.at(-1);
  const currency = data.instrument?.currency;
  const price = (value: number) => formatMarketPrice(value, currency);
  const { support_price: support, resistance_price: resistance } = brief.desk1_technical;
  const hasRange = Number.isFinite(support) && Number.isFinite(resistance) && support < resistance;
  const threshold = brief.desk6_red_team.invalidation_price;
  const hasThreshold = Number.isFinite(threshold) && threshold !== 0;
  const hasLivePrice = liveQuote?.status === "ok" && typeof liveQuote.price === "number" && Number.isFinite(liveQuote.price) && liveQuote.price > 0;
  const currentPrice = hasLivePrice ? liveQuote!.price! : latest?.close;
  const chart = useBriefMarketChart({
    history, scope: `${data.symbol}:${data.timeframe}:${activePeriod}`, intraday: activePeriod === "report", currency,
    support: hasRange ? support : undefined, resistance: hasRange ? resistance : undefined,
    threshold: hasThreshold ? threshold : undefined, selected,
    liveQuote: activePeriod === "report" || activePeriod === "day" ? liveQuote : undefined,
  });
  const scenarios = [
    { stance: "bullish", label: "상승", summary: "저항선 위 돌파", probability: brief.up_prob_pct },
    { stance: "neutral", label: "횡보", summary: "지지선과 저항선 사이", probability: brief.flat_prob_pct },
    { stance: "bearish", label: "하락", summary: "지지선 아래 이탈", probability: brief.down_prob_pct },
  ] as const;
  const active = scenarios.find(({ stance }) => stance === selected) ?? scenarios[1];
  const trigger = brief.scenarios.find(({ stance }) => stance === selected)?.trigger_condition;

  const showReadout = Boolean(
    latest && (hasLivePrice || (needsDaily && daily.data?.origin === "SNAPSHOT") || hasRange || hasThreshold),
  );

  return (
    <section className="brief-market-map" aria-labelledby="brief-market-map-title">
      <div className="brief-map-header">
        <div>
          <h3 id="brief-market-map-title">가격 흐름과 대응 시나리오</h3>
          {showReadout ? (
            <p className="brief-map-readout" aria-live="polite">
              {hasLivePrice ? <span className="brief-map-live-tag">마지막 캔들 실시간 반영</span> : null}
              {needsDaily && daily.data?.origin === "SNAPSHOT" ? <span>(저장 시세)</span> : null}
              {hasRange ? (
                <span className="brief-map-levels">
                  <span className="brief-map-bearish">지지 <strong className="num">{price(support)}</strong></span>
                  <span className="brief-map-bullish">저항 <strong className="num">{price(resistance)}</strong></span>
                </span>
              ) : null}
              {hasThreshold ? (
                <span className="brief-map-threshold">폐기선 <strong className="num">{price(threshold)}</strong></span>
              ) : null}
            </p>
          ) : null}
        </div>
        {hasReport ? (
          <div className="brief-map-toolbar">
            <div className="brief-seg-group" role="group" aria-label="차트 봉 단위">
              {!isDailyReport && <button type="button" aria-pressed={activePeriod === "report"} onClick={() => setPeriod("report")}>보고서 봉</button>}
              {calendarPeriods.map(({ value, label }) => <button key={value} type="button" aria-pressed={activePeriod === value} onClick={() => setPeriod(value)}>{label}</button>)}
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
                <span className="brief-map-chart-summary" role="img" aria-label={`가격 캔들: 마지막 가격 ${price(currentPrice ?? latest.close)}${hasRange ? `, 지지선 ${price(support)}, 저항선 ${price(resistance)}, 강조 구간: ${active.summary}` : ""}${hasThreshold ? `, 판단 변경 기준선 ${price(threshold)}` : ""}`} />
              </div>
              <figcaption className="brief-map-note brief-map-key">
                {history.some(({ volume }) => volume > 0) ? "하단 막대는 거래량" : ""}
                {hasThreshold && hasRange && threshold === resistance ? " · 판단 변경 기준선은 저항선과 같아요." : hasThreshold && hasRange && threshold === support ? " · 판단 변경 기준선은 지지선과 같아요." : hasThreshold ? " · 황색 점선은 판단 변경 기준선이에요." : ""}
                {(activePeriod === "week" || activePeriod === "month") ? " · 보유한 일봉으로 묶었어요." : ""}
              </figcaption>
            </figure>
          ) : <p className="brief-map-note" role="status">{daily.isFetching ? "일봉을 불러오고 있어요…" : "아직 확인할 일봉이 없어요."} {needsDaily && !daily.isFetching && <button className="brief-map-retry" type="button" onClick={() => void daily.refetch()}>다시 불러오기</button>}</p>}

          <div className="brief-map-scenarios" role="group" aria-label="시나리오 선택">
            {scenarios.map(({ stance, label, probability, summary }) => (
              <button key={stance} type="button" className={`brief-map-${stance}`} aria-pressed={stance === selected} onClick={() => setSelected(stance)}>
                <div className="brief-scenario-top">
                  <span>{label}</span>
                  <strong className="num">{probability}%</strong>
                </div>
                {hasRange && <small>{summary}</small>}
              </button>
            ))}
          </div>
          <p className={`brief-map-signal brief-map-${selected}`} role="status">
            <strong>{active.label} 확인 신호</strong> {trigger || "아직 확인할 신호가 없어요."}
          </p>
          {(needsDaily || activePeriod === "week" || activePeriod === "month") && <p className="brief-map-note brief-map-key">기준선과 시나리오는 {data.timeframe_label} 보고서 기준이에요.</p>}
        </>
      )}
    </section>
  );
}
