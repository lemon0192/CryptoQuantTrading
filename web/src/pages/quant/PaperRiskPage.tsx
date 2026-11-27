import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, ShieldAlert, ShieldCheck, WifiOff } from "lucide-react";
import { api } from "../../api/client";
import { useTaskRunner } from "../../api/ws";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { decisionLabel, formatNum, formatUsdt, healthStatusLabel } from "../../utils/labels";

export function PaperRiskPage() {
  const queryClient = useQueryClient();
  const { runTask } = useTaskRunner();
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setBanner = useWorkspaceStore((s) => s.setBanner);

  const paperQuery = useQuery({ queryKey: ["paper", "state"], queryFn: api.getPaperState });
  const snapshotsQuery = useQuery({ queryKey: ["catalog", "snapshots"], queryFn: api.getSnapshots });

  const choices = snapshotsQuery.data?.snapshot_choices ?? [];
  const snapId = selectedSnapshotId || choices[0]?.snapshot_id || "";

  const [maxSteps, setMaxSteps] = useState(1);
  const [lagSeconds, setLagSeconds] = useState(0);

  const onError = (err: Error & { detail?: string }) => {
    setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
  };

  const refreshPaper = () => {
    void queryClient.invalidateQueries({ queryKey: ["paper"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const modeMutation = useMutation({
    mutationFn: api.setPaperMode,
    onSuccess: refreshPaper,
    onError,
  });
  const stopMutation = useMutation({
    mutationFn: api.triggerEmergencyStop,
    onSuccess: refreshPaper,
    onError,
  });
  const clearMutation = useMutation({
    mutationFn: api.clearEmergencyStop,
    onSuccess: refreshPaper,
    onError,
  });
  const outageMutation = useMutation({
    mutationFn: () => api.simulateOutage("bybit_public", "시뮬레이션 피드 지연"),
    onSuccess: refreshPaper,
    onError,
  });

  const handleStep = async () => {
    await runTask(() =>
      api.stepPaper({
        snapshot_id: snapId,
        max_steps: maxSteps,
        simulated_lag_seconds: lagSeconds,
      }),
    );
    refreshPaper();
  };

  const state = paperQuery.data;
  const wallet = state?.wallet ?? {};
  const health = state?.health ?? {};
  const emergencyActive = Boolean(state?.emergency_stop_active);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Header & Wallet KPIs */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="step-kicker">6단계 · 실제 돈 없이 안전장치 시험하기</div>
            <h1 className="page-title">⑥ 모의투자 · 위험 통제 안전장치</h1>
            <p className="panel-subtitle">
              가상 지갑 10,000달러로 한 걸음씩 모의투자를 진행하면서, 위험할 때 거래를 자동으로 막아주는 안전장치와 비상 정지 스위치가 잘 작동하는지 확인합니다.
            </p>
          </div>
          <span
            className={`pill ${emergencyActive ? "pill-bear" : "pill-bull"}`}
            style={{ padding: "6px 12px" }}
          >
            {emergencyActive ? <ShieldAlert size={15} /> : <ShieldCheck size={15} />}
            <span>{state?.emergency_status_text ?? "상태 불러오는 중"}</span>
          </span>
        </div>

        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">남은 가상 현금 (USDT)</div>
            <div className="kpi-value">{formatUsdt(wallet.cash ?? 10000)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">보유 중인 가상 코인</div>
            <div className="kpi-value">{formatNum(wallet.position_qty ?? 0, 4)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">총 가상 자산 (현금+코인)</div>
            <div className="kpi-value">{formatUsdt(wallet.equity ?? 10000)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">가상 수수료 합계</div>
            <div className="kpi-value">{formatUsdt(wallet.cumulative_fees ?? 0)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">시세 연결 / AI 검수 상태</div>
            <div className="kpi-value">
              {healthStatusLabel(health.exchange_feed_status)} /{" "}
              {healthStatusLabel(health.ai_coordinator_status)}
            </div>
          </div>
        </div>
      </section>

      {/* AI Mode Cards */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">판단 모드 선택 (3종)</h2>
            <p className="panel-subtitle">
              모의투자에서 매매 결정을 내릴 때 AI를 얼마나 참고할지 고릅니다. 어떤 모드를 골라도 위험 한도 안전장치는 항상 작동합니다.
            </p>
          </div>
        </div>
        <div className="grid-3">
          {(state?.mode_cards ?? []).map((card) => (
            <button
              key={card.mode}
              type="button"
              className={`list-card ${card.selected ? "selected" : ""}`}
              style={{ flexDirection: "column", alignItems: "flex-start", padding: "14px 16px" }}
              onClick={() => modeMutation.mutate(card.mode)}
            >
              <div style={{ fontWeight: 700, fontSize: "0.94rem" }}>
                {card.selected ? "● " : "○ "}
                {card.title}
              </div>
              <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)", lineHeight: 1.5 }}>
                {card.description}
              </div>
            </button>
          ))}
        </div>
      </section>

      {/* Simulation & Safety Controls */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">모의투자 진행 · 비상 정지 테스트</h2>
            <p className="panel-subtitle">
              저장된 시세를 따라 한 봉씩 모의투자를 진행하거나, 비상 정지 및 통신 장애 상황에서 거래가 안전하게 멈추는지 시험합니다.
            </p>
          </div>
        </div>

        <div className="grid-2">
          <div className="panel-soft" style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
            <div className="field" style={{ width: 140 }}>
              <label htmlFor="pp-steps">진행할 봉 수</label>
              <input
                id="pp-steps"
                type="number"
                min={1}
                className="input num"
                value={maxSteps}
                onChange={(e) => setMaxSteps(Number(e.target.value))}
              />
            </div>
            <div className="field" style={{ width: 170 }}>
              <label htmlFor="pp-lag">시세 지연 장애 테스트(초)</label>
              <input
                id="pp-lag"
                type="number"
                min={0}
                className="input num"
                value={lagSeconds}
                onChange={(e) => setLagSeconds(Number(e.target.value))}
              />
            </div>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!snapId}
              onClick={() => void handleStep()}
            >
              <Play size={15} aria-hidden="true" />
              <span>모의투자 진행</span>
            </button>
            {!snapId ? (
              <span className="field-hint">먼저 ① 데이터 준비에서 샘플 시세를 만들어 주세요.</span>
            ) : (
              <span className="field-hint">지연 시간에 600초 이상을 넣으면 오래된 시세로 거래를 막는지 시험할 수 있어요.</span>
            )}
          </div>

          <div className="panel-soft" style={{ display: "flex", flexDirection: "column", gap: 8, justifyContent: "center" }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <button
                type="button"
                className="btn btn-danger"
                onClick={() => stopMutation.mutate("관리자 수동 비상 정지")}
              >
                <ShieldAlert size={15} aria-hidden="true" />
                <span>비상 정지 발동</span>
              </button>
              <button
                type="button"
                className="btn btn-bull"
                disabled={!emergencyActive}
                onClick={() => clearMutation.mutate("human_risk_owner")}
              >
                <ShieldCheck size={15} aria-hidden="true" />
                <span>비상 정지 해제</span>
              </button>
              <button type="button" className="btn" onClick={() => outageMutation.mutate()}>
                <WifiOff size={15} aria-hidden="true" />
                <span>피드 장애 폴백 시뮬레이션</span>
              </button>
            </div>
            <span className="field-hint">
              비상 정지를 켜면 모든 모의 매수·매도가 즉시 차단되고, 피드 장애 시험을 누르면 시세가 끊겼을 때 대기 모드로 안전 전환됩니다.
            </span>
          </div>
        </div>
      </section>

      {/* Logs */}
      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">판단 · 체결 기록 ({state?.decision_history.length ?? 0})</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>시각</th>
                  <th>내린 판단</th>
                  <th>사유</th>
                </tr>
              </thead>
              <tbody>
                {(state?.decision_history ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={3} className="muted">
                      아직 모의투자 기록이 없습니다. 위에서 '모의투자 진행'을 눌러보세요.
                    </td>
                  </tr>
                ) : (
                  (state?.decision_history ?? []).map((row, idx) => (
                    <tr key={idx}>
                      <td className="num cell-nowrap">{String(row.as_of ?? row.timestamp ?? "-")}</td>
                      <td className="cell-nowrap">{decisionLabel(String(row.decision_kind ?? row.action ?? "-"))}</td>
                      <td className="cell-wrap">{String(row.reason ?? "-")}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">안전장치 작동 · 차단 기록 ({state?.audit_records.length ?? 0})</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>점검 규칙</th>
                  <th>결과</th>
                  <th>상세 이유</th>
                </tr>
              </thead>
              <tbody>
                {(state?.audit_records ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={3} className="muted">
                      아직 안전장치에 의해 차단되거나 점검된 기록이 없습니다.
                    </td>
                  </tr>
                ) : (
                  (state?.audit_records ?? []).map((row, idx) => (
                    <tr key={idx}>
                      <td className="cell-nowrap">{String(row.rule_name ?? row.category ?? "-")}</td>
                      <td className="cell-nowrap">{String(row.outcome ?? row.allowed ?? "-")}</td>
                      <td className="cell-wrap">{String(row.reason ?? "-")}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
