import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Award, CheckCircle2, ClipboardCheck, Lock, Scale, ShieldAlert } from "lucide-react";
import { ApiClientError, api } from "../api/client";

const STANCE_KO: Record<string, string> = {
  up: "상승",
  flat: "횡보",
  down: "하락",
  none: "미지정",
};

const DECISION_KO: Record<string, string> = {
  approved: "승인",
  deferred: "보류",
  rejected: "기각",
  pending: "결재 대기",
};

export function InspectoratePage() {
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });

  const [vipStance, setVipStance] = useState<"none" | "up" | "flat" | "down">("none");
  const [approvalMemo, setApprovalMemo] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [feedback, setFeedback] = useState("");

  const lockMutation = useMutation({
    mutationFn: () => api.lockInspectorateForecast({ vip_stance: vipStance, horizon_bars: 24 }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setErrorMsg("");
      setFeedback("봉인된 시나리오를 원장에서 확인할 수 있어요.");
    },
    onError: (err: unknown) => {
      setFeedback("");
      setErrorMsg(err instanceof ApiClientError ? err.detail || err.message : "원장 기록에 실패했어요.");
    },
  });

  const gradeMutation = useMutation({
    mutationFn: () => api.gradeInspectorateForecasts(),
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setErrorMsg("");
      setFeedback("만기 건을 확인했어요. 채점에 필요한 시세가 없는 건은 대기로 남아요.");
    },
    onError: (err: unknown) => {
      setFeedback("");
      setErrorMsg(err instanceof ApiClientError ? err.detail || err.message : "만기 채점에 실패했어요.");
    },
  });

  const approveMutation = useMutation({
    mutationFn: (body: {
      target_type: "weight_proposal" | "forecast_call";
      target_id: string;
      decision: "approved" | "deferred" | "rejected";
    }) =>
      api.approveInspectorateProposal({
        ...body,
        memo: approvalMemo,
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setApprovalMemo("");
      setErrorMsg("");
      setFeedback("결재를 기록했어요. 아래에서 결과를 확인할 수 있어요.");
    },
    onError: (err: unknown) => {
      setFeedback("");
      setErrorMsg(err instanceof ApiClientError ? err.detail || err.message : "VIP 결재 저장에 실패했어요.");
    },
  });

  if (isLoading && !data) {
    return (
      <div className="panel">
        <p className="desk-prose">감찰관실 월간 적중 보고서와 수정 불가 원장을 불러오고 있어요.</p>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="status-banner error">
        <strong>감찰관실 자료를 불러오지 못했어요. 다시 시도해 주세요.</strong>
      </div>
    );
  }

  const ins = data.inspectorate;
  const proposal = ins?.weight_proposal;
  const issuedCount = ins?.total_issued ?? 0;
  const gradedCount = ins?.graded_count ?? 0;
  const pendingCount = ins?.pending_count ?? 0;
  const gradedProgress = issuedCount > 0 ? Math.min(gradedCount, issuedCount) / issuedCount * 100 : 0;
  const pendingProgress = issuedCount > 0 ? Math.min(pendingCount, issuedCount) / issuedCount * 100 : 0;
  const hasPrice = !["SEED", "UNAVAILABLE"].includes(data.data_origin);
  const canDecide = proposal?.has_changes && ["pending", "deferred"].includes(proposal.status);
  const busy = lockMutation.isPending || gradeMutation.isPending || approveMutation.isPending;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">감찰관실 · 시나리오 사후 검증 및 VIP 결재</h1>
          <p className="page-desc">
            마감 시세로 시나리오를 봉인해요. 새 한미 주식·지수 예측은 발행 뒤 개장하는 24번째 거래일의 마감 시세로 채점해요. 코인은 선택한 봉 24개에 해당하는 시간을 세어요.
          </p>
        </div>
        <span className="pill pill-brass">{ins?.period_label ?? "월간 감찰"}</span>
      </div>

      {errorMsg ? (
        <div className="status-banner error" role="alert">
          <span>{errorMsg}</span>
        </div>
      ) : null}
      <div role="status">{feedback && <p className="desk-prose">{feedback}</p>}</div>

      {/* Lock & Grade Controls */}
      <section className="panel" aria-label="시나리오 봉인 및 만기 채점">
        <div className="panel-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Lock size={16} style={{ color: "var(--accent)" }} aria-hidden="true" />
            <h2 className="panel-title">현재 시나리오 원장 기록 &amp; 만기 채점</h2>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <label htmlFor="vip-stance-select" style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
              VIP 개인 판단
            </label>
            <select
              id="vip-stance-select"
              className="control-select"
              value={vipStance}
              disabled={!hasPrice}
              onChange={(e) => setVipStance(e.target.value as "none" | "up" | "flat" | "down")}
            >
              <option value="none">미지정 (참모안만 기록)</option>
              <option value="up">상승 우위</option>
              <option value="flat">횡보 우위</option>
              <option value="down">하락 우위</option>
            </select>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              data-testid="lock-forecast-btn"
              onClick={() => lockMutation.mutate()}
              disabled={!hasPrice || busy}
            >
              <span>{lockMutation.isPending ? "원장 봉인 중…" : "현재 3대 시나리오 원장 기록"}</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              data-testid="grade-forecasts-btn"
              onClick={() => gradeMutation.mutate()}
              disabled={busy}
            >
              <span>{gradeMutation.isPending ? "채점 중…" : "만기 건 자동 채점"}</span>
            </button>
          </div>
        </div>
        {!hasPrice && <p className="desk-prose">실제 마감 시세를 받은 뒤 새 판단을 기록할 수 있어요.</p>}

        {/* Summary KPI Strip */}
        <div className="inspectorate-summary-grid" data-testid="inspectorate-summary-grid">
          <div className="intel-layer-row">
            <div className="intel-layer-label">발행 / 채점 / 대기</div>
            <div className="num" style={{ fontSize: "1.05rem", fontWeight: 700, color: "var(--text-primary)" }}>
              {ins?.total_issued ?? 0} / {ins?.graded_count ?? 0} / {ins?.pending_count ?? 0}건
            </div>
          </div>
          <div className="intel-layer-row">
            <div className="intel-layer-label">상황실 적중률</div>
            <div className="num" style={{ fontSize: "1.05rem", fontWeight: 700, color: "var(--bull)" }}>
              {ins?.hit_rate_pct !== null && ins?.hit_rate_pct !== undefined ? `${ins.hit_rate_pct}%` : "집계 대기"}
            </div>
          </div>
          <div className="intel-layer-row">
            <div className="intel-layer-label">평균 Brier 점수 (낮을수록 우수)</div>
            <div className="num" style={{ fontSize: "1.05rem", fontWeight: 700, color: "var(--text-primary)" }}>
              {ins?.avg_brier_score !== null && ins?.avg_brier_score !== undefined
                ? `${ins.avg_brier_score.toFixed(4)}`
                : "채점 대기"}
            </div>
          </div>
          <div className="intel-layer-row">
            <div className="intel-layer-label">VIP 본인 판단 적중률</div>
            <div className="num" style={{ fontSize: "1.05rem", fontWeight: 700, color: "var(--brass)" }}>
              {ins?.vip_hit_rate_pct !== null && ins?.vip_hit_rate_pct !== undefined
                ? `${ins.vip_hit_rate_pct}% (${ins.vip_judged_count}건)`
                : "기록 없음"}
            </div>
          </div>
        </div>
        <section className="inspectorate-progress" aria-label="예측 원장 채점 진행 현황">
          <div className="inspectorate-progress-head">
            <strong>예측 원장 진행 현황</strong>
            <span>{issuedCount}건 중 {gradedCount}건 채점 완료</span>
          </div>
          <div
            className="inspectorate-progress-track"
            role="img"
            aria-label={`발행 ${issuedCount}건 중 채점 완료 ${gradedCount}건, 대기 ${pendingCount}건`}
          >
            <span className="inspectorate-progress-graded" style={{ width: `${gradedProgress}%` }} />
            <span className="inspectorate-progress-pending" style={{ width: `${pendingProgress}%` }} />
          </div>
          <div className="inspectorate-progress-legend">
            <span>채점 완료 <strong>{gradedCount}건</strong></span>
            <span>채점 대기 <strong>{pendingCount}건</strong></span>
          </div>
        </section>
      </section>

      {/* VIP-Gated Weight Adjustment Proposal */}
      {proposal ? (
        <section className="panel" style={{ border: "2px solid var(--brass)" }} aria-label="가중치 조정 건의 VIP 결재">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ClipboardCheck size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
              <h2 className="panel-title">본부 가중치 조정 건의 (VIP 결재 전용 · 자동 반영 안 함)</h2>
            </div>
            <span
              className={`pill ${
                proposal.status === "approved"
                  ? "pill-bull"
                  : proposal.status === "rejected"
                    ? "pill-bear"
                    : "pill-warn"
              }`}
              data-testid="weight-proposal-status"
            >
              {proposal.status === "approved" ? "적용 완료" : proposal.has_changes ? DECISION_KO[proposal.status] ?? proposal.status : "현행 유지"}
            </span>
          </div>

          <p className="desk-prose" style={{ marginBottom: 10 }}>
            {proposal.rationale}
          </p>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
              gap: 8,
              marginBottom: 12,
            }}
          >
            {(ins?.desk_scorecards ?? []).map((sc) => (
              <div key={sc.desk_key} className="intel-layer-row">
                <div className="intel-layer-label">{sc.desk_label}</div>
                <div className="num" style={{ fontSize: "0.86rem", fontWeight: 700, color: "var(--text-primary)" }}>
                  현행 {sc.current_weight}% → 건의 {sc.suggested_weight}%
                </div>
                <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  적중률 {sc.hit_rate_pct !== null ? `${sc.hit_rate_pct}% (${sc.hit_count}/${sc.judged_count})` : "표본 대기"}
                </div>
              </div>
            ))}
          </div>

          {canDecide && <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <input
              type="text"
              aria-label="VIP 결재 메모"
              className="control-input"
              placeholder="VIP 결재 메모를 남겨 주세요 (예: 이번 달 실적 확인 후 반영)"
              value={approvalMemo}
              onChange={(e) => setApprovalMemo(e.target.value)}
              style={{ flex: "1 1 240px", minWidth: 0 }}
            />
            <button
              type="button"
              className="btn btn-sm btn-primary"
              data-testid="approve-proposal-btn"
              onClick={() =>
                approveMutation.mutate({
                  target_type: "weight_proposal",
                  target_id: proposal.proposal_id,
                  decision: "approved",
                })
              }
              disabled={busy}
            >
              <span>승인 (가중치 적용)</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              data-testid="defer-proposal-btn"
              onClick={() =>
                approveMutation.mutate({
                  target_type: "weight_proposal",
                  target_id: proposal.proposal_id,
                  decision: "deferred",
                })
              }
              disabled={busy}
            >
              <span>보류</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              data-testid="reject-proposal-btn"
              onClick={() =>
                approveMutation.mutate({
                  target_type: "weight_proposal",
                  target_id: proposal.proposal_id,
                  decision: "rejected",
                })
              }
              disabled={busy}
            >
              <span>기각</span>
            </button>
          </div>}
        </section>
      ) : null}

      {/* Top-3 Misses & Recent Immutable Ledger */}
      <div className="cross-redteam-grid">
        <section className="panel" aria-label="최대 오판 3건 원인 분석">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldAlert size={16} style={{ color: "var(--bear)" }} aria-hidden="true" />
              <h2 className="panel-title">최대 오판 3건 원인 분석</h2>
            </div>
            <span className="pill pill-muted num">{ins?.top_misses?.length ?? 0}건</span>
          </div>
          {ins?.top_misses?.length ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {ins.top_misses.map((m) => (
                <div key={m.forecast_id} className="intel-layer-row">
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                    <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>
                      {m.symbol} · {m.timeframe}
                    </span>
                    <span className="pill pill-bear num">
                      Brier {m.brier_score.toFixed(3)} ({m.realized_return_pct > 0 ? `+${m.realized_return_pct}` : m.realized_return_pct}%)
                    </span>
                  </div>
                  <p className="desk-prose" style={{ fontSize: "0.84rem", marginTop: 4 }}>
                    {m.miss_root_cause}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="desk-prose">아직 채점된 오판 사례가 없어요. 만기 시세가 들어오면 채점할 수 있어요.</p>
          )}
        </section>

        <section className="panel" aria-label="수정 불가 예측 원장 및 VIP 결재 기록">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Award size={16} style={{ color: "var(--accent)" }} aria-hidden="true" />
              <h2 className="panel-title">수정 불가 원장 · 결재 이력</h2>
            </div>
            <span className="pill pill-accent">무결성 잠금</span>
          </div>
          {ins?.recent_forecasts?.length ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }} data-testid="immutable-ledger-list">
              {ins.recent_forecasts.slice(0, 6).map((fc) => (
                <div key={fc.forecast_id} className="intel-layer-row">
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6, flexWrap: "wrap" }}>
                    <span style={{ fontWeight: 700, color: "var(--text-primary)" }}>
                      {fc.symbol} ({fc.timeframe}) · {STANCE_KO[fc.predicted_top] ?? fc.predicted_top} {Math.max(fc.up_prob_pct, fc.flat_prob_pct, fc.down_prob_pct)}%
                    </span>
                    <span className={`pill ${fc.grading ? (fc.grading.is_hit ? "pill-bull" : "pill-bear") : "pill-muted"}`}>
                      {fc.grading
                        ? `${fc.grading.is_hit ? "적중" : "오판"} · Brier ${fc.grading.brier_score.toFixed(3)}`
                        : "채점 대기"}
                    </span>
                  </div>
                  <div style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginTop: 3 }}>
                    {fc.maturity_session && <>만기 거래일 <time dateTime={fc.maturity_session}>{fc.maturity_session}</time> · </>}
                    해시 검증: {fc.integrity_ok ? "정상 봉인" : "변조 의심"} · VIP 판단:{" "}
                    {STANCE_KO[fc.vip_stance] ?? fc.vip_stance}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="desk-prose">아직 원장에 봉인된 예측이 없어요. 상단 버튼 또는 일제 갱신 시 기록됩니다.</p>
          )}

          {ins?.approvals?.length ? (
            <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--border-subtle)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6 }}>
                <Scale size={14} style={{ color: "var(--brass)" }} aria-hidden="true" />
                <span style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--text-secondary)" }}>
                  최근 VIP 결재 기록 ({ins.approvals.length}건)
                </span>
              </div>
              {ins.approvals.slice(0, 4).map((ap) => (
                <div key={ap.approval_id} style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginBottom: 4 }}>
                  <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 4 }} aria-hidden="true" />
                  [{DECISION_KO[ap.decision] ?? ap.decision}] {ap.memo || ap.target_type} ({ap.created_at_utc.slice(0, 16)})
                </div>
              ))}
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
