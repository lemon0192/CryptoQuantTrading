import { useQuery } from "@tanstack/react-query";
import { Activity, CheckCircle2, Radar } from "lucide-react";
import { api } from "../../api/client";
import { SituationTechnicalChart } from "../../components/SituationTechnicalChart";
import { alertSeverityPillClass, formatInstrumentPrice } from "../../utils/situationFormat";

export function ChartSurveillancePage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });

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
        <strong>차트 감시실 데이터를 불러오지 못했어요. 상단 일제 상황 갱신 버튼으로 다시 시도해 주세요.</strong>
      </div>
    );
  }

  const d1 = data.brief.desk1_technical;
  const d2 = data.brief.desk2_anomaly;
  const currency = data.instrument?.currency;
  const fmtPx = (v: number | null | undefined) => formatInstrumentPrice(v, currency);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">제1·2본부 · 차트 보조지표 및 이상 매매 감시실</h1>
          <p className="page-desc">
            이동평균 추세선, 변동성 가격 통로, 과열·침체 지표(RSI)와 실제 호가창에서 터진 대량 거래·꼬리 쏠림 흔적을 동시에 감식합니다.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span className="pill pill-accent">{d1.trend_label}</span>
          <span className={alertSeverityPillClass(d2.alert_level)}>
            이상 매매 경보: {d2.alert_level}
          </span>
        </div>
      </div>

      {/* Key numeric strip */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">현재 기준 가격</span>
          <span className="kpi-value">{fmtPx(d1.latest_close)}</span>
          <span className="kpi-hint">
            직전 봉 대비 {d1.price_change_pct >= 0 ? "+" : ""}
            {d1.price_change_pct.toFixed(2)}%
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">단기 · 장기 이동평균</span>
          <span className="kpi-value">
            {fmtPx(d1.sma_fast)} / {fmtPx(d1.sma_slow)}
          </span>
          <span className="kpi-hint">
            {d1.sma_fast_period}봉 평균 vs {d1.sma_slow_period}봉 평균
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">핵심 방어 지지선 · 돌파 저항선</span>
          <span className="kpi-value">
            {fmtPx(d1.support_price)} · {fmtPx(d1.resistance_price)}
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
          desk1={d1}
          desk2={d2}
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
                    통로 상단 {fmtPx(d1.channel_upper)} · 중심 {fmtPx(d1.channel_middle)} · 하단{" "}
                    {fmtPx(d1.channel_lower)}
                  </div>
                ) : null}
              </div>
            </div>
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
              <div className="intel-layer-grid" style={{ maxHeight: 360, overflowY: "auto" }}>
                {[...d2.events].reverse().map((ev) => (
                  <div key={`${ev.timestamp_ms}-${ev.kind}`} className="intel-layer-row">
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
                      포착 시각 {ev.iso_time.replace("T", " ").slice(0, 16)} UTC · 체결가{" "}
                      {fmtPx(ev.price)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
