import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Compass,
  Landmark,
  Radar,
  Scale,
  ShieldAlert,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import {
  alertSeverityPillClass,
  directionPillClass,
  formatInstrumentPrice,
  postureToneClass,
  trustTierPillClass,
} from "../../utils/situationFormat";

type DetailTab = "desks" | "periodic" | "holdings";

const POSTURE_SIMPLE_KO: Record<number, string> = {
  1: "위험 · 방어 우선",
  2: "주의 · 하락 경계",
  3: "관망 · 방향 탐색",
  4: "우호적 · 상승 우위",
  5: "강세 · 추세 확산",
};

export function ExecutiveBriefPage() {
  const queryClient = useQueryClient();
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [detailTab, setDetailTab] = useState<DetailTab>("desks");
  const [holdSym, setHoldSym] = useState("005930");
  const [holdWeight, setHoldWeight] = useState("25");

  const { data, isLoading, error } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });

  const addHoldingMutation = useMutation({
    mutationFn: api.upsertHolding,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
    },
  });

  const removeHoldingMutation = useMutation({
    mutationFn: api.deleteHolding,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
    },
  });

  const contextMutation = useMutation({
    mutationFn: ({ symbol, timeframe }: { symbol: string; timeframe: string }) =>
      api.setSituationContext(symbol, timeframe),
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
    },
  });

  if (isLoading && !data) {
    return (
      <div className="panel">
        <p className="desk-prose">최신 시장 요약 정보를 불러오고 있어요.</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="status-banner error">
        <div>
          <strong>첫 화면을 불러오지 못했어요.</strong>
          <span style={{ marginLeft: 8 }}>오른쪽 위 '새로고침' 버튼을 눌러 다시 시도해 주세요.</span>
        </div>
      </div>
    );
  }

  const { brief } = data;
  const d1 = brief.desk1_technical;
  const d2 = brief.desk2_anomaly;
  const d5 = brief.desk5_verification;
  const d6 = brief.desk6_red_team;
  const currency = data.instrument?.currency;
  const fmtPx = (v: number | null | undefined) => formatInstrumentPrice(v, currency);

  const tone = postureToneClass(brief.posture_level);
  const simplePosture = POSTURE_SIMPLE_KO[brief.posture_level] ?? brief.posture_label;
  const changeSign = d1.price_change_pct >= 0 ? "+" : "";
  const topOfficial = brief.desk3_official_remarks[0];
  const watch = d6.invalidation_watch;
  const freshness = brief.freshness;
  const consensus = data.timeframe_consensus;
  const sourceStatuses = data.source_statuses ?? [];
  const marketOverviews = data.market_overviews ?? [];
  const activeMarket = marketOverviews.find((m) => m.active) ?? marketOverviews[0];

  const selectSymbol = (sym: string, theaterKey: string) => {
    const nextTf = theaterKey === "crypto" ? data.timeframe : "1d";
    contextMutation.mutate({ symbol: sym, timeframe: nextTf });
  };

  const watchToneClass =
    watch?.status === "breached" ? "breached" : watch?.status === "approaching" ? "approaching" : "";
  const watchPillClass =
    watch?.status === "breached"
      ? "pill-bear"
      : watch?.status === "approaching"
        ? "pill-warn"
        : "pill-bull";

  const sourceStateLabel = (status: string): string => {
    if (status === "ok") return "정상";
    if (status === "cached") return "캐시";
    if (status === "seed" || status === "fallback") return "예시";
    if (status === "circuit_open") return "대기";
    return "지연";
  };

  const sourcePillClass = (status: string): string => {
    if (status === "ok" || status === "cached") return "pill-bull";
    if (status === "seed" || status === "fallback") return "pill-muted";
    return "pill-warn";
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {data.feed_warnings.length > 0 ? (
        <div className="status-banner warn" role="status">
          <strong>일부 외부 연결 지연:</strong>
          <span style={{ marginLeft: 8 }}>{data.feed_warnings[0]}</span>
        </div>
      ) : null}

      {/* 0. Top-Down Market Overview (4 Markets -> Child Instruments Drill-Down) */}
      {marketOverviews.length > 0 ? (
        <section style={{ display: "flex", flexDirection: "column", gap: 8 }} aria-label="4대 시장 시황 한눈에">
          <div className="market-overview-grid" data-testid="market-overview-grid">
            {marketOverviews.map((mkt) => (
              <button
                key={mkt.theater}
                type="button"
                className={`market-overview-card ${mkt.active ? "active" : ""}`}
                onClick={() => selectSymbol(mkt.benchmark_symbol, mkt.theater)}
                disabled={contextMutation.isPending}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, width: "100%" }}>
                  <span style={{ fontWeight: 700, fontSize: "0.9rem" }}>{mkt.title}</span>
                  <span className={`pill ${mkt.is_trading_active ? "pill-bull" : "pill-muted"}`}>
                    {mkt.session_label || "대기"}
                  </span>
                </div>
                <div className="num" style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
                  <span style={{ fontSize: "1.02rem", fontWeight: 700 }}>
                    {formatInstrumentPrice(mkt.benchmark_price, mkt.benchmark_currency)}
                  </span>
                  <span
                    style={{
                      fontSize: "0.82rem",
                      fontWeight: 700,
                      color:
                        mkt.benchmark_change_pct > 0
                          ? "var(--bull)"
                          : mkt.benchmark_change_pct < 0
                            ? "var(--bear)"
                            : "var(--text-secondary)",
                    }}
                  >
                    {mkt.benchmark_change_pct >= 0 ? "+" : ""}
                    {mkt.benchmark_change_pct.toFixed(2)}%
                  </span>
                </div>
                <div className="muted" style={{ fontSize: "0.77rem", lineHeight: 1.4 }}>
                  {mkt.benchmark_label} 기준 · {mkt.summary_line}
                </div>
              </button>
            ))}
          </div>

          {activeMarket ? (
            <div className="market-drilldown-bar" data-testid="market-drilldown-bar">
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <span style={{ fontWeight: 700, fontSize: "0.84rem", color: "var(--accent)" }}>
                  {activeMarket.title} 소속 종목
                </span>
                {activeMarket.symbols.map((item) => (
                  <button
                    key={item.symbol}
                    type="button"
                    className={`btn btn-sm ${item.active ? "btn-primary" : ""}`}
                    onClick={() => selectSymbol(item.symbol, activeMarket.theater)}
                    disabled={contextMutation.isPending}
                  >
                    <span>{item.label}</span>
                    <span className="num" style={{ opacity: 0.9 }}>
                      {formatInstrumentPrice(item.price, item.currency)} ({item.change_pct >= 0 ? "+" : ""}
                      {item.change_pct.toFixed(1)}%)
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      ) : null}

      {/* 1. Hero Summary: 5-Second Scan */}
      <section className="pdb-dossier" aria-label="핵심 시장 요약">
        <div className="pdb-dossier-head">
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <h1 className="pdb-headline" style={{ margin: 0 }}>
                {simplePosture}
              </h1>
              <span
                className={`pill ${
                  tone === "bull" ? "pill-bull" : tone === "warn" ? "pill-warn" : "pill-bear"
                } num`}
              >
                {brief.posture_label}
              </span>
              {freshness ? (
                <span
                  className={`pill ${
                    freshness.level === "fresh"
                      ? "pill-bull"
                      : freshness.level === "seed"
                        ? "pill-muted"
                        : "pill-warn"
                  }`}
                  data-testid="data-freshness-badge"
                  title={freshness.notice}
                >
                  {freshness.label}
                </span>
              ) : null}
            </div>

            <div className="pdb-submeta" style={{ marginTop: 6 }}>
              <span className="num" style={{ fontWeight: 700, fontSize: "1.02rem", color: "var(--text-primary)" }}>
                {data.symbol_label} · {fmtPx(d1.latest_close)}{" "}
                <span style={{ color: d1.price_change_pct >= 0 ? "var(--bull)" : "var(--bear)" }}>
                  ({changeSign}
                  {d1.price_change_pct.toFixed(2)}%)
                </span>
              </span>
              <span>·</span>
              <span>{data.timeframe_label}</span>
              {data.theater_label && data.session_status ? (
                <span
                  className={`pill ${data.session_status.is_trading_active ? "pill-accent" : "pill-muted"}`}
                  data-testid="theater-session-badge"
                >
                  {data.theater_label} · {data.session_status.state_label}
                </span>
              ) : null}
            </div>
          </div>

          <div className="posture-box" aria-label="시장 분위기 5단계">
            <div className="posture-pips" aria-hidden="true">
              {[1, 2, 3, 4, 5].map((lvl) => (
                <div
                  key={lvl}
                  className={`posture-pip ${lvl <= brief.posture_level ? `active-${tone}` : ""}`}
                />
              ))}
            </div>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                gap: 10,
                fontSize: "0.75rem",
                color: "var(--text-muted)",
              }}
            >
              <span>방어</span>
              <span className="num">점수 {brief.composite_score > 0 ? `+${brief.composite_score}` : brief.composite_score}</span>
              <span>강세</span>
            </div>
          </div>
        </div>

        {/* Compact Market Status + Event Strip */}
        {(data.theater_sessions?.length || data.event_standby) ? (
          <div className="theater-status-bar">
            {data.theater_sessions && data.theater_sessions.length > 0 ? (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }} data-testid="theater-status-strip">
                {data.theater_sessions.map((ts) => (
                  <span
                    key={ts.theater}
                    className={`pill ${ts.is_trading_active ? "pill-bull" : "pill-muted"}`}
                    title={`한국 시각 ${ts.kst_time_str}`}
                  >
                    {ts.theater_label} · {ts.state_label}
                  </span>
                ))}
              </div>
            ) : null}
            {data.event_standby ? (
              <span
                className={`pill ${data.event_standby.is_standby ? "pill-warn" : "pill-muted"}`}
                data-testid="event-standby-strip"
              >
                {data.event_standby.standby_label}
              </span>
            ) : null}
          </div>
        ) : null}

        {data.brief_delta ? (
          <div className="muted" style={{ fontSize: "0.8rem" }} data-testid="brief-delta-line">
            직전 대비 변화: {data.brief_delta}
          </div>
        ) : null}

        {/* Core 3-Line Summary + Direction Probability */}
        <div className="verdict-grid">
          <div className="vip-lines" data-testid="vip-three-lines">
            <div className="vip-line-row">
              <span className="vip-line-tag">핵심 본질</span>
              <p className="vip-line-text">{brief.vip_summary.essence}</p>
            </div>
            <div className="vip-line-row">
              <span className="vip-line-tag">신호 일치</span>
              <p className="vip-line-text">{brief.vip_summary.crosscheck}</p>
            </div>
            <div className="vip-line-row">
              <span className="vip-line-tag">지금 할 일</span>
              <p className="vip-line-text" style={{ fontWeight: 600 }}>
                {brief.vip_summary.directive}
              </p>
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 10 }}>
            <div className="prob-strip">
              <div className="prob-labels">
                <span style={{ color: "var(--bull)" }}>오를 확률 {brief.up_prob_pct}%</span>
                <span style={{ color: "var(--accent)" }}>횡보 {brief.flat_prob_pct}%</span>
                <span style={{ color: "var(--bear)" }}>내릴 확률 {brief.down_prob_pct}%</span>
              </div>
              <div className="prob-track" role="img" aria-label={`상승 ${brief.up_prob_pct}%, 횡보 ${brief.flat_prob_pct}%, 하락 ${brief.down_prob_pct}%`}>
                <div className="prob-seg-bull" style={{ width: `${brief.up_prob_pct}%` }} />
                <div className="prob-seg-flat" style={{ width: `${brief.flat_prob_pct}%` }} />
                <div className="prob-seg-bear" style={{ width: `${brief.down_prob_pct}%` }} />
              </div>
            </div>

            {consensus && consensus.votes.length > 0 ? (
              <div className="consensus-strip" data-testid="timeframe-consensus">
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.81rem", fontWeight: 700 }}>
                  <Activity size={14} style={{ color: "var(--accent)" }} aria-hidden="true" />
                  <span>{consensus.summary_line}</span>
                </div>
                <div className="consensus-votes">
                  {consensus.votes.map((v) => (
                    <span
                      key={v.timeframe}
                      className={`pill ${
                        v.stance === "bullish" ? "pill-bull" : v.stance === "bearish" ? "pill-bear" : "pill-muted"
                      }`}
                    >
                      {v.label.replace(" 흐름", "")} · {v.stance_label}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        </div>

        {/* Compact Top-3 Market Links */}
        {data.cross_market?.vip_agendas?.length ? (
          <div className="vip-agenda-grid" data-testid="vip-agenda-cards">
            {data.cross_market.vip_agendas.map((ag) => (
              <div key={ag.agenda_id} className="vip-agenda-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", fontWeight: 700 }}>
                    {ag.tag}
                  </span>
                  <span
                    className={`pill ${
                      ag.tone === "warn" ? "pill-warn" : ag.tone === "bull" ? "pill-bull" : "pill-muted"
                    }`}
                  >
                    {ag.title}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--text-secondary)", lineHeight: 1.45 }}>
                  {ag.detail}
                </p>
              </div>
            ))}
          </div>
        ) : null}
      </section>

      {/* 2. Verification & Stop-Loss / Counter-Thesis (2 Columns) */}
      <section className="cross-redteam-grid" aria-label="신호 검증 및 반대 의견">
        <article className="verdict-panel crosscheck">
          <div className="desk-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Scale size={16} style={{ color: "var(--accent)" }} aria-hidden="true" />
              <h2 className="desk-dept-title" style={{ margin: 0 }}>
                신호 검증 (뉴스·차트 대조)
              </h2>
            </div>
            <span className="pill pill-accent">{d5.alignment_status}</span>
          </div>

          <div style={{ fontWeight: 700, fontSize: "0.96rem", color: "var(--text-primary)" }}>
            {d5.pattern_title}
          </div>
          <p className="desk-prose">{d5.summary_verdict}</p>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: "auto" }}>
            <span className="pill pill-brass num">확인 근거 {d5.verified_count}건</span>
            <span className="pill pill-warn num">루머 제외 {d5.quarantined_rumor_count}건</span>
            {d5.evidence_links && d5.evidence_links.length > 0 ? (
              <button
                type="button"
                className="btn btn-sm"
                data-testid="toggle-evidence-btn"
                aria-expanded={evidenceOpen}
                onClick={() => setEvidenceOpen((prev) => !prev)}
                style={{ marginLeft: "auto" }}
              >
                <span>근거 {d5.evidence_links.length}건</span>
                {evidenceOpen ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
              </button>
            ) : null}
          </div>

          {evidenceOpen && d5.evidence_links && d5.evidence_links.length > 0 ? (
            <div className="evidence-trace-list" data-testid="evidence-trace-list">
              {d5.evidence_links.map((ev) => (
                <div key={ev.ref_id} className="evidence-trace-item">
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6, flexWrap: "wrap" }}>
                    <span style={{ fontWeight: 700 }}>{ev.title}</span>
                    <span className={directionPillClass(ev.stance)}>{ev.category_label}</span>
                  </div>
                  <div className="secondary">{ev.reason}</div>
                </div>
              ))}
            </div>
          ) : null}
        </article>

        <article className="verdict-panel redteam">
          <div className="desk-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldAlert size={16} style={{ color: "var(--bear)" }} aria-hidden="true" />
              <h2 className="desk-dept-title" style={{ margin: 0 }}>
                반대 의견 · 판단 취소 기준선
              </h2>
            </div>
            {watch ? (
              <span className={`pill ${watchPillClass}`} data-testid="invalidation-watch-badge">
                {watch.status_label}
              </span>
            ) : (
              <span className="pill pill-bear">위험 점검</span>
            )}
          </div>

          <div style={{ fontWeight: 700, fontSize: "0.96rem", color: "var(--text-primary)" }}>
            {d6.dissent_headline}
          </div>

          <div className={`invalidation-callout ${watchToneClass}`} data-testid="redteam-invalidation">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, flexWrap: "wrap", fontWeight: 700, marginBottom: 4 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <AlertTriangle size={14} aria-hidden="true" />
                <span className="num">이 가격 깨지면 판단 취소: {fmtPx(d6.invalidation_price)}</span>
              </div>
              {watch ? (
                <span className="num" style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                  마감 종가 {fmtPx(watch.checked_closed_close)}
                </span>
              ) : null}
            </div>
            <div>{d6.invalidation_rule}</div>
          </div>
        </article>
      </section>

      {/* 3. US -> KR Pre-Open & Disclosures (Compact 2-Col) */}
      {(data.kr_preopen_brief || (data.disclosures && data.disclosures.length > 0)) ? (
        <section className="verdict-grid" aria-label="한국장 개장 전 요약 및 공시" data-testid="phase15-kr-disclosure-panel">
          {data.kr_preopen_brief ? (
            <article className="desk-card">
              <div className="desk-card-head">
                <span className="desk-dept-title">미국 밤장 → 한국 개장 전 브리핑</span>
                <span className={directionPillClass(data.kr_preopen_brief.kr_outlook_tone === "bull" ? "bullish" : data.kr_preopen_brief.kr_outlook_tone === "bear" ? "bearish" : "neutral")}>
                  {data.kr_supply ? data.kr_supply.regime_label : "수급 대기"}
                </span>
              </div>
              <div style={{ fontWeight: 700, fontSize: "0.93rem" }}>{data.kr_preopen_brief.headline}</div>
              <p className="desk-prose" style={{ fontSize: "0.82rem" }}>{data.kr_preopen_brief.us_session_summary}</p>
              {data.kr_supply ? (
                <div className="num muted" style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: "0.79rem" }}>
                  <span>외국인 {data.kr_supply.foreign_net_krw_100m > 0 ? "+" : ""}{data.kr_supply.foreign_net_krw_100m}억</span>
                  <span>기관 {data.kr_supply.institution_net_krw_100m > 0 ? "+" : ""}{data.kr_supply.institution_net_krw_100m}억</span>
                  <span>공매도 {data.kr_supply.short_ratio_pct.toFixed(1)}%</span>
                </div>
              ) : null}
            </article>
          ) : null}

          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">공시 점검 · 위험 신호 ⑦~⑫</span>
              <span className="pill pill-brass num">공시 {data.disclosures?.length ?? 0}건</span>
            </div>
            {data.cross_checks_7_12 && data.cross_checks_7_12.length > 0 ? (
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {data.cross_checks_7_12.map((cc) => (
                  <span
                    key={cc.key}
                    className={`pill ${cc.triggered ? (cc.tone === "bear" ? "pill-bear" : "pill-warn") : "pill-muted"}`}
                    title={cc.detail}
                  >
                    {cc.code} {cc.title}{cc.triggered ? " · 경보" : ""}
                  </span>
                ))}
              </div>
            ) : null}
            {data.disclosures && data.disclosures.length > 0 ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 5, marginTop: 4 }}>
                {data.disclosures.slice(0, 2).map((disc) => (
                  <div key={disc.disclosure_id} className="evidence-trace-item">
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 6, flexWrap: "wrap" }}>
                      <span style={{ fontWeight: 700, fontSize: "0.82rem" }}>
                        [{disc.source_label}] {disc.company_name}
                      </span>
                      <span className={disc.is_dilution ? "pill pill-bear" : "pill pill-brass"}>
                        {disc.category_label}
                      </span>
                    </div>
                    <div className="secondary">{disc.title}</div>
                  </div>
                ))}
              </div>
            ) : null}
          </article>
        </section>
      ) : null}

      {/* 4. Tabbed Detail Deck (One panel at a time to prevent vertical bloat) */}
      <section className="panel" aria-label="세부 정보 탭">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <div className="ops-tab-bar" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={detailTab === "desks"}
              className={`btn btn-sm ${detailTab === "desks" ? "btn-primary" : ""}`}
              onClick={() => setDetailTab("desks")}
            >
              차트 · 수급 · 발언 · 뉴스
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={detailTab === "periodic"}
              className={`btn btn-sm ${detailTab === "periodic" ? "btn-primary" : ""}`}
              onClick={() => setDetailTab("periodic")}
            >
              정기 보고 ({data.periodic_reports?.length ?? 0})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={detailTab === "holdings"}
              className={`btn btn-sm ${detailTab === "holdings" ? "btn-primary" : ""}`}
              onClick={() => setDetailTab("holdings")}
            >
              내 보유 종목 ({data.holdings_exposure?.length ?? 0})
            </button>
          </div>
          <Link to="/scenarios" className="btn btn-sm">
            <Compass size={14} aria-hidden="true" />
            <span>시나리오 · 질문하기</span>
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>

        {detailTab === "desks" ? (
          <div className="desk-summary-grid">
            <article className="desk-card">
              <div className="desk-card-head">
                <span className="desk-dept-title">차트 흐름</span>
                <span className="pill pill-accent">{d1.trend_label}</span>
              </div>
              <div className="num muted" style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: "0.81rem" }}>
                <span>지지 {fmtPx(d1.support_price)}</span>
                <span>저항 {fmtPx(d1.resistance_price)}</span>
                <span>RSI {d1.rsi_14 !== null ? d1.rsi_14.toFixed(1) : "-"}</span>
              </div>
              <Link to="/surveillance" className="btn btn-sm" style={{ alignSelf: "flex-start" }}>
                <span>차트 자세히 보기</span>
              </Link>
            </article>

            <article className="desk-card">
              <div className="desk-card-head">
                <span className="desk-dept-title">거래량 · 자금 흐름</span>
                <span className={alertSeverityPillClass(d2.alert_level)}>{d2.alert_level}</span>
              </div>
              <div className="num muted" style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: "0.81rem" }}>
                <span>{d2.flow_bias_label}</span>
                <span>거래량 {d2.latest_volume_multiple.toFixed(2)}배</span>
                <span>특이 징후 {d2.recent_anomaly_count}건</span>
              </div>
              <Link to="/surveillance" className="btn btn-sm" style={{ alignSelf: "flex-start" }}>
                <Radar size={13} aria-hidden="true" />
                <span>이상 거래 보기</span>
              </Link>
            </article>

            <article className="desk-card">
              <div className="desk-card-head">
                <span className="desk-dept-title">공직자 · 정책 발언</span>
                {topOfficial ? (
                  <span className={directionPillClass(topOfficial.direction)}>{topOfficial.direction_label}</span>
                ) : (
                  <span className="pill pill-muted">대기</span>
                )}
              </div>
              <p className="desk-prose" style={{ fontSize: "0.83rem" }}>
                {topOfficial ? `${topOfficial.speaker_name}: ${topOfficial.hidden_context}` : "등록된 공식 발언이 없습니다."}
              </p>
              <Link to="/intelligence" className="btn btn-sm" style={{ alignSelf: "flex-start" }}>
                <Landmark size={13} aria-hidden="true" />
                <span>발언 해독 보기</span>
              </Link>
            </article>

            <article className="desk-card">
              <div className="desk-card-head">
                <span className="desk-dept-title">주요 뉴스 · 첩보</span>
                <span className="pill pill-muted num">{brief.desk4_all_intel.length}건</span>
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {brief.desk4_all_intel.slice(0, 2).map((item) => (
                  <span key={item.intel_id} className={trustTierPillClass(item.trust_tier)}>
                    {item.trust_tier_label} · {item.speaker_name}
                  </span>
                ))}
              </div>
              <Link to="/intelligence" className="btn btn-sm" style={{ alignSelf: "flex-start" }}>
                <span>뉴스 · 첩보 입력</span>
              </Link>
            </article>
          </div>
        ) : null}

        {detailTab === "periodic" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }} data-testid="phase16-ops-panel">
            {data.periodic_reports && data.periodic_reports.length > 0 ? (
              data.periodic_reports.slice(0, 4).map((rep) => (
                <div key={rep.report_id} className="evidence-trace-item">
                  <div style={{ fontWeight: 700, fontSize: "0.84rem" }}>{rep.headline}</div>
                  <div className="secondary">{rep.summary}</div>
                </div>
              ))
            ) : (
              <p className="desk-prose">정기 보고 시각이 되면 자동으로 기록됩니다.</p>
            )}
          </div>
        ) : null}

        {detailTab === "holdings" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <input
                type="text"
                className="control-input"
                aria-label="보유 종목 코드"
                value={holdSym}
                onChange={(e) => setHoldSym(e.target.value)}
                style={{ width: 100 }}
                placeholder="BTCUSDT"
              />
              <input
                type="number"
                className="control-input"
                aria-label="보유 비중(%)"
                value={holdWeight}
                onChange={(e) => setHoldWeight(e.target.value)}
                style={{ width: 84 }}
                min={1}
                max={100}
              />
              <button
                type="button"
                className="btn btn-sm btn-primary"
                data-testid="add-holding-btn"
                onClick={() => addHoldingMutation.mutate({ symbol: holdSym, weight_pct: Number(holdWeight) || 10 })}
                disabled={addHoldingMutation.isPending}
              >
                <span>관제 등록</span>
              </button>
              <span className="muted" style={{ fontSize: "0.78rem" }}>로컬 저장 전용 · 주문 기능 없음</span>
            </div>
            {data.holdings_exposure && data.holdings_exposure.length > 0 ? (
              data.holdings_exposure.map((h) => (
                <div key={h.holding_id} className="evidence-trace-item">
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6, alignItems: "center" }}>
                    <span style={{ fontWeight: 700 }}>{h.symbol} ({h.weight_pct}%)</span>
                    <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <span className={`pill ${h.risk_level === "경계" ? "pill-bear" : h.risk_level === "주의" || h.risk_level === "점검" ? "pill-warn" : "pill-bull"}`}>
                        {h.risk_level}
                      </span>
                      <button type="button" className="btn btn-sm" onClick={() => removeHoldingMutation.mutate(h.holding_id)}>
                        삭제
                      </button>
                    </div>
                  </div>
                  <div className="secondary">{h.impact_summary}</div>
                </div>
              ))
            ) : (
              <p className="desk-prose">보유 종목과 비중을 적으면 현재 시장·공시 위험이 내 계좌에 미치는 영향을 알려줍니다.</p>
            )}
          </div>
        ) : null}
      </section>

      {/* 5. Compact Source Status Footer */}
      {(sourceStatuses.length > 0 || data.ai_stats) ? (
        <section className="source-health-strip" aria-label="외부 연결 상태" data-testid="source-status-strip">
          <span style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--text-muted)" }}>연결 상태</span>
          {sourceStatuses.map((src) => (
            <span key={`${src.kind}-${src.name}`} className={`pill ${sourcePillClass(src.status)}`} title={src.message}>
              {src.name} · {sourceStateLabel(src.status)}
            </span>
          ))}
          {data.ai_stats ? (
            <span className="pill pill-muted num" style={{ marginLeft: "auto" }}>
              {data.ai_stats.configured
                ? `AI ${data.ai_stats.daily_used}/${data.ai_stats.daily_limit}회`
                : "규칙 엔진 모드"}
            </span>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
