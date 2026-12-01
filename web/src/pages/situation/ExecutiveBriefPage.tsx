import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Compass,
  FileCheck2,
  History,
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
  formatUsdPrice,
  postureToneClass,
  trustTierPillClass,
} from "../../utils/situationFormat";

export function ExecutiveBriefPage() {
  const queryClient = useQueryClient();
  const [evidenceOpen, setEvidenceOpen] = useState(false);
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

  if (isLoading && !data) {
    return (
      <div className="panel">
        <p className="desk-prose">6개 전담 참모 본부의 최신 브리핑 서류를 불러오고 있어요.</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="status-banner error">
        <div>
          <strong>집무실 브리핑 보드를 불러오지 못했어요.</strong>
          <span style={{ marginLeft: 8 }}>상단 일제 상황 갱신 버튼을 눌러 다시 시도해 주세요.</span>
        </div>
      </div>
    );
  }

  const { brief } = data;
  const d1 = brief.desk1_technical;
  const d2 = brief.desk2_anomaly;
  const d5 = brief.desk5_verification;
  const d6 = brief.desk6_red_team;
  const tone = postureToneClass(brief.posture_level);
  const topOfficial = brief.desk3_official_remarks[0];
  const changeSign = d1.price_change_pct >= 0 ? "+" : "";
  const freshness = brief.freshness;
  const watch = d6.invalidation_watch;
  const consensus = data.timeframe_consensus;
  const sourceStatuses = data.source_statuses ?? [];

  const freshnessPillClass =
    freshness?.level === "fresh"
      ? "pill-bull"
      : freshness?.level === "stale"
        ? "pill-bear"
        : "pill-warn";

  const watchToneClass =
    watch?.status === "breached"
      ? "breached"
      : watch?.status === "approaching"
        ? "approaching"
        : "safe";

  const watchPillClass =
    watch?.status === "breached"
      ? "pill-bear"
      : watch?.status === "approaching"
        ? "pill-warn"
        : "pill-bull";

  const sourcePillClass = (st: string) => {
    if (st === "ok" || st === "cached") return "pill-bull";
    if (st === "fallback" || st === "seed") return "pill-warn";
    return "pill-bear";
  };

  const sourceStateLabel = (st: string) => {
    if (st === "ok") return "정상";
    if (st === "cached") return "캐시";
    if (st === "fallback") return "예비";
    if (st === "seed") return "예시";
    if (st === "circuit_open") return "차단";
    return "지연";
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {data.feed_warnings.length > 0 ? (
        <div className="status-banner warn" role="status">
          <div>
            <strong>외부 연결 안내</strong>
            <span style={{ marginLeft: 8 }}>{data.feed_warnings.join(" · ")}</span>
          </div>
        </div>
      ) : null}

      {/* Presidential Daily Brief Dossier */}
      <section className="pdb-dossier" aria-label="VIP 일일 종합 결재판">
        <div className="pdb-dossier-head">
          <div>
            <div className="pdb-seal-kicker">
              <FileCheck2 size={14} aria-hidden="true" />
              <span>백악관 상황실 일일 종합 보고서 · 최고 결정권자 결재용</span>
            </div>
            <h1 className="pdb-headline">{brief.posture_label}</h1>
            <div className="pdb-submeta">
              <span className="num" style={{ fontWeight: 700, color: "var(--text-primary)" }}>
                {data.symbol_label} · {formatUsdPrice(d1.latest_close)} (
                <span style={{ color: d1.price_change_pct >= 0 ? "var(--bull)" : "var(--bear)" }}>
                  {changeSign}
                  {d1.price_change_pct.toFixed(2)}%
                </span>
                )
              </span>
              <span>·</span>
              <span>{data.timeframe_label}</span>
              <span>·</span>
              <span className={`pill ${data.is_delayed ? "pill-warn" : "pill-muted"}`}>
                {data.is_delayed ? "지연 시세 · " : ""}
                {data.data_origin_label}
              </span>
              {data.theater_label && data.session_status ? (
                <span
                  className={`pill ${data.session_status.is_trading_active ? "pill-accent" : "pill-muted"}`}
                  data-testid="theater-session-badge"
                  title={`한국 시각 ${data.session_status.kst_time_str} (${data.session_status.local_timezone}: ${data.session_status.local_time_str})`}
                >
                  {data.theater_label} · {data.session_status.state_label}
                </span>
              ) : null}
              {freshness ? (
                <span
                  className={`pill ${freshnessPillClass}`}
                  title={freshness.notice}
                  data-testid="data-freshness-badge"
                >
                  {freshness.label}
                  {freshness.stale_minutes > 0 ? ` (${freshness.stale_minutes}분 경과)` : ""}
                </span>
              ) : null}
              {data.last_refreshed_at ? (
                <span className="muted num">기준 시각 {data.last_refreshed_at}</span>
              ) : null}
            </div>
          </div>

          <div className="posture-box" aria-label="시장 경계 태세 계기판">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)" }}>
                시장 경계 태세 (5단계)
              </span>
              <span
                className={`pill ${
                  tone === "bull" ? "pill-bull" : tone === "warn" ? "pill-warn" : "pill-bear"
                } num`}
              >
                {brief.posture_level} / 5단계
              </span>
            </div>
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
                gap: 12,
                fontSize: "0.75rem",
                color: "var(--text-muted)",
              }}
            >
              <span>1단계 전면 방어</span>
              <span className="num">종합지수 {brief.composite_score > 0 ? `+${brief.composite_score}` : brief.composite_score}</span>
              <span>5단계 강세 순항</span>
            </div>
          </div>
        </div>

        {/* Theater Status Strip (Crypto / US / Macro) + 48h Event Standby Strip */}
        {(data.theater_sessions?.length || data.event_standby) ? (
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              gap: 8,
              alignItems: "center",
              justifyContent: "space-between",
              padding: "10px 12px",
              borderRadius: 10,
              background: "rgba(15, 23, 42, 0.55)",
              border: "1px solid var(--border-subtle)",
              marginBottom: 12,
            }}
          >
            {data.theater_sessions && data.theater_sessions.length > 0 ? (
              <div
                style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}
                data-testid="theater-status-strip"
              >
                {data.theater_sessions.map((ts) => (
                  <span
                    key={ts.theater}
                    className={`pill ${ts.is_trading_active ? "pill-accent" : "pill-muted"}`}
                    title={`한국 시각 ${ts.kst_time_str}`}
                  >
                    {ts.theater_label} · {ts.state_label}
                    {ts.is_delayed ? " (지연)" : ""}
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

        {/* What changed since previous report */}
        {data.brief_delta ? (
          <div className="delta-strip" data-testid="brief-delta-line">
            <History size={15} style={{ color: "var(--brass)", flexShrink: 0 }} aria-hidden="true" />
            <span>{data.brief_delta}</span>
          </div>
        ) : null}

        {/* VIP 3-Line Sign-Off */}
        <div className="vip-lines-table" data-testid="vip-three-lines">
          <div className="vip-line-row">
            <span className="vip-line-tag">핵심 본질</span>
            <p className="vip-line-body">{brief.vip_summary.essence}</p>
          </div>
          <div className="vip-line-row">
            <span className="vip-line-tag">교차검증 판정</span>
            <p className="vip-line-body">{brief.vip_summary.crosscheck}</p>
          </div>
          <div className="vip-line-row">
            <span className="vip-line-tag">최종 행동 지침</span>
            <p className="vip-line-body">{brief.vip_summary.directive}</p>
          </div>
        </div>

        {/* Future Direction Probability Bar */}
        <div className="prob-section" data-testid="vip-probability-bar">
          <div className="prob-labels">
            <span style={{ color: "var(--bull)" }} className="num">
              상승 전개 확률 {brief.up_prob_pct}%
            </span>
            <span style={{ color: "var(--warn)" }} className="num">
              박스권 · 횡보 확률 {brief.flat_prob_pct}%
            </span>
            <span style={{ color: "var(--bear)" }} className="num">
              하락 · 조정 확률 {brief.down_prob_pct}%
            </span>
          </div>
          <div className="prob-bar-track" role="img" aria-label={`상승 ${brief.up_prob_pct}%, 횡보 ${brief.flat_prob_pct}%, 하락 ${brief.down_prob_pct}%`}>
            <div className="prob-seg-bull" style={{ width: `${brief.up_prob_pct}%` }} />
            <div className="prob-seg-flat" style={{ width: `${brief.flat_prob_pct}%` }} />
            <div className="prob-seg-bear" style={{ width: `${brief.down_prob_pct}%` }} />
          </div>
        </div>

        {/* Top-3 VIP Agenda Cards (Cross-Market / Macro / Event) */}
        {data.cross_market?.vip_agendas?.length ? (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
              gap: 10,
              marginTop: 12,
            }}
            data-testid="vip-agenda-cards"
          >
            {data.cross_market.vip_agendas.map((ag) => (
              <div
                key={ag.agenda_id}
                style={{
                  padding: "10px 12px",
                  borderRadius: 10,
                  background: "rgba(15, 23, 42, 0.45)",
                  border: "1px solid var(--border-subtle)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 4,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <span style={{ fontSize: "0.74rem", color: "var(--text-muted)", fontWeight: 700 }}>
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
                <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--text-secondary)", lineHeight: 1.55 }}>
                  {ag.detail}
                </p>
              </div>
            ))}
          </div>
        ) : null}

        {/* Multi-Timeframe Directional Consensus */}
        {consensus && consensus.votes.length > 0 ? (
          <div className="consensus-strip" data-testid="timeframe-consensus">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.84rem", fontWeight: 700 }}>
              <Activity size={15} style={{ color: "var(--accent)" }} aria-hidden="true" />
              <span>{consensus.summary_line}</span>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {consensus.votes.map((v) => (
                <span
                  key={v.timeframe}
                  className={`pill num ${
                    v.stance === "bullish"
                      ? "pill-bull"
                      : v.stance === "bearish"
                        ? "pill-bear"
                        : "pill-muted"
                  }`}
                >
                  {v.label} · {v.stance_label}
                </span>
              ))}
            </div>
          </div>
        ) : null}
      </section>

      {/* Desk 5 Cross-Refinement & Desk 6 Red Team Mandatory Dissent */}
      <section className="cross-redteam-grid" aria-label="상호 교차 정제 및 레드팀 반대 심문">
        <article className="verdict-panel crosscheck">
          <div className="desk-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Scale size={17} style={{ color: "var(--accent)" }} aria-hidden="true" />
              <h2 className="desk-dept-title" style={{ margin: 0 }}>
                제5본부 · 방첩 · 상호 교차 정제 판정
              </h2>
            </div>
            <span className="pill pill-accent">{d5.alignment_status}</span>
          </div>

          <div style={{ fontWeight: 700, fontSize: "1rem", color: "var(--text-primary)" }}>
            {d5.pattern_title}
          </div>
          <p className="desk-prose">{d5.summary_verdict}</p>
          <p className="desk-prose" style={{ fontSize: "0.84rem" }}>
            {d5.detail_explanation}
          </p>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: "auto", paddingTop: 6 }}>
            <span className="pill pill-brass num">검증 완료 근거 {d5.verified_count}건</span>
            <span className="pill pill-warn num">단독 판단 격리 루머 {d5.quarantined_rumor_count}건</span>
            {d5.evidence_links && d5.evidence_links.length > 0 ? (
              <button
                type="button"
                className="btn btn-sm"
                data-testid="toggle-evidence-btn"
                aria-expanded={evidenceOpen}
                onClick={() => setEvidenceOpen((prev) => !prev)}
                style={{ marginLeft: "auto" }}
              >
                <span>판정 근거 {d5.evidence_links.length}건</span>
                {evidenceOpen ? (
                  <ChevronUp size={14} aria-hidden="true" />
                ) : (
                  <ChevronDown size={14} aria-hidden="true" />
                )}
              </button>
            ) : null}
          </div>

          {evidenceOpen && d5.evidence_links && d5.evidence_links.length > 0 ? (
            <div className="evidence-trace-list" data-testid="evidence-trace-list">
              {d5.evidence_links.map((ev) => (
                <div key={ev.ref_id} className="evidence-trace-item">
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6, flexWrap: "wrap", marginBottom: 3 }}>
                    <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>{ev.title}</span>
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
              <ShieldAlert size={17} style={{ color: "var(--bear)" }} aria-hidden="true" />
              <h2 className="desk-dept-title" style={{ margin: 0 }}>
                제6본부 · 레드팀 반대 심문 및 판단 폐기선
              </h2>
            </div>
            {watch ? (
              <span className={`pill ${watchPillClass}`} data-testid="invalidation-watch-badge">
                {watch.status_label}
              </span>
            ) : (
              <span className="pill pill-bear">확증편향 차단</span>
            )}
          </div>

          <div style={{ fontWeight: 700, fontSize: "1rem", color: "var(--text-primary)" }}>
            {d6.dissent_headline}
          </div>
          <p className="desk-prose">{d6.dissent_detail}</p>

          <div className={`invalidation-callout ${watchToneClass}`} data-testid="redteam-invalidation">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, flexWrap: "wrap", fontWeight: 700, marginBottom: 4 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <AlertTriangle size={14} aria-hidden="true" />
                <span className="num">
                  판단 폐기 기준선: {formatUsdPrice(d6.invalidation_price)}
                </span>
              </div>
              {watch ? (
                <span className="num" style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                  마감 종가 {formatUsdPrice(watch.checked_closed_close)} ({watch.checked_bar_time})
                </span>
              ) : null}
            </div>
            {watch ? (
              <div style={{ fontWeight: 600, marginBottom: 3 }}>{watch.headline}</div>
            ) : null}
            <div>{d6.invalidation_rule}</div>
          </div>
        </article>
      </section>

      {/* 4 Collection Desks Field Summary */}
      <section aria-label="4대 수집 본부 현장 보고 요약">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: 10,
            flexWrap: "wrap",
            gap: 8,
          }}
        >
          <h2 className="panel-title" style={{ fontSize: "1.02rem" }}>
            4대 수집 본부 현장 요약 보고
          </h2>
          <Link to="/scenarios" className="btn btn-sm btn-primary">
            <Compass size={14} aria-hidden="true" />
            <span>미래 3대 시나리오 및 참모단 하문으로 이동</span>
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>

        <div className="desk-summary-grid">
          {/* Desk 1 */}
          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">제1본부 · 기술 · 차트 감시국</span>
              <span className="pill pill-accent">{d1.trend_label}</span>
            </div>
            <p className="desk-prose">{d1.summary_line}</p>
            <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: "0.81rem" }} className="num muted">
              <span>핵심 지지 {formatUsdPrice(d1.support_price)}</span>
              <span>핵심 저항 {formatUsdPrice(d1.resistance_price)}</span>
              <span>RSI {d1.rsi_14 !== null ? d1.rsi_14.toFixed(1) : "-"}</span>
            </div>
            <div style={{ marginTop: "auto", paddingTop: 4 }}>
              <Link to="/surveillance" className="btn btn-sm">
                <span>보조지표 차트 판독실 열기</span>
              </Link>
            </div>
          </article>

          {/* Desk 2 */}
          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">제2본부 · 이상 매매 · 자금 추적국</span>
              <span className={alertSeverityPillClass(d2.alert_level)}>
                징후 등급: {d2.alert_level}
              </span>
            </div>
            <p className="desk-prose">{d2.summary_line}</p>
            <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: "0.81rem" }} className="num muted">
              <span>수급 판정: {d2.flow_bias_label}</span>
              <span>최근 거래량 배수: {d2.latest_volume_multiple.toFixed(2)}배</span>
              <span>포착 흔적: {d2.recent_anomaly_count}건</span>
            </div>
            <div style={{ marginTop: "auto", paddingTop: 4 }}>
              <Link to="/surveillance" className="btn btn-sm">
                <Radar size={14} aria-hidden="true" />
                <span>이상 매매 감식 기록 보기</span>
              </Link>
            </div>
          </article>

          {/* Desk 3 */}
          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">제3본부 · 고위 공직자 · 정책 해독국</span>
              {topOfficial ? (
                <span className={directionPillClass(topOfficial.direction)}>
                  {topOfficial.direction_label}
                </span>
              ) : (
                <span className="pill pill-muted">대기 중</span>
              )}
            </div>
            {topOfficial ? (
              <>
                <div style={{ fontSize: "0.83rem", fontWeight: 700, color: "var(--brass)" }}>
                  {topOfficial.speaker_name} · {topOfficial.speaker_role}
                </div>
                <p className="desk-prose">{topOfficial.hidden_context}</p>
              </>
            ) : (
              <p className="desk-prose">현재 등록된 공직자 공식 발언이 없습니다.</p>
            )}
            <div style={{ marginTop: "auto", paddingTop: 4 }}>
              <Link to="/intelligence" className="btn btn-sm">
                <Landmark size={14} aria-hidden="true" />
                <span>공직자 발언 속뜻 해독실 열기</span>
              </Link>
            </div>
          </article>

          {/* Desk 4 */}
          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">제4본부 · 글로벌 뉴스 · 현장 첩보국</span>
              <span className="pill pill-muted num">
                총 {brief.desk4_all_intel.length}건 관리 중
              </span>
            </div>
            <p className="desk-prose">
              공식 확인 {d5.official_count}건, 유력 보도 {Math.max(0, d5.verified_count - d5.official_count)}건을 정식 브리핑에 반영했으며, 미확인 현장 루머 {d5.quarantined_rumor_count}건은 확률 오염 방지를 위해 격리 감시하고 있습니다.
            </p>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {brief.desk4_all_intel.slice(0, 2).map((item) => (
                <span key={item.intel_id} className={trustTierPillClass(item.trust_tier)}>
                  {item.trust_tier_label} · {item.speaker_name}
                </span>
              ))}
            </div>
            <div style={{ marginTop: "auto", paddingTop: 4 }}>
              <Link to="/intelligence" className="btn btn-sm">
                <span>새 발언 · 현장 첩보 투입하기</span>
              </Link>
            </div>
          </article>
        </div>
      </section>

      {/* Phase 15: US Overnight -> KR Pre-Open, KR Supply, Cross-Checks 7-12, Disclosures */}
      {(data.kr_preopen_brief || data.kr_supply || (data.disclosures && data.disclosures.length > 0)) ? (
        <section className="verdict-grid" aria-label="공시 및 한국 전구 개장 전 브리핑" data-testid="phase15-kr-disclosure-panel">
          {data.kr_preopen_brief ? (
            <article className="desk-card">
              <div className="desk-card-head">
                <span className="desk-dept-title">미국 밤장 → 한국 개장 전 브리핑</span>
                <span className={directionPillClass(data.kr_preopen_brief.kr_outlook_tone === "bull" ? "bullish" : data.kr_preopen_brief.kr_outlook_tone === "bear" ? "bearish" : "neutral")}>
                  {data.kr_supply ? data.kr_supply.regime_label : "수급 대기"}
                </span>
              </div>
              <div style={{ fontWeight: 700, fontSize: "0.96rem", color: "var(--text-primary)" }}>
                {data.kr_preopen_brief.headline}
              </div>
              <p className="desk-prose" style={{ fontSize: "0.83rem" }}>
                {data.kr_preopen_brief.us_session_summary}
              </p>
              {data.kr_supply ? (
                <div className="num muted" style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: "0.79rem" }}>
                  <span>외국인 {data.kr_supply.foreign_net_krw_100m > 0 ? "+" : ""}{data.kr_supply.foreign_net_krw_100m}억</span>
                  <span>기관 {data.kr_supply.institution_net_krw_100m > 0 ? "+" : ""}{data.kr_supply.institution_net_krw_100m}억</span>
                  <span>공매도 {data.kr_supply.short_ratio_pct.toFixed(1)}%</span>
                </div>
              ) : null}
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: "0.81rem", color: "var(--text-secondary)" }}>
                {data.kr_preopen_brief.key_watchpoints.map((pt, idx) => (
                  <li key={idx}>{pt}</li>
                ))}
              </ul>
            </article>
          ) : null}

          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">공시 1급 원문 · 교차검증 ⑦~⑫</span>
              <span className="pill pill-brass num">
                공시 {data.disclosures?.length ?? 0}건
              </span>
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
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 4 }}>
                {data.disclosures.slice(0, 3).map((disc) => (
                  <div key={disc.disclosure_id} className="evidence-trace-item">
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 6, flexWrap: "wrap" }}>
                      <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>
                        [{disc.source_label}] {disc.company_name} ({disc.form_type})
                      </span>
                      <span className={disc.is_dilution ? "pill pill-bear" : "pill pill-brass"}>
                        {disc.trust_tier_label} · {disc.category_label}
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

      {/* Phase 16: Missed/Periodic Reports & Local Holdings Exposure Monitor */}
      {( (data.periodic_reports && data.periodic_reports.length > 0) || data.holdings_exposure !== undefined ) ? (
        <section className="verdict-grid" aria-label="24시간 정기 보고 및 보유 종목 노출 관제" data-testid="phase16-ops-panel">
          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">24시간 정기 보고 · 부재중 보고</span>
              <span className={`pill ${(data.missed_report_count ?? 0) > 0 ? "pill-warn" : "pill-muted"} num`}>
                부재중 {data.missed_report_count ?? 0}건
              </span>
            </div>
            {data.periodic_reports && data.periodic_reports.length > 0 ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {data.periodic_reports.slice(0, 3).map((rep) => (
                  <div key={rep.report_id} className="evidence-trace-item">
                    <div style={{ fontWeight: 700, fontSize: "0.83rem" }}>{rep.headline}</div>
                    <div className="secondary">{rep.summary}</div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="desk-prose">정기 보고 기준 시각 도래 시 자동 기록됩니다.</p>
            )}
          </article>

          <article className="desk-card">
            <div className="desk-card-head">
              <span className="desk-dept-title">보유 종목 노출 관제 (로컬 전용 · 주문 없음)</span>
              <span className="pill pill-muted num">{data.holdings_exposure?.length ?? 0}종목</span>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <input
                type="text"
                className="input"
                aria-label="보유 종목 코드"
                value={holdSym}
                onChange={(e) => setHoldSym(e.target.value)}
                style={{ width: 96 }}
                placeholder="BTCUSDT"
              />
              <input
                type="number"
                className="input"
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
            </div>
            {data.holdings_exposure && data.holdings_exposure.length > 0 ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 4 }}>
                {data.holdings_exposure.map((h) => (
                  <div key={h.holding_id} className="evidence-trace-item">
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 6, alignItems: "center" }}>
                      <span style={{ fontWeight: 700 }}>{h.symbol} ({h.weight_pct}%)</span>
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        <span className={`pill ${h.risk_level === "경계" ? "pill-bear" : h.risk_level === "주의" || h.risk_level === "점검" ? "pill-warn" : "pill-bull"}`}>
                          {h.risk_level}
                        </span>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => removeHoldingMutation.mutate(h.holding_id)}
                        >
                          삭제
                        </button>
                      </div>
                    </div>
                    <div className="secondary">{h.impact_summary}</div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="desk-prose">보유 종목을 입력하면 브리핑·공시·역풍이 내 비중에 미치는 영향을 점검합니다.</p>
            )}
          </article>
        </section>
      ) : null}

      {/* External Sources & AI Quota Status Strip */}
      {(sourceStatuses.length > 0 || data.ai_stats) ? (
        <section
          className="source-health-strip"
          aria-label="외부 데이터 소스 및 AI 가동 상태"
          data-testid="source-status-strip"
        >
          <span style={{ fontSize: "0.79rem", fontWeight: 700, color: "var(--text-muted)" }}>
            외부 연결 상태
          </span>
          {sourceStatuses.map((src) => (
            <span
              key={`${src.kind}-${src.name}`}
              className={`pill ${sourcePillClass(src.status)}`}
              title={`${src.message} (최근 정상: ${src.last_ok_at})`}
            >
              {src.name} · {sourceStateLabel(src.status)}
            </span>
          ))}
          {data.ai_stats ? (
            <span
              className={`pill num ${data.ai_stats.budget_exhausted ? "pill-warn" : "pill-muted"}`}
              style={{ marginLeft: "auto" }}
              title={`캐시 적중 ${data.ai_stats.cache_hits}회`}
            >
              {data.ai_stats.configured
                ? `AI 일일 사용 ${data.ai_stats.daily_used}/${data.ai_stats.daily_limit}회`
                : "규칙 엔진 전용 모드"}
            </span>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
