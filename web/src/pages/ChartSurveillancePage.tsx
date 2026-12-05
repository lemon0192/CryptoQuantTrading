import { useCallback, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CheckCircle2, Radar } from "lucide-react";
import { api } from "../api/client";
import { SituationTechnicalChart } from "../components/SituationTechnicalChart";
import { alertSeverityPillClass, formatMarketPrice } from "../utils/situationFormat";

function kstTime(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "시각 확인 안 됨";
  const date = typeof value === "number" ? new Date(value) : new Date(value);
  if (!Number.isFinite(date.getTime())) return "시각 확인 안 됨";
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(date);
}

export function ChartSurveillancePage() {
  const queryClient = useQueryClient();
  const { data, isLoading, error } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });
  const liveQuoteQuery = useQuery({
    queryKey: ["situation-live-quote", data?.symbol],
    queryFn: ({ signal }) => api.getSituationLiveQuote(data?.symbol ?? "", signal),
    enabled: Boolean(data && (data.theater === "crypto" || data.theater === "kr_equity")),
    refetchInterval: data?.theater === "crypto" ? 5_000 : data?.theater === "kr_equity" ? 15_000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });
  const [selectedEventKey, setSelectedEventKey] = useState<string | null>(null);
  const annotationMutation = useMutation({
    mutationFn: api.generateSituationChartAnnotations,
    onSuccess: (updated) => queryClient.setQueryData(["situation"], updated),
  });
  const selectEvent = useCallback((event: { timestamp_ms: number; kind: string }) => {
    const key = `${event.timestamp_ms}-${event.kind}`;
    setSelectedEventKey(key);
    window.setTimeout(() => document.getElementById(`anomaly-${key}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 0);
  }, []);

  if (isLoading && !data) {
    return (
      <div className="panel">
        <p className="desk-prose">제1·2본부 차트 보조지표 및 거래량 감식 데이터를 불러오고 있어요.</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="status-banner error">
        <strong>차트 자료를 불러오지 못했어요. 상단의 “새 자료 받기”를 눌러 다시 시도해 주세요.</strong>
      </div>
    );
  }

  const d1 = data.brief.desk1_technical;
  const d2 = data.brief.desk2_anomaly;
  const price = (value: number | null | undefined) => formatMarketPrice(value, data.instrument?.currency);
  const quote = liveQuoteQuery.data;
  const annotations = data.chart_annotations ?? [];
  const marketSource = data.source_statuses?.find((source) => source.kind === "market");
  const isMarketDaily = data.timeframe === "1d" && data.theater !== "crypto";

  if (data.data_origin === "UNAVAILABLE") {
    return <section className="panel" aria-labelledby="daily-chart-empty">
      <h1 className="page-title" id="daily-chart-empty">{data.symbol_label} 일간 차트</h1>
      <p role="status">{marketSource?.status === "refresh_failed" ? "시세를 받지 못했어요." : "아직 일간 시세가 없어요."} 상단의 ‘새 자료 받기’로 다시 확인할 수 있어요.</p>
    </section>;
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">제1·2본부 · 차트 보조지표 및 이상 매매 감시실</h1>
          <p className="page-desc">
            {isMarketDaily ? "차트와 판단은 지연 일간 자료를 씁니다. KIS 현재가는 따로 표시하고 판단에는 섞지 않아요." : "확정된 봉으로 분석하고, 수 초 단위 현재가는 별도 가격선으로 보여 줘요. 현재가를 분석·감찰 원장에는 반영하지 않아요."}
          </p>
          {(isMarketDaily || data.data_origin === "SEED") && (
            <p className="page-desc"><strong>출처</strong> {marketSource?.name || data.data_origin_label}
              {marketSource?.status === "refresh_failed" ? " · 새 시세를 받지 못해 이전 자료를 표시해요." : ""}
            </p>
          )}
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span className="pill pill-accent">{d1.trend_label}</span>
          <span className="pill pill-muted">{data.chart_annotation_mode === "ai" || data.chart_annotation_mode === "ai_cached" ? "AI 설명 적용" : "분석 기준선 표시"}</span>
          {data.ai_enabled ? (
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => annotationMutation.mutate()}
              disabled={annotationMutation.isPending}
              data-testid="generate-chart-annotations"
            >
              {annotationMutation.isPending ? "차트 근거 정리 중…" : "AI 차트 근거 정리"}
            </button>
          ) : null}
          <span className={alertSeverityPillClass(d2.alert_level)}>
            이상 매매 경보: {d2.alert_level}
          </span>
        </div>
      </div>
      {annotationMutation.isError && <div className="status-banner error" role="alert">차트 해설을 갱신하지 못했어요. 기존 검증 기준선은 그대로 표시합니다.</div>}

      {(data.theater === "crypto" || data.theater === "kr_equity") && (
        <div className={`live-quote-banner${quote?.status === "ok" ? " ok" : ""}`} role="status" aria-live="polite">
          <div>
            <div className="kpi-label">{data.theater === "crypto" ? "공개 거래소 시세 · 5초마다 확인" : "한국 장중 현재가 · 15초마다 확인"}</div>
            {quote?.status === "ok" && quote.price !== null ? (
              <div className="live-quote-value num">
                {formatMarketPrice(quote.price, quote.currency)}
                {quote.change_pct !== null && <span className={quote.change_pct >= 0 ? "pill pill-bull" : "pill pill-bear"} style={{ marginLeft: 8 }}>{quote.change_pct >= 0 ? "+" : ""}{quote.change_pct.toFixed(2)}%</span>}
              </div>
            ) : (
              <div className="live-quote-value">
                {quote?.status === "unconfigured"
                  ? "KIS 연결 설정 필요"
                  : quote?.status === "unsupported"
                    ? "현재가 미제공"
                    : quote?.status === "error" || liveQuoteQuery.isError
                      ? "현재 시세 확인 실패"
                      : "현재 시세 확인 중"}
              </div>
            )}
          </div>
          <div className="live-quote-meta">
            {quote?.status === "ok"
              ? <>{quote.source} · {quote.time_label} {kstTime(quote.observed_at)} · 수신 {kstTime(quote.received_at)}</>
              : <>{quote?.message ?? (liveQuoteQuery.isError ? "시세 응답을 받지 못했어요." : "현재 시세를 확인하고 있어요.")} 기존 분석용 봉과 판단은 그대로 유지합니다.</>}
          </div>
        </div>
      )}

      {/* Key numeric strip */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">{isMarketDaily ? "마지막 일간 종가" : "현재 기준 가격"}</span>
          <span className="kpi-value">{price(d1.latest_close)}</span>
          <span className="kpi-hint">
            표시 기간 등락 {d1.price_change_pct >= 0 ? "+" : ""}
            {d1.price_change_pct.toFixed(2)}%
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">단기 · 장기 이동평균</span>
          <span className="kpi-value">
            {price(d1.sma_fast)} / {price(d1.sma_slow)}
          </span>
          <span className="kpi-hint">
            {d1.sma_fast_period}봉 평균 vs {d1.sma_slow_period}봉 평균
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">핵심 방어 지지선 · 돌파 저항선</span>
          <span className="kpi-value">
            {price(d1.support_price)} · {price(d1.resistance_price)}
          </span>
          <span className="kpi-hint">최근 24개 봉 저점 방어선 및 고점 저항대</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">최근 체결 거래량 강도</span>
          <span className="kpi-value">{d2.latest_volume_multiple.toFixed(2)}배</span>
          <span className="kpi-hint">{d2.flow_bias_label}</span>
        </div>
      </div>

      <div className="grid-2-wide">
        {/* Left: Synchronized Multi-Indicator Chart */}
        <SituationTechnicalChart
          symbol={data.symbol_label}
          timeframeLabel={data.timeframe_label}
          candles={data.chart_series.candles}
          currency={data.instrument?.currency}
          daily={data.timeframe === "1d"}
          desk1={d1}
          desk2={d2}
          annotations={annotations}
          liveQuote={quote}
          selectedEventKey={selectedEventKey}
          onSelectEvent={selectEvent}
        />

        {/* Right: Plain-Korean Readout + Anomaly Log */}
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <section className="panel" aria-label="제1본부 보조지표 한국어 판독표">
            <div className="panel-header">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Activity size={16} style={{ color: "var(--accent)" }} aria-hidden="true" />
                <h2 className="panel-title">제1본부 보조지표 한국어 판독</h2>
              </div>
              <span className="pill pill-muted num">기술 점수 {d1.technical_score > 0 ? `+${d1.technical_score}` : d1.technical_score}</span>
            </div>

            <div className="intel-layer-grid">
              <div className="intel-layer-row">
                <div className="intel-layer-label">이동평균선 추세 정렬 ({d1.trend_label})</div>
                <p className="intel-layer-text">{d1.trend_detail}</p>
              </div>
              <div className="intel-layer-row">
                <div className="intel-layer-label">과열 · 침체 강도 ({d1.rsi_label})</div>
                <p className="intel-layer-text">{d1.rsi_detail}</p>
              </div>
              <div className="intel-layer-row">
                <div className="intel-layer-label">변동성 가격 통로 위치 ({d1.channel_label})</div>
                <p className="intel-layer-text">{d1.channel_detail}</p>
                {d1.channel_upper !== null && d1.channel_lower !== null ? (
                  <div className="num muted" style={{ fontSize: "0.78rem", marginTop: 4 }}>
                    통로 상단 {price(d1.channel_upper)} · 중심 {price(d1.channel_middle)} · 하단{" "}
                    {price(d1.channel_lower)}
                  </div>
                ) : null}
              </div>
            </div>
            <details className="chart-annotation-details">
              <summary>차트 가격 기준선 {annotations.length}개 보기</summary>
              <div className="chart-annotation-list">
                {annotations.map((annotation) => (
                  <div className="chart-annotation-row" key={annotation.id}>
                    <span className="legend-swatch" style={{ background: annotation.color }} aria-hidden="true" />
                    <div><strong>{annotation.label} · {price(annotation.price)}</strong><p>{annotation.detail}</p><small>{annotation.source}{annotation.origin === "ai" ? " · AI 설명" : " · 분석값"}</small></div>
                  </div>
                ))}
              </div>
            </details>
          </section>

          <section className="panel" aria-label="제2본부 이상 매매 감식 기록판" data-testid="anomaly-log-panel">
            <div className="panel-header">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Radar size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
                <h2 className="panel-title">제2본부 이상 매매 감식 기록판</h2>
              </div>
              <span className={alertSeverityPillClass(d2.alert_level)}>{d2.alert_level}</span>
            </div>

            <p className="desk-prose" style={{ fontSize: "0.85rem" }}>
              {d2.summary_line}
            </p>
            <p className="field-hint">차트 표식이나 아래 기록을 누르면 같은 시점을 선택해요. 모든 시각은 한국 시간입니다.</p>

            {d2.events.length === 0 ? (
              <div
                className="status-banner ok"
                style={{ marginTop: 4 }}
                data-testid="anomaly-calm-state"
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <CheckCircle2 size={16} style={{ color: "var(--bull)" }} aria-hidden="true" />
                  <span>
                    특이 동향 없음 · 평온 — 비정상 대량 거래나 꼬리 쏠림 없이 정상 거래 범위에서 움직이고 있어요.
                  </span>
                </div>
              </div>
            ) : (
              <div className="intel-layer-grid">
                {[...d2.events].reverse().map((ev) => {
                  const eventKey = `${ev.timestamp_ms}-${ev.kind}`;
                  return (
                  <button
                    key={eventKey}
                    id={`anomaly-${eventKey}`}
                    type="button"
                    className={`anomaly-event-button${selectedEventKey === eventKey ? " selected" : ""}`}
                    aria-pressed={selectedEventKey === eventKey}
                    onClick={() => selectEvent(ev)}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 6,
                        marginBottom: 4,
                        flexWrap: "wrap",
                      }}
                    >
                      <span style={{ fontWeight: 700, fontSize: "0.84rem" }}>{ev.kind_label}</span>
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        <span className={alertSeverityPillClass(ev.severity)}>{ev.severity}</span>
                        <span className="num muted" style={{ fontSize: "0.75rem" }}>
                          거래량 {ev.volume_multiple.toFixed(1)}배
                        </span>
                      </div>
                    </div>
                    <p className="intel-layer-text" style={{ fontSize: "0.84rem" }}>
                      {ev.explanation}
                    </p>
                    <div className="num muted" style={{ fontSize: "0.75rem", marginTop: 4 }}>
                      포착 {kstTime(ev.timestamp_ms)} KST · 기준가 {price(ev.price)}
                    </div>
                  </button>
                )})}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
