import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { EmptyState } from "../components/EmptyState";
import { NextStepButton } from "../components/NextStepButton";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

export function BacktestPage() {
  const queryClient = useQueryClient();
  const { runTask, cancelActive } = useTaskRunner();
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setSelectedSnapshotId = useWorkspaceStore((s) => s.setSelectedSnapshotId);
  const activeTask = useWorkspaceStore((s) => s.activeTask);
  const setActiveRunId = useWorkspaceStore((s) => s.setActiveRunId);

  const snapshotsQuery = useQuery({ queryKey: ["catalog", "snapshots"], queryFn: api.getSnapshots });
  const strategiesQuery = useQuery({
    queryKey: ["backtest", "strategies"],
    queryFn: api.getStrategies,
  });
  const runsQuery = useQuery({ queryKey: ["backtest", "runs"], queryFn: api.getBacktestRuns });

  const forms = strategiesQuery.data?.strategy_forms ?? [];
  const choices = snapshotsQuery.data?.snapshot_choices ?? [];
  const snapId = selectedSnapshotId || choices[0]?.snapshot_id || "";

  const [strategyId, setStrategyId] = useState("");
  const [formValues, setFormValues] = useState<Record<string, string | number>>({});
  const [paramPreview, setParamPreview] = useState<{ valid: boolean; text: string }>({
    valid: true,
    text: "",
  });
  const [maxWeight, setMaxWeight] = useState("1");
  const [initialCash, setInitialCash] = useState("10000");
  const [feeBps, setFeeBps] = useState("10");
  const [slippageBps, setSlippageBps] = useState("5");
  const [includeStress, setIncludeStress] = useState(false);

  const activeForm = forms.find((f) => f.strategy_id === strategyId) ?? forms[0];

  useEffect(() => {
    if (!strategyId && forms.length > 0) {
      setStrategyId(forms[0].strategy_id);
    }
  }, [forms, strategyId]);

  useEffect(() => {
    if (!activeForm) return;
    const defaults: Record<string, string | number> = {};
    for (const field of activeForm.fields) {
      defaults[field.key] = field.default;
    }
    setFormValues(defaults);
  }, [activeForm?.strategy_id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!activeForm) return;
    let cancelled = false;
    void api
      .previewParameters(activeForm.strategy_id, formValues)
      .then((res) => {
        if (!cancelled) {
          setParamPreview({ valid: res.valid, text: res.parameters_text });
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [activeForm, formValues]);

  const handleRun = async () => {
    if (!activeForm) return;
    const done = await runTask(() =>
      api.startBacktest({
        snapshot_id: snapId,
        strategy_id: activeForm.strategy_id,
        values: formValues,
        max_weight: maxWeight,
        initial_cash: initialCash,
        fee_bps: feeBps,
        slippage_bps: slippageBps,
        include_stress: includeStress,
      }),
    );
    if (done?.status === "succeeded") {
      const rid = done.result?.run_id;
      if (typeof rid === "string") setActiveRunId(rid);
      await queryClient.invalidateQueries({ queryKey: ["backtest"] });
      await queryClient.invalidateQueries({ queryKey: ["charts"] });
    }
  };

  const summary = runsQuery.data?.latest_summary;
  const trades = runsQuery.data?.latest_trades ?? [];
  const history = runsQuery.data?.runs ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">② 전략 백테스트 시뮬레이터</h1>
            <p className="panel-subtitle">
              고정 스냅샷 위에서 전략별 파라미터와 수수료·슬리피지를 설정해 모의 백테스트를 실행합니다.
            </p>
          </div>
          <NextStepButton targetTabIndex={2} label="다음 단계: ③ 차트 · 비교" snapshotId={snapId} />
        </div>

        {choices.length === 0 ? (
          <EmptyState
            title="백테스트할 스냅샷이 없어요"
            description="먼저 ① 데이터 카탈로그 탭에서 시세 스냅샷이나 샘플 데이터를 만들어 주세요."
            action={<NextStepButton targetTabIndex={0} label="① 데이터 탭으로 이동" />}
          />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="grid-3">
              <div className="field">
                <label htmlFor="bt-snapshot">대상 스냅샷</label>
                <select
                  id="bt-snapshot"
                  className="select"
                  value={snapId}
                  onChange={(e) => setSelectedSnapshotId(e.target.value)}
                >
                  {choices.map((c) => (
                    <option key={c.snapshot_id} value={c.snapshot_id}>
                      {c.display_label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label htmlFor="bt-strategy">매매 전략</label>
                <select
                  id="bt-strategy"
                  className="select"
                  value={activeForm?.strategy_id ?? ""}
                  onChange={(e) => setStrategyId(e.target.value)}
                >
                  {forms.map((f) => (
                    <option key={f.strategy_id} value={f.strategy_id}>
                      {f.title} ({f.strategy_id})
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label htmlFor="bt-max-weight">최대 포지션 비중 (0~1)</label>
                <input
                  id="bt-max-weight"
                  className="input num"
                  value={maxWeight}
                  onChange={(e) => setMaxWeight(e.target.value)}
                />
              </div>

              <div className="field">
                <label htmlFor="bt-cash">초기 자본 (USDT)</label>
                <input
                  id="bt-cash"
                  className="input num"
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                />
              </div>

              <div className="field">
                <label htmlFor="bt-fee">수수료 (bps)</label>
                <input
                  id="bt-fee"
                  className="input num"
                  value={feeBps}
                  onChange={(e) => setFeeBps(e.target.value)}
                />
              </div>

              <div className="field">
                <label htmlFor="bt-slippage">슬리피지 (bps)</label>
                <input
                  id="bt-slippage"
                  className="input num"
                  value={slippageBps}
                  onChange={(e) => setSlippageBps(e.target.value)}
                />
              </div>
            </div>

            {activeForm ? (
              <div
                style={{
                  background: "var(--bg-surface)",
                  border: "1px solid var(--border-subtle)",
                  borderRadius: "var(--radius-md)",
                  padding: 12,
                }}
              >
                <div style={{ fontWeight: 700, marginBottom: 4 }}>{activeForm.title}</div>
                <div style={{ fontSize: "0.85rem", color: "var(--text-secondary)", marginBottom: 10 }}>
                  {activeForm.description}
                </div>
                {activeForm.fields.length > 0 ? (
                  <div className="grid-3">
                    {activeForm.fields.map((field) => (
                      <div key={field.key} className="field">
                        <label htmlFor={`sf-${field.key}`}>
                          {field.label}
                          {field.unit ? ` (${field.unit})` : ""}
                        </label>
                        <input
                          id={`sf-${field.key}`}
                          className="input num"
                          type={field.kind === "str" ? "text" : "number"}
                          step={field.step ?? (field.kind === "int" ? 1 : "0.1")}
                          value={formValues[field.key] ?? field.default}
                          onChange={(e) =>
                            setFormValues((prev) => ({ ...prev, [field.key]: e.target.value }))
                          }
                        />
                        {field.hint ? (
                          <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                            {field.hint}
                          </span>
                        ) : null}
                      </div>
                    ))}
                  </div>
                ) : null}
                <div
                  className="num"
                  style={{
                    marginTop: 8,
                    fontSize: "0.8rem",
                    color: paramPreview.valid ? "var(--text-muted)" : "var(--bear)",
                  }}
                >
                  적용 파라미터: {paramPreview.text || "(기본값)"}
                </div>
              </div>
            ) : null}

            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={includeStress}
                  onChange={(e) => setIncludeStress(e.target.checked)}
                />
                <span>스트레스 비용(2배 수수료·슬리피지) 점검 포함</span>
              </label>

              <div style={{ display: "flex", gap: 8 }}>
                {activeTask?.kind === "backtest_run" ? (
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => void cancelActive(activeTask.task_id)}
                  >
                    백테스트 중단
                  </button>
                ) : null}
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!paramPreview.valid || !snapId}
                  onClick={() => void handleRun()}
                >
                  백테스트 실행
                </button>
              </div>
            </div>
          </div>
        )}
      </section>

      {summary ? (
        <>
          <section className="panel">
            <div className="panel-header">
              <h2 className="panel-title">최근 실행 성과 KPI ({summary.run_id})</h2>
            </div>
            <div className="kpi-grid">
              <div className="kpi-card">
                <div className="kpi-label">최종 자산</div>
                <div className="kpi-value">{Number(summary.final_equity).toLocaleString("ko-KR", { maximumFractionDigits: 2 })}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">누적 수익률</div>
                <div className="kpi-value">{summary.cumulative_return_pct}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">최대 낙폭 (MDD)</div>
                <div className="kpi-value">{summary.max_drawdown_pct}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">샤프 지수</div>
                <div className="kpi-value">{summary.sharpe_ratio}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">승률</div>
                <div className="kpi-value">{summary.win_rate}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">완료 매매 / 체결</div>
                <div className="kpi-value">
                  {summary.completed_trade_count} / {summary.fill_count}
                </div>
              </div>
            </div>
          </section>

          <div className="grid-2">
            <section className="panel">
              <div className="panel-header">
                <h2 className="panel-title">완료된 매매 내역 ({trades.length})</h2>
              </div>
              {trades.length === 0 ? (
                <p style={{ color: "var(--text-secondary)", fontSize: "0.86rem" }}>
                  보유 중이거나 청산 완료된 왕복 거래가 아직 없습니다.
                </p>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>진입가</th>
                        <th>청산가</th>
                        <th>수량</th>
                        <th>순손익</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trades.map((t, idx) => (
                        <tr key={idx}>
                          <td className="num">{String(t.entry_price ?? "-")}</td>
                          <td className="num">{String(t.exit_price ?? "-")}</td>
                          <td className="num">{String(t.quantity ?? "-")}</td>
                          <td className="num">{String(t.net_pnl ?? "-")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="panel">
              <div className="panel-header">
                <h2 className="panel-title">실행 이력 ({history.length})</h2>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>실행 ID</th>
                      <th>전략</th>
                      <th>수익률</th>
                      <th>MDD</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((r) => (
                      <tr key={r.run_id}>
                        <td className="num">{r.run_id}</td>
                        <td>{r.strategy_id}</td>
                        <td className="num">{r.cumulative_return_pct}</td>
                        <td className="num">{r.max_drawdown_pct}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      ) : (
        <EmptyState
          title="아직 실행한 백테스트가 없어요"
          description="위에서 전략과 조건을 고르고 '백테스트 실행'을 누르면 KPI와 매매 내역이 여기 표시됩니다."
        />
      )}
    </div>
  );
}
