import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  Compass,
  FileCheck2,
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
  const { data, isLoading, error } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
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
              <span className="pill pill-muted">{data.data_origin_label}</span>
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

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: "auto", paddingTop: 6 }}>
            <span className="pill pill-brass num">검증 완료 근거 {d5.verified_count}건</span>
            <span className="pill pill-warn num">단독 판단 격리 루머 {d5.quarantined_rumor_count}건</span>
          </div>
        </article>

        <article className="verdict-panel redteam">
          <div className="desk-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldAlert size={17} style={{ color: "var(--bear)" }} aria-hidden="true" />
              <h2 className="desk-dept-title" style={{ margin: 0 }}>
                제6본부 · 레드팀 반대 심문 및 판단 폐기선
              </h2>
            </div>
            <span className="pill pill-bear">확증편향 차단</span>
          </div>

          <div style={{ fontWeight: 700, fontSize: "1rem", color: "var(--text-primary)" }}>
            {d6.dissent_headline}
          </div>
          <p className="desk-prose">{d6.dissent_detail}</p>

          <div className="invalidation-callout" data-testid="redteam-invalidation">
            <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, marginBottom: 3 }}>
              <AlertTriangle size={14} aria-hidden="true" />
              <span className="num">
                판단 폐기 기준선: {formatUsdPrice(d6.invalidation_price)}
              </span>
            </div>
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
    </div>
  );
}
