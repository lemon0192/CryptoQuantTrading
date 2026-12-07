import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
import { api } from "../api/client";
import type { SituationLiveQuote, SituationRoomPayload } from "../api/types";
import { BriefMarketMap } from "../components/BriefMarketMap";
import { KoreaOpeningDesk } from "../components/KoreaOpeningDesk";
import { HoldingsDesk } from "../components/HoldingsDesk";
import { ScheduledReportsDesk } from "../components/ScheduledReportsDesk";
import { ThemePulse } from "../components/ThemePulse";
import { OperationsOverview, OperationsUnavailable } from "../components/OperationsOverview";
import { useSituationLiveQuote } from "../hooks/useSituationRealtime";
import "../styles/operations.css";
import {
  alertSeverityPillClass,
  directionPillClass,
  formatMarketPrice,
  postureToneClass,
  trustTierPillClass,
} from "../utils/situationFormat";

export function ExecutiveBriefPage() {
  const [hasOpenedAnalysis, setHasOpenedAnalysis] = useState(false);
  const { data, isPending, isFetching, isError, refetch } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });
  const liveQuoteQuery = useSituationLiveQuote(data);

  if (isError || !data) {
    return (
      <div className="operations-desk">
        <OperationsUnavailable loading={isPending || isFetching} retry={() => void refetch()} />
      </div>
    );
  }

  return (
    <div className="operations-desk">
      <OperationsOverview
        data={data}
        liveQuote={liveQuoteQuery.data}
        liveSyncEnabled={liveQuoteQuery.liveSyncEnabled}
        liveFetching={liveQuoteQuery.isFetching}
        liveIntervalMs={liveQuoteQuery.intervalMs}
      />

      <div className="ops-resources">
        {data.data_origin !== "UNAVAILABLE" && <details className="ops-resource" onToggle={(event) => {
          if (event.currentTarget.open) setHasOpenedAnalysis(true);
        }}>
          <summary>
            <FileCheck2 size={20} aria-hidden="true" />
            <span><strong>왜 이렇게 판단했나요?</strong><small>시나리오 확률, 실시간 차트, 6대 본부 신호등</small></span>
            <ChevronDown size={18} className="ops-disclosure-icon" aria-hidden="true" />
          </summary>
          {hasOpenedAnalysis ? (
            <div className="ops-resource-body">
              <ExecutiveAnalysis
                data={data}
                liveQuote={liveQuoteQuery.liveSyncEnabled ? liveQuoteQuery.data : undefined}
              />
            </div>
          ) : null}
        </details>}
        <Link className="ops-resource-link" to="/inspectorate">
          <History size={20} aria-hidden="true" />
          <span><strong>지난 판단 검증</strong><small>감찰관실에서 기록과 채점 결과 보기</small></span>
          <ArrowRight size={18} aria-hidden="true" />
        </Link>
      </div>

      <details className="ops-secondary">
        <summary>
          <span>
            <strong>추가 관제 자료</strong>
            <small>테마 · 국내 개장 · 정기 보고 · 보유 현황</small>
          </span>
          <ChevronDown size={18} aria-hidden="true" />
        </summary>
        <div className="ops-secondary-body">
          <ThemePulse />
          <KoreaOpeningDesk />
          <ScheduledReportsDesk />
          <HoldingsDesk />
        </div>
      </details>

      <details className="ops-examples">
        <summary>모의 자동매매 화면 예시 <ChevronDown size={16} aria-hidden="true" /></summary>
        <p>아래는 설계 예시예요. 현재 상태가 아니며 모의 주문도 실행하지 않아요.</p>
        <dl>
          <div><dt>정상 가동 예시</dt><dd>모의 자동매매 중이에요. 지금 할 일 없어요.</dd></div>
          <div><dt>확인 필요 예시</dt><dd>시세가 지연돼요. 마지막으로 받은 시각을 확인해 주세요.</dd></div>
          <div><dt>주문 중단 예시</dt><dd>새 모의 주문을 멈췄어요. 기존 모의 포지션은 유지해요.</dd></div>
        </dl>
      </details>
    </div>
  );
}

function inferSignalTone(text: string): "bull" | "bear" | "warn" | "neutral" {
  const lower = text.toLowerCase();
  if (/상승|강세|매집|완화|우호|정방향|확증|돌파|긍정|유입|bull|dovish|positive/.test(lower)) return "bull";
  if (/하락|약세|매도|긴축|경계|붕괴|위험|경보|반박|부정|유출|이탈|bear|hawkish|negative/.test(lower)) return "bear";
  if (/주의|관심|혼조|경고|지연|접근|변동/.test(lower)) return "warn";
  return "neutral";
}

function ExecutiveAnalysis({ data, liveQuote }: { data: SituationRoomPayload; liveQuote?: SituationLiveQuote }) {
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const { brief } = data;
  const d1 = brief.desk1_technical;
  const d2 = brief.desk2_anomaly;
  const d5 = brief.desk5_verification;
  const d6 = brief.desk6_red_team;
  const price = (value: number | null | undefined) => formatMarketPrice(value, data.instrument?.currency);
  const tone = postureToneClass(brief.posture_level);
  const topOfficial = brief.desk3_official_remarks[0];
  const changeSign = d1.price_change_pct >= 0 ? "+" : "";
  const watch = d6.invalidation_watch;
  const consensus = data.timeframe_consensus;

  const deskSignals = [
    {
      dept: "제1본부",
      name: "기술·차트",
      verdict: d1.trend_label,
      tone: inferSignalTone(d1.trend_label),
      strength: d1.rsi_14 !== null ? (d1.rsi_14 >= 65 || d1.rsi_14 <= 35 ? 3 : 2) : 2,
    },
    {
      dept: "제2본부",
      name: "이상·수급",
      verdict: `${d2.flow_bias_label} (${d2.alert_level})`,
      tone: d2.alert_level === "경계" ? "bear" : inferSignalTone(d2.flow_bias_label),
      strength: d2.alert_level === "경계" ? 3 : d2.alert_level === "주의" ? 2 : 1,
    },
    {
      dept: "제3본부",
      name: "공직자 발언",
      verdict: topOfficial ? topOfficial.direction_label : "대기 중",
      tone: topOfficial ? inferSignalTone(topOfficial.direction_label || topOfficial.direction) : "neutral",
      strength: topOfficial ? 2 : 1,
    },
    {
      dept: "제4본부",
      name: "뉴스·첩보",
      verdict: `접수 ${brief.desk4_all_intel.length}건`,
      tone: brief.desk4_all_intel.length > 0 ? inferSignalTone(brief.desk4_all_intel[0].direction_label || brief.desk4_all_intel[0].direction) : "neutral",
      strength: brief.desk4_all_intel.length >= 3 ? 3 : brief.desk4_all_intel.length > 0 ? 2 : 1,
    },
    {
      dept: "제5본부",
      name: "교차 검증",
      verdict: d5.alignment_status,
      tone: inferSignalTone(d5.alignment_status),
      strength: d5.verified_count >= 2 ? 3 : 2,
    },
    {
      dept: "제6본부",
      name: "레드팀",
      verdict: watch ? watch.status_label : "반대 심문",
      tone: watch?.status === "breached" ? "bear" : watch?.status === "approaching" ? "warn" : "bull",
      strength: watch?.status === "breached" ? 3 : watch?.status === "approaching" ? 2 : 1,
    },
  ] as const;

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
            <h2 className="pdb-headline">{brief.posture_label}</h2>
            <div className="pdb-submeta">
              <span className="num" style={{ fontWeight: 700, color: "var(--text-primary)" }}>
                 {data.symbol_label} · {price(d1.latest_close)} (
                <span style={{ color: d1.price_change_pct >= 0 ? "var(--bull)" : "var(--bear)" }}>
                  {changeSign}
                  {d1.price_change_pct.toFixed(2)}%
                </span>
                )
              </span>
              <span>·</span>
              <span>{data.timeframe_label}</span>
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

        <BriefMarketMap data={data} liveQuote={liveQuote} />

        {/* 6-Desk Consensus Traffic Light Matrix */}
        <section className="desk-signal-matrix" data-testid="desk-signal-matrix" aria-label="6대 참모 부서 합의 신호등">
          <div className="desk-signal-head">
            <h3>6대 참모 부서 합의 신호등</h3>
            <span className="muted">찬성·관망·경고 구도를 한눈에 비교해요</span>
          </div>
          <div className="desk-signal-grid">
            {deskSignals.map((sig) => (
              <div key={sig.dept} className={`desk-signal-card tone-${sig.tone}`}>
                <div className="desk-signal-top">
                  <span className="desk-signal-lamp" aria-hidden="true" />
                  <span className="desk-signal-dept">{sig.dept}</span>
                  <span className="desk-signal-strength" aria-label={`강도 ${sig.strength}단계`}>
                    {[1, 2, 3].map((n) => (
                      <i key={n} className={n <= sig.strength ? "on" : ""} />
                    ))}
                  </span>
                </div>
                <div className="desk-signal-name">{sig.name}</div>
                <div className="desk-signal-verdict">{sig.verdict}</div>
              </div>
            ))}
          </div>
        </section>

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
                   판단 폐기 기준선: {price(d6.invalidation_price)}
                </span>
              </div>
              {watch ? (
                <span className="num" style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                   마감 종가 {price(watch.checked_closed_close)} ({watch.checked_bar_time})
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
               <span>핵심 지지 {price(d1.support_price)}</span>
               <span>핵심 저항 {price(d1.resistance_price)}</span>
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

    </div>
  );
}
