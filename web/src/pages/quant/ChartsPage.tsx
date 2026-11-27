import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { api } from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { ThreeTierCharts } from "../../components/FinancialCharts";
import { NextStepButton } from "../../components/NextStepButton";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { formatUsdt, strategyTitle } from "../../utils/labels";

export function ChartsPage() {
  const activeRunId = useWorkspaceStore((s) => s.activeRunId);
  const setActiveRunId = useWorkspaceStore((s) => s.setActiveRunId);

  const runsQuery = useQuery({ queryKey: ["backtest", "runs"], queryFn: api.getBacktestRuns });
  const runs = runsQuery.data?.runs ?? [];
  const effectiveRunId = activeRunId || runsQuery.data?.active_run_id || runs[0]?.run_id || "";

  const [selectedCompareIds, setSelectedCompareIds] = useState<string[]>([]);
  const [recentLimit, setRecentLimit] = useState<number | null>(null);

  useEffect(() => {
    if (runs.length > 0 && selectedCompareIds.length === 0) {
      setSelectedCompareIds(runs.map((r) => r.run_id));
    }
  }, [runs, selectedCompareIds.length]);

  const activeRunMeta = runs.find((r) => r.run_id === effectiveRunId);
  const totalBars = activeRunMeta?.candle_count ?? 0;
  const windowArg =
    recentLimit && totalBars > recentLimit
      ? { start: totalBars - recentLimit, end: totalBars }
      : undefined;

  const chartQuery = useQuery({
    queryKey: ["charts", "run", effectiveRunId, recentLimit],
    queryFn: () => api.getChartRun(effectiveRunId, 1200, windowArg),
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
        description="먼저 ② 전략 테스트에서 한 번 이상 실행해 보세요. 가격 캔들과 매수·매도 위치, 자산 변화 그래프가 여기 나타납니다."
        action={<NextStepButton targetTabIndex={1} label="② 전략 백테스트로 이동" />}
      />
    );
  }

  const frame = chartQuery.data?.frame;
  const warnings = compareQuery.data?.warnings ?? [];
  const compareRows = compareQuery.data?.rows ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="step-kicker">3단계 · 눈으로 확인하고 나란히 비교하기</div>
            <h1 className="page-title">③ 매매 타점 차트 · 전략 비교</h1>
            <p className="panel-subtitle">
              전략이 어느 시점에 사고팔았는지 3단 그래프로 확인하고, 여러 전략의 수익률과 위험도를 같은 표에서 비교해 보세요.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <label htmlFor="chart-run-select" style={{ fontSize: "0.84rem", fontWeight: 600 }}>
              보고 싶은 결과
            </label>
            <select
              id="chart-run-select"
              className="select input-auto"
              value={effectiveRunId}
              onChange={(e) => setActiveRunId(e.target.value)}
            >
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {strategyTitle(r.strategy_id)} · {r.cumulative_return_pct} ({r.run_id})
                </option>
              ))}
            </select>
            <div className="seg-group" role="group" aria-label="차트 표시 구간">
              {[
                { label: "전체 기간", val: null },
                { label: "최근 120봉", val: 120 },
                { label: "최근 60봉", val: 60 },
              ].map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className={`seg-btn ${recentLimit === p.val ? "active" : ""}`}
                  onClick={() => setRecentLimit(p.val)}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <NextStepButton targetTabIndex={3} label="다음 단계: ④ AI 리서치" />
          </div>
        </div>

        {frame ? (
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">테스트 종료 시 내 자산</div>
              <div className="kpi-value">{formatUsdt(frame.latest_equity_text)}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">총 수익률</div>
              <div className="kpi-value">{frame.cumulative_return_text}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">최대 손실폭 (MDD)</div>
              <div className="kpi-value" style={{ color: "var(--bear)" }}>
                {frame.max_drawdown_text}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">화면에 보이는 봉 범위</div>
              <div className="kpi-value">
                {frame.window_start}~{frame.window_end} / 총 {frame.total_bars_available}봉
              </div>
            </div>
          </div>
        ) : null}
      </section>

      {frame ? <ThreeTierCharts frame={frame} /> : null}

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">다중 실행 성과 비교 ({compareRows.length})</h2>
            <p className="panel-subtitle">비교할 전략에 체크하고, 표의 줄을 클릭하면 위 3단 차트가 그 전략으로 바뀝니다.</p>
          </div>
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
                <strong>비교 주의사항:</strong>{" "}
                <span>{warnings.join(" · ")} (같은 시세와 같은 시작 자금으로 돌려야 공정하게 비교할 수 있어요)</span>
              </div>
            </div>
          </div>
        ) : null}

        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 12 }}>
          {runs.map((r) => (
            <label
              key={r.run_id}
              className="pill"
              style={{ cursor: "pointer", padding: "4px 10px" }}
            >
              <input
                type="checkbox"
                checked={selectedCompareIds.includes(r.run_id)}
                onChange={() => toggleCompare(r.run_id)}
              />
              <span>{strategyTitle(r.strategy_id)}</span>
              <span className="num muted">({r.run_id})</span>
            </label>
          ))}
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>매매 전략</th>
                <th>시작 자금</th>
                <th>최종 자산</th>
                <th>총 수익률</th>
                <th>최대 손실폭</th>
                <th>안정성(샤프)</th>
                <th>실행 번호</th>
              </tr>
            </thead>
            <tbody>
              {compareRows.map((row) => {
                const isSelected = row.run_id === effectiveRunId;
                return (
                  <tr
                    key={row.run_id}
                    className={`selectable ${isSelected ? "selected-row" : ""}`}
                    onClick={() => setActiveRunId(row.run_id)}
                  >
                    <td className="cell-nowrap" style={{ fontWeight: 600 }}>
                      {strategyTitle(row.strategy_id)}
                    </td>
                    <td className="num cell-nowrap">{formatUsdt(row.initial_equity, 0)}</td>
                    <td className="num cell-nowrap">{formatUsdt(row.final_equity)}</td>
                    <td
                      className="num cell-nowrap"
                      style={{ color: Number(row.net_pnl) >= 0 ? "var(--bull)" : "var(--bear)" }}
                    >
                      {row.cumulative_return_pct}
                    </td>
                    <td className="num cell-nowrap">{row.max_drawdown_pct}</td>
                    <td className="num cell-nowrap">{row.sharpe_ratio}</td>
                    <td className="num muted cell-nowrap">{row.run_id}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
