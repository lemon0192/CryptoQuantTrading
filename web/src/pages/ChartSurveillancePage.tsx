import { useCallback, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CalendarClock, CheckCircle2, ExternalLink, Eye, EyeOff, Radar, RotateCcw, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type { SituationChartAnnotation } from "../api/types";
import { SituationTechnicalChart } from "../components/SituationTechnicalChart";
import { useSituationLiveQuote } from "../hooks/useSituationRealtime";
import { alertSeverityPillClass, formatMarketPrice } from "../utils/situationFormat";
import { emptyChartAnnotationEdits, loadChartAnnotationEdits, saveChartAnnotationEdits, type ChartAnnotationEdits } from "../utils/chartAnnotationEdits";
import { buildSituationChartTimeline, formatSituationChartEventTime, type SituationChartEvent } from "../utils/situationChartTimeline";

type TimelineFilter = "all" | "speech-news" | "disclosure" | "macro" | "anomaly";

const timelineFilters: Array<{ value: TimelineFilter; label: string }> = [
  { value: "all", label: "전체" },
  { value: "speech-news", label: "발언·보도" },
  { value: "disclosure", label: "DART 공시" },
  { value: "macro", label: "거시 자료·일정" },
  { value: "anomaly", label: "이상 매매" },
];
const noChartAnnotations: SituationChartAnnotation[] = [];

function supportedDisclosureSymbol(theater: string | undefined, symbol: string | undefined): string | null {
  if (theater !== "kr_equity" || !symbol) return null;
  const code = symbol.replace(/\D/g, "").slice(0, 6);
  return code === "005930" || code === "000660" ? code : null;
}

function copyAnnotationEdits(edits: ChartAnnotationEdits): ChartAnnotationEdits {
  return {
    hiddenIds: [...edits.hiddenIds],
    deletedIds: [...edits.deletedIds],
    priceOverrides: { ...edits.priceOverrides },
  };
}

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
  const liveQuoteQuery = useSituationLiveQuote(data);
  const [selectedEventKey, setSelectedEventKey] = useState<string | null>(null);
  const [timelineFilter, setTimelineFilter] = useState<TimelineFilter>("all");
  const [showAllTimelineEvents, setShowAllTimelineEvents] = useState(false);
  const [annotationEditsByContext, setAnnotationEditsByContext] = useState(loadChartAnnotationEdits);
  const [annotationUndo, setAnnotationUndo] = useState<{ context: string; edits: ChartAnnotationEdits } | null>(null);
  const [annotationPriceDrafts, setAnnotationPriceDrafts] = useState<Record<string, string>>({});
  const disclosureSymbol = supportedDisclosureSymbol(data?.theater, data?.symbol);
  const disclosuresQuery = useQuery({
    queryKey: ["korea-disclosures", disclosureSymbol],
    queryFn: ({ signal }) => api.getKoreaDisclosures(disclosureSymbol!, false, signal),
    enabled: disclosureSymbol !== null,
    staleTime: 60_000,
    retry: false,
  });
  const annotationContext = data ? `${data.symbol}:${data.timeframe}` : "";
  const annotationEdits = annotationContext
    ? annotationEditsByContext[annotationContext] ?? emptyChartAnnotationEdits
    : emptyChartAnnotationEdits;
  const timeline = useMemo(() => {
    if (!data) return { events: [] as SituationChartEvent[], unplaced: [] as SituationChartEvent[], scheduled: [] as SituationChartEvent[] };
    return buildSituationChartTimeline({
      anomalies: data.brief.desk2_anomaly.events,
      intelligence: data.brief.desk4_all_intel,
      disclosures: disclosuresQuery.data,
      scheduled: data.event_standby?.standby_events ?? [],
      candles: data.chart_series.candles,
      daily: data.timeframe === "1d",
    });
  }, [data, disclosuresQuery.data]);
  const allActualEvents = useMemo(() => [...timeline.events, ...timeline.unplaced]
    .sort((a, b) => (b.timestampMs ?? 0) - (a.timestampMs ?? 0)), [timeline]);
  const visibleTimelineEvents = useMemo(() => allActualEvents.filter((event) => {
    if (timelineFilter === "all") return true;
    if (timelineFilter === "speech-news") return event.kind === "speech" || event.kind === "news" || event.kind === "rumor";
    return event.kind === timelineFilter;
  }), [allActualEvents, timelineFilter]);
  const visibleScheduledEvents = useMemo(() => timelineFilter === "all" || timelineFilter === "macro" ? timeline.scheduled : [], [timelineFilter, timeline.scheduled]);
  const shownTimelineEvents = showAllTimelineEvents
    ? visibleTimelineEvents
    : [...visibleTimelineEvents.slice(0, 12), ...visibleTimelineEvents.filter((event) => event.key === selectedEventKey && !visibleTimelineEvents.slice(0, 12).some((shown) => shown.key === event.key))];
  const storedAnnotations = data?.chart_annotations ?? noChartAnnotations;
  const visibleAnnotations = useMemo(() => storedAnnotations
    .filter((annotation) => !annotationEdits.deletedIds.includes(annotation.id) && !annotationEdits.hiddenIds.includes(annotation.id))
    .map((annotation) => ({ ...annotation, price: annotationEdits.priceOverrides[annotation.id] ?? annotation.price })), [storedAnnotations, annotationEdits]);
  const annotationMutation = useMutation({
    mutationFn: api.generateSituationChartAnnotations,
    onSuccess: (updated) => queryClient.setQueryData(["situation"], updated),
  });
  const selectEvent = useCallback((event: SituationChartEvent) => {
    setSelectedEventKey(event.key);
    const rowId = event.kind === "anomaly" ? event.key : `timeline-${event.key}`;
    window.setTimeout(() => document.getElementById(rowId)?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 0);
  }, []);
  const commitAnnotationEdits = (next: ChartAnnotationEdits) => {
    if (!annotationContext) return;
    const previous = copyAnnotationEdits(annotationEdits);
    const updated = { ...annotationEditsByContext, [annotationContext]: copyAnnotationEdits(next) };
    setAnnotationUndo({ context: annotationContext, edits: previous });
    setAnnotationEditsByContext(updated);
    saveChartAnnotationEdits(updated);
  };
  const undoAnnotationEdit = () => {
    if (!annotationUndo || annotationUndo.context !== annotationContext) return;
    const updated = { ...annotationEditsByContext, [annotationContext]: copyAnnotationEdits(annotationUndo.edits) };
    setAnnotationEditsByContext(updated);
    saveChartAnnotationEdits(updated);
    setAnnotationUndo(null);
  };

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
  const marketSource = data.source_statuses?.find((source) => source.kind === "market");
  const isMarketDaily = data.timeframe === "1d" && data.theater !== "crypto";

  if (data.data_origin === "UNAVAILABLE") {
    return <section className="panel" aria-labelledby="daily-chart-empty">
      <h1 className="page-title" id="daily-chart-empty">{data.symbol_label} 일간 차트</h1>
      <p role="status">{marketSource?.status === "refresh_failed" ? "시세를 받지 못했어요." : "아직 일간 시세가 없어요."} 상단의 ‘새 자료 받기’로 다시 확인할 수 있어요.</p>
    </section>;
  }

  return (
    <div className="surveillance-desk" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">제1·2본부 · 차트 보조지표 및 이상 매매 감시실</h1>
          <p className="page-desc">
            {isMarketDaily ? "차트와 판단은 지연 일간 자료를 씁니다. 장중 현재가는 따로 표시하고 판단에는 섞지 않아요." : "확정된 봉으로 분석하고, 수 초 단위 현재가는 별도 가격선으로 보여 줘요. 현재가를 분석·감찰 원장에는 반영하지 않아요."}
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

      <div className="surveillance-strip">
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
          annotations={visibleAnnotations}
          timelineEvents={timeline.events}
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
              <summary>AI · 분석 작도선 검토 {storedAnnotations.length}개</summary>
              <div className="chart-annotation-list">
                <p className="field-hint chart-annotation-storage-note">숨김·가격 수정·삭제는 이 브라우저에 저장돼요. AI를 다시 실행해도 가능한 한 유지합니다.</p>
                {annotationUndo?.context === annotationContext && (
                  <button type="button" className="btn btn-sm chart-annotation-undo" onClick={undoAnnotationEdit}>
                    <RotateCcw size={14} aria-hidden="true" /> 마지막 변경 되돌리기
                  </button>
                )}
                {storedAnnotations.length === 0 && <p className="field-hint">표시할 작도선이 없어요.</p>}
                {storedAnnotations.map((annotation) => {
                  const deleted = annotationEdits.deletedIds.includes(annotation.id);
                  const hidden = annotationEdits.hiddenIds.includes(annotation.id);
                  const editedPrice = annotationEdits.priceOverrides[annotation.id] ?? annotation.price;
                  const draft = annotationPriceDrafts[annotation.id] ?? String(editedPrice);
                  return (
                    <div className={`chart-annotation-row${deleted ? " deleted" : hidden ? " hidden" : ""}`} key={annotation.id}>
                      <span className="legend-swatch" style={{ background: annotation.color }} aria-hidden="true" />
                      <div className="chart-annotation-copy">
                        <strong>{annotation.label} · {price(editedPrice)}</strong>
                        <p>{annotation.detail}</p>
                        <small>{annotation.source}{annotation.origin === "ai" ? " · AI 제안" : " · 분석값"} · {data.timeframe_label}</small>
                      </div>
                      <div className="chart-annotation-actions">
                        {!deleted && <label className="chart-annotation-price-field">
                          <span>가격 수정</span>
                          <input
                            aria-label={`${annotation.label} 가격 수정`}
                            type="number"
                            min="0"
                            step="any"
                            value={draft}
                            onChange={(event) => setAnnotationPriceDrafts((current) => ({ ...current, [annotation.id]: event.target.value }))}
                          />
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => {
                              const nextPrice = Number(draft);
                              if (!Number.isFinite(nextPrice) || nextPrice <= 0) return;
                              commitAnnotationEdits({ ...annotationEdits, priceOverrides: { ...annotationEdits.priceOverrides, [annotation.id]: nextPrice } });
                            }}
                          >적용</button>
                        </label>}
                        <div className="chart-annotation-action-buttons">
                          {!deleted && <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={hidden ? `${annotation.label} 차트에 다시 표시` : `${annotation.label} 숨기기`}
                            title={hidden ? "차트에 다시 표시" : "차트에서 숨기기"}
                            onClick={() => commitAnnotationEdits({
                              ...annotationEdits,
                              hiddenIds: hidden
                                ? annotationEdits.hiddenIds.filter((id) => id !== annotation.id)
                                : [...annotationEdits.hiddenIds, annotation.id],
                            })}
                          >{hidden ? <Eye size={14} aria-hidden="true" /> : <EyeOff size={14} aria-hidden="true" />}</button>}
                          {deleted ? <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => commitAnnotationEdits({ ...annotationEdits, deletedIds: annotationEdits.deletedIds.filter((id) => id !== annotation.id) })}
                          >복원</button> : <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            aria-label={`${annotation.label} 삭제`}
                            onClick={() => commitAnnotationEdits({ ...annotationEdits, deletedIds: [...annotationEdits.deletedIds, annotation.id] })}
                          ><Trash2 size={14} aria-hidden="true" /></button>}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </details>
          </section>

          <section className="panel" aria-label="시장 이벤트 타임라인 및 이상 매매 기록" data-testid="anomaly-log-panel">
            <div className="panel-header">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Radar size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
                <h2 className="panel-title">차트 이벤트 타임라인</h2>
              </div>
              <span className={alertSeverityPillClass(d2.alert_level)}>{d2.alert_level}</span>
            </div>

            <p className="desk-prose timeline-summary">
              {d2.summary_line}
            </p>
            <p className="field-hint">표식은 사건 시각과 가격을 비교하는 용도이며 원인으로 확정하지 않아요. 봉에 연결되지 않는 사건은 목록에만 표시합니다.</p>

            {d2.events.length === 0 && (
              <div className="status-banner ok timeline-calm-state" data-testid="anomaly-calm-state">
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <CheckCircle2 size={16} style={{ color: "var(--bull)" }} aria-hidden="true" />
                  <span>이상 매매 특이 동향 없음 · 평온</span>
                </div>
              </div>
            )}

            <div className="timeline-filter-row" role="group" aria-label="이벤트 종류 필터">
              {timelineFilters.map((filter) => (
                <button
                  key={filter.value}
                  type="button"
                  className={`btn btn-sm${timelineFilter === filter.value ? " btn-primary" : ""}`}
                  aria-pressed={timelineFilter === filter.value}
                  onClick={() => { setTimelineFilter(filter.value); setShowAllTimelineEvents(false); }}
                >{filter.label} <span className="timeline-filter-count">{filter.value === "all"
                  ? allActualEvents.length + timeline.scheduled.length
                  : filter.value === "speech-news"
                    ? allActualEvents.filter((event) => event.kind === "speech" || event.kind === "news" || event.kind === "rumor").length
                    : filter.value === "macro"
                      ? allActualEvents.filter((event) => event.kind === "macro").length + timeline.scheduled.length
                      : allActualEvents.filter((event) => event.kind === filter.value).length}</span></button>
              ))}
              {disclosureSymbol && <span className="pill pill-muted timeline-source-status">
                {disclosuresQuery.isLoading ? "공시 확인 중" : disclosuresQuery.isError || disclosuresQuery.data?.status === "error" ? "DART 확인 실패" : `DART ${disclosuresQuery.data?.items.length ?? 0}건`}
              </span>}
            </div>

            <div className="timeline-list" aria-label="종목 관련 사건">
              {visibleTimelineEvents.length === 0 && <p className="field-hint timeline-empty">이 분류에는 표시할 사건이 없어요.</p>}
              {shownTimelineEvents.map((event) => {
                const rowId = event.kind === "anomaly" ? event.key : `timeline-${event.key}`;
                const selected = selectedEventKey === event.key;
                return (
                  <div className={`timeline-event-wrap${selected ? " selected" : ""}${event.url ? " has-link" : ""}`} key={event.key}>
                    <button
                      id={rowId}
                      type="button"
                      className="timeline-event-button"
                      aria-pressed={selected}
                      onClick={() => selectEvent(event)}
                    >
                      <span className={`timeline-event-kind kind-${event.kind}`}>{event.kindLabel}</span>
                      <span className="timeline-event-main">
                        <strong>{event.title}</strong>
                        {selected && event.summary && event.summary !== event.title && <span className="timeline-event-summary">{event.summary}</span>}
                        <span className="timeline-event-meta">
                          {formatSituationChartEventTime(event)} KST · {event.source}
                          {event.receivedAt && ` · 수신 ${kstTime(event.receivedAt)}`}
                          {event.chartTimeSec === null && " · 차트 시각 연결 안 됨"}
                        </span>
                      </span>
                      <span className="timeline-event-side">
                        {event.severity && <span className={alertSeverityPillClass(event.severity)}>{event.severity}</span>}
                        {event.price !== null && <span className="num muted">{price(event.price)}</span>}
                        {event.volumeMultiple !== null && <span className="num muted">거래량 {event.volumeMultiple.toFixed(1)}배</span>}
                      </span>
                    </button>
                    {event.url && <a
                      className="timeline-external-link"
                      href={event.url}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={`${event.title} 원문 열기`}
                    ><ExternalLink size={14} aria-hidden="true" /></a>}
                  </div>
                );
              })}
            </div>
            {!showAllTimelineEvents && visibleTimelineEvents.length > 12 && <button type="button" className="btn btn-sm timeline-show-more" onClick={() => setShowAllTimelineEvents(true)}>
              나머지 사건 {visibleTimelineEvents.length - 12}건 보기
            </button>}
            {showAllTimelineEvents && visibleTimelineEvents.length > 12 && <button type="button" className="btn btn-sm timeline-show-more" onClick={() => setShowAllTimelineEvents(false)}>
              최근 사건만 보기
            </button>}

            {visibleScheduledEvents.length > 0 && <div className="timeline-schedule">
              <h3><CalendarClock size={15} aria-hidden="true" /> 예정된 거시 일정</h3>
              <p className="field-hint">일정 시각은 사건 발생 또는 발표 확인을 뜻하지 않아 가격 차트에는 표식을 놓지 않습니다.</p>
              {visibleScheduledEvents.slice(0, 12).map((event) => (
                <article className="timeline-schedule-item" key={event.key}>
                  <span className="timeline-event-kind kind-macro">일정</span>
                  <div><strong>{event.title}</strong><p>{event.summary}</p><small>{formatSituationChartEventTime(event)} KST · {event.severity || "영향 미분류"}</small></div>
                </article>
              ))}
            </div>}
          </section>
        </div>
      </div>
    </div>
  );
}
