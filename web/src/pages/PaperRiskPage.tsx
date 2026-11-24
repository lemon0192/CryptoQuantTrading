import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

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

  const refreshPaper = () => void queryClient.invalidateQueries({ queryKey: ["paper"] });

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
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">⑥ 모의투자 · 위험 통제(RiskGate)</h1>
            <p className="panel-subtitle">
              실거래 주문 기능은 완전히 비활성화되어 있으며 모든 체결은 로컬 가상 지갑에서만 기록됩니다.
            </p>
          </div>
          <span className={`pill ${emergencyActive ? "pill-bear" : "pill-bull"}`}>
            {emergencyActive ? <ShieldAlert size={14} /> : <ShieldCheck size={14} />}
            <span style={{ marginLeft: 6 }}>{state?.emergency_status_text ?? "상태 불러오는 중"}</span>
          </span>
        </div>

        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">가상 현금 (USDT)</div>
            <div className="kpi-value">{String(wallet.cash ?? "10000")}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">보유 수량</div>
            <div className="kpi-value">{String(wallet.position_qty ?? "0")}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">총 평가 자산</div>
            <div className="kpi-value">{String(wallet.equity ?? "10000")}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">피드 / AI 상태</div>
            <div className="kpi-value">
              {String(health.exchange_feed_status ?? "OK")} /{" "}
              {String(health.ai_coordinator_status ?? "OK")}
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">누적 수수료 · 해시</div>
            <div className="kpi-value">
              {String(wallet.cumulative_fees ?? "0")} · {String(wallet.state_digest ?? "-").slice(0, 8)}
            </div>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">판단 모드 선택 (3종)</h2>
        </div>
        <div className="grid-3">
          {(state?.mode_cards ?? []).map((card) => (
            <button
              key={card.mode}
              type="button"
              className="panel"
              style={{
                textAlign: "left",
                borderColor: card.selected ? "var(--accent)" : "var(--border-subtle)",
                background: card.selected ? "var(--accent-bg)" : "var(--bg-surface)",
              }}
              onClick={() => modeMutation.mutate(card.mode)}
            >
              <div style={{ fontWeight: 700, marginBottom: 4 }}>
                {card.selected ? "● " : "○ "}
                {card.title}
              </div>
              <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                {card.description}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">비상 정지 · 모의 진행 제어</h2>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
          <div className="field">
            <label htmlFor="pp-steps">진행 봉 수</label>
            <input
              id="pp-steps"
              type="number"
              min={1}
              className="input num"
              style={{ width: 96 }}
              value={maxSteps}
              onChange={(e) => setMaxSteps(Number(e.target.value))}
            />
          </div>
          <div className="field">
            <label htmlFor="pp-lag">모의 데이터 지연(초)</label>
            <input
              id="pp-lag"
              type="number"
              min={0}
              className="input num"
              style={{ width: 130 }}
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
            모의투자 진행
          </button>
          <button
            type="button"
            className="btn btn-danger"
            onClick={() => stopMutation.mutate("관리자 수동 비상 정지")}
          >
            비상 정지 발동
          </button>
          <button
            type="button"
            className="btn btn-bull"
            disabled={!emergencyActive}
            onClick={() => clearMutation.mutate("human_risk_owner")}
          >
            비상 정지 해제
          </button>
          <button type="button" className="btn" onClick={() => outageMutation.mutate()}>
            피드 장애 폴백 시뮬레이션
          </button>
        </div>
      </section>

      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">판단 · 체결 이력 ({state?.decision_history.length ?? 0})</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>시각</th>
                  <th>판단</th>
                  <th>사유</th>
                </tr>
              </thead>
              <tbody>
                {(state?.decision_history ?? []).map((row, idx) => (
                  <tr key={idx}>
                    <td className="num">{String(row.as_of ?? row.timestamp ?? "-")}</td>
                    <td>{String(row.decision_kind ?? row.action ?? "-")}</td>
                    <td>{String(row.reason ?? "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">위험 한도 차단 기록 ({state?.audit_records.length ?? 0})</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>구분</th>
                  <th>상태</th>
                  <th>사유</th>
                </tr>
              </thead>
              <tbody>
                {(state?.audit_records ?? []).map((row, idx) => (
                  <tr key={idx}>
                    <td>{String(row.rule_name ?? row.category ?? "-")}</td>
                    <td>{String(row.outcome ?? row.allowed ?? "-")}</td>
                    <td>{String(row.reason ?? "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
