import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { api } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { ThreeTierCharts } from "../components/FinancialCharts";
import { NextStepButton } from "../components/NextStepButton";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

export function ChartsPage() {
  const activeRunId = useWorkspaceStore((s) => s.activeRunId);
  const setActiveRunId = useWorkspaceStore((s) => s.setActiveRunId);

  const runsQuery = useQuery({ queryKey: ["backtest", "runs"], queryFn: api.getBacktestRuns });
  const runs = runsQuery.data?.runs ?? [];
  const effectiveRunId = activeRunId || runsQuery.data?.active_run_id || runs[0]?.run_id || "";

  const [selectedCompareIds, setSelectedCompareIds] = useState<string[]>([]);

  useEffect(() => {
    if (runs.length > 0 && selectedCompareIds.length === 0) {
      setSelectedCompareIds(runs.map((r) => r.run_id));
    }
  }, [runs, selectedCompareIds.length]);

  const chartQuery = useQuery({
    queryKey: ["charts", "run", effectiveRunId],
    queryFn: () => api.getChartRun(effectiveRunId),
    enabled: Boolean(effectiveRunId),
  });

  const compareQuery = useQuery({
    queryKey: ["charts", "comparison", selectedCompareIds],
    queryFn: () => api.getComparison(selectedCompareIds),
    enabled: runs.length > 0,
  });

  const toggleCompare = (runId: string) => {
    setSelectedCompareIds((prev) =>
      prev.includes(runId) ? prev.filter((id) => id !== runId) : [...prev, runId],
    );
  };

  if (runs.length === 0) {
    return (
      <EmptyState
        title="표시할 백테스트 차트가 없어요"
        description="먼저 ② 전략 백테스트 탭에서 백테스트를 1회 이상 실행하면 캔들, 자산 곡선, 낙폭 3단 차트가 열립니다."
        action={<NextStepButton targetTabIndex={1} label="② 전략 백테스트로 이동" />}
      />
    );
  }

  const frame = chartQuery.data?.frame;
  const warnings = compareQuery.data?.warnings ?? [];
  const compareRows = compareQuery.data?.rows ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">③ 차트 · 다중 실행 비교</h1>
            <p className="panel-subtitle">
              캔들과 매매 타점, 자산 곡선, 낙폭을 3단 차트로 확인하고 여러 전략 실행을 공정하게 비교합니다.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <label htmlFor="chart-run-select" style={{ fontSize: "0.84rem", fontWeight: 600 }}>
              표시할 실행
            </label>
            <select
              id="chart-run-select"
              className="select"
              value={effectiveRunId}
              onChange={(e) => setActiveRunId(e.target.value)}
            >
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} ({r.strategy_id})
                </option>
              ))}
            </select>
            <NextStepButton targetTabIndex={3} label="다음 단계: ④ AI 리서치" />
          </div>
        </div>

        {frame ? (
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">최종 자산</div>
              <div className="kpi-value">
                {Number(frame.latest_equity_text).toLocaleString("ko-KR", {
                  maximumFractionDigits: 2,
                })}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">누적 수익률</div>
              <div className="kpi-value">{frame.cumulative_return_text}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">최대 낙폭 (MDD)</div>
              <div className="kpi-value">{frame.max_drawdown_text}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">표시 구간</div>
              <div className="kpi-value">
                {frame.window_start}..{frame.window_end}/{frame.total_bars_available}
              </div>
            </div>
          </div>
        ) : null}
      </section>

      {frame ? <ThreeTierCharts frame={frame} /> : null}

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">다중 실행 성과 비교 ({compareRows.length})</h2>
        </div>

        {warnings.length > 0 ? (
          <div
            className="status-banner cancelled"
            style={{ marginBottom: 12 }}
            role="alert"
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AlertTriangle size={16} aria-hidden="true" />
              <div>
                <strong>비교 공정성 경고:</strong>{" "}
                <span>{warnings.join(" · ")}</span>
              </div>
            </div>
          </div>
        ) : null}

        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 10 }}>
          {runs.map((r) => (
            <label key={r.run_id} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.84rem" }}>
              <input
                type="checkbox"
                checked={selectedCompareIds.includes(r.run_id)}
                onChange={() => toggleCompare(r.run_id)}
              />
              <span className="num">{r.run_id}</span>
            </label>
          ))}
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>실행 ID</th>
                <th>전략</th>
                <th>스냅샷</th>
                <th>초기자본</th>
                <th>최종자산</th>
                <th>수익률</th>
                <th>MDD</th>
                <th>샤프</th>
              </tr>
            </thead>
            <tbody>
              {compareRows.map((row) => (
                <tr key={row.run_id}>
                  <td className="num">{row.run_id}</td>
                  <td>{row.strategy_id}</td>
                  <td className="num">{row.snapshot_id}</td>
                  <td className="num">{row.initial_equity}</td>
                  <td className="num">{Number(row.final_equity).toFixed(2)}</td>
                  <td className="num">{row.cumulative_return_pct}</td>
                  <td className="num">{row.max_drawdown_pct}</td>
                  <td className="num">{row.sharpe_ratio}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
