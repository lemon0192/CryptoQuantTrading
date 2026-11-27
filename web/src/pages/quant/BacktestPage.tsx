import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { api } from "../../api/client";
import type { BacktestRunSummary } from "../../api/types";
import { useTaskRunner } from "../../api/ws";
import { EmptyState } from "../../components/EmptyState";
import { NextStepButton } from "../../components/NextStepButton";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { formatNum, formatUsdt, strategyBeginnerTip, strategyTitle } from "../../utils/labels";

export function BacktestPage() {
  const queryClient = useQueryClient();
  const { runTask, cancelActive } = useTaskRunner();
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setSelectedSnapshotId = useWorkspaceStore((s) => s.setSelectedSnapshotId);
  const activeTask = useWorkspaceStore((s) => s.activeTask);
  const activeRunId = useWorkspaceStore((s) => s.activeRunId);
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

  const history = runsQuery.data?.runs ?? [];
  const selectedRunId = activeRunId || runsQuery.data?.active_run_id || "";
  const selectedRunQuery = useQuery({
    queryKey: ["backtest", "run", selectedRunId],
    queryFn: () => api.getBacktestRun(selectedRunId),
    enabled: Boolean(selectedRunId) && history.some((r) => r.run_id === selectedRunId),
  });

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
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    }
  };

  const summary: BacktestRunSummary | null =
    selectedRunQuery.data?.summary ?? runsQuery.data?.latest_summary ?? null;
  const trades = selectedRunQuery.data?.trades ?? runsQuery.data?.latest_trades ?? [];

  const applyRiskPreset = (weight: string, fee: string, slip: string) => {
    setMaxWeight(weight);
    setFeeBps(fee);
    setSlippageBps(slip);
  };

  const weightPct = Math.round(Number(maxWeight || 0) * 100);
  const feePct = (Number(feeBps || 0) * 0.01).toFixed(2);
  const slipPct = (Number(slippageBps || 0) * 0.01).toFixed(2);
  const beginnerTip = strategyBeginnerTip(activeForm?.strategy_id);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="step-kicker">2단계 · 과거 시세로 매매 규칙 시험하기</div>
            <h1 className="page-title">② 전략 테스트 · 모의 백테스트</h1>
            <p className="panel-subtitle">
              "이 규칙대로 과거에 사고팔았다면 수익이 얼마였을까?"를 가상으로 계산합니다. 실제 돈은 쓰이지 않으니 여러 전략을 마음껏 시험해 보세요.
            </p>
          </div>
          <NextStepButton targetTabIndex={2} label="다음 단계: ③ 차트 · 비교" snapshotId={snapId} />
        </div>
      </section>

      {choices.length === 0 ? (
        <EmptyState
          title="백테스트할 스냅샷이 없어요"
          description="먼저 ① 데이터 준비 화면에서 과거 시세나 연습용 샘플 데이터를 만들어 주세요."
          action={<NextStepButton targetTabIndex={0} label="① 데이터 준비로 이동" />}
        />
      ) : (
        <div className="grid-2-asymmetric">
          {/* Left: Configuration Studio */}
          <section className="panel" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <h2 className="panel-title">테스트 조건 고르기</h2>

            <div className="field">
              <label htmlFor="bt-snapshot">1) 사용할 과거 시세</label>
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
                    {f.title}
                  </option>
                ))}
              </select>
            </div>

            {activeForm ? (
              <div className="panel-soft">
                <div style={{ fontWeight: 700, fontSize: "0.9rem", marginBottom: 4 }}>
                  {activeForm.title}
                </div>
                <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)", marginBottom: beginnerTip ? 6 : 10 }}>
                  {activeForm.description}
                </div>
                {beginnerTip ? (
                  <div
                    style={{
                      fontSize: "0.8rem",
                      color: "var(--accent)",
                      marginBottom: activeForm.fields.length > 0 ? 10 : 4,
                      lineHeight: 1.5,
                    }}
                  >
                    쉽게 이해하기: {beginnerTip}
                  </div>
                ) : null}
                {activeForm.fields.length > 0 ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {activeForm.fields.map((field) => {
                      const isInteger = field.integer ?? field.kind === "int";
                      const hintText = field.help_text ?? field.hint;
                      return (
                        <div key={field.key} className="field">
                          <label htmlFor={`sf-${field.key}`}>
                            {field.label}
                            {field.unit ? ` (${field.unit})` : ""}
                          </label>
                          <input
                            id={`sf-${field.key}`}
                            className="input num"
                            type={field.kind === "str" ? "text" : "number"}
                            step={field.step ?? (isInteger ? 1 : "0.1")}
                            min={field.minimum ?? field.min_value}
                            max={field.maximum ?? field.max_value}
                            value={formValues[field.key] ?? field.default}
                            onChange={(e) =>
                              setFormValues((prev) => ({ ...prev, [field.key]: e.target.value }))
                            }
                          />
                          {hintText ? <span className="field-hint">{hintText}</span> : null}
                        </div>
                      );
                    })}
                  </div>
                ) : null}
                <div
                  className="num"
                  style={{
                    marginTop: 8,
                    fontSize: "0.78rem",
                    color: paramPreview.valid ? "var(--text-muted)" : "var(--bear)",
                  }}
                >
                  적용될 수치: {paramPreview.text || "별도 숫자 설정 없이 기본 동작"}
                </div>
              </div>
            ) : null}

            <div className="field">
              <label>한 번에 투자할 비율 (추천 프리셋)</label>
              <div className="seg-group">
                <button
                  type="button"
                  className={`seg-btn ${maxWeight === "0.3" ? "active" : ""}`}
                  onClick={() => applyRiskPreset("0.3", "10", "5")}
                >
                  보수적 (30%)
                </button>
                <button
                  type="button"
                  className={`seg-btn ${maxWeight === "0.5" ? "active" : ""}`}
                  onClick={() => applyRiskPreset("0.5", "10", "5")}
                >
                  표준 (50%)
                </button>
                <button
                  type="button"
                  className={`seg-btn ${maxWeight === "1" ? "active" : ""}`}
                  onClick={() => applyRiskPreset("1", "10", "5")}
                >
                  최대 (100%)
                </button>
              </div>
              <span className="field-hint">처음이라면 30% 또는 50%처럼 여유 현금을 남기는 편이 안전합니다.</span>
            </div>

            <div className="grid-2">
              <div className="field">
                <label htmlFor="bt-cash">시작 가상 자금 (USDT)</label>
                <input
                  id="bt-cash"
                  className="input num"
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                />
                <span className="field-hint">1 USDT ≈ 1달러 가치의 가상 자금</span>
              </div>
              <div className="field">
                <label htmlFor="bt-max-weight">최대 투자 비율 (0~1)</label>
                <input
                  id="bt-max-weight"
                  className="input num"
                  value={maxWeight}
                  onChange={(e) => setMaxWeight(e.target.value)}
                />
                <span className="field-hint">보유 자금의 {Number.isFinite(weightPct) ? weightPct : 0}%까지 매수</span>
              </div>
              <div className="field">
                <label htmlFor="bt-fee">거래소 수수료 (bps)</label>
                <input
                  id="bt-fee"
                  className="input num"
                  value={feeBps}
                  onChange={(e) => setFeeBps(e.target.value)}
                />
                <span className="field-hint">약 {feePct}% 반영 (10bps = 0.1%)</span>
              </div>
              <div className="field">
                <label htmlFor="bt-slippage">체결 오차·슬리피지 (bps)</label>
                <input
                  id="bt-slippage"
                  className="input num"
                  value={slippageBps}
                  onChange={(e) => setSlippageBps(e.target.value)}
                />
                <span className="field-hint">매매 순간 가격 밀림 {slipPct}% 가정</span>
              </div>
            </div>

            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.84rem" }}>
              <input
                type="checkbox"
                checked={includeStress}
                onChange={(e) => setIncludeStress(e.target.checked)}
              />
              <span>악조건 시험(수수료와 오차가 2배일 때도 버티는지) 함께 확인</span>
            </label>

            <div style={{ display: "flex", gap: 8 }}>
              {activeTask?.kind === "backtest_run" ? (
                <button
                  type="button"
                  className="btn btn-danger"
                  style={{ flex: 1 }}
                  onClick={() => void cancelActive(activeTask.task_id)}
                >
                  백테스트 중단
                </button>
              ) : null}
              <button
                type="button"
                className="btn btn-primary"
                style={{ flex: 1 }}
                disabled={!paramPreview.valid || !snapId}
                onClick={() => void handleRun()}
              >
                <Play size={15} aria-hidden="true" />
                <span>백테스트 실행</span>
              </button>
            </div>
          </section>

          {/* Right: Results & Clickable History */}
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {summary ? (
              <>
                <section className="panel">
                  <div className="panel-header">
                    <div>
                      <h2 className="panel-title">
                        최근 실행 성과 KPI ({strategyTitle(summary.strategy_id)} · {summary.run_id})
                      </h2>
                      <p className="panel-subtitle">
                        거래소 수수료와 가격 오차를 모두 뺀 현실적인 모의 성적입니다.
                      </p>
                    </div>
                    <NextStepButton
                      targetTabIndex={2}
                      label="차트로 자세히 보기"
                      snapshotId={snapId}
                    />
                  </div>
                  <div className="kpi-grid">
                    <div className="kpi-card">
                      <div className="kpi-label">테스트 종료 시 내 자산</div>
                      <div className="kpi-value">{formatUsdt(summary.final_equity)}</div>
                      <div className="kpi-hint">시작 {formatUsdt(summary.initial_equity, 0)}</div>
                    </div>
                    <div className="kpi-card">
                      <div className="kpi-label">총 수익률</div>
                      <div
                        className="kpi-value"
                        style={{ color: Number(summary.net_pnl) >= 0 ? "var(--bull)" : "var(--bear)" }}
                      >
                        {summary.cumulative_return_pct}
                      </div>
                      <div className="kpi-hint">순손익 {formatUsdt(summary.net_pnl)}</div>
                    </div>
                    <div className="kpi-card">
                      <div className="kpi-label">최대 손실폭 (MDD)</div>
                      <div className="kpi-value" style={{ color: "var(--bear)" }}>
                        {summary.max_drawdown_pct}
                      </div>
                      <div className="kpi-hint">가장 잘나갈 때 대비 최대로 빠진 비율</div>
                    </div>
                    <div className="kpi-card">
                      <div className="kpi-label">안정성 점수 (샤프 비율)</div>
                      <div className="kpi-value">{summary.sharpe_ratio}</div>
                      <div className="kpi-hint">숫자가 클수록 출렁임 없이 꾸준히 벌었다는 뜻</div>
                    </div>
                    <div className="kpi-card">
                      <div className="kpi-label">승률 (이긴 비율)</div>
                      <div className="kpi-value">{summary.win_rate}</div>
                      <div className="kpi-hint">사고판 거래 중 이익으로 끝난 비율</div>
                    </div>
                    <div className="kpi-card">
                      <div className="kpi-label">사고판 횟수 (완료 / 전체)</div>
                      <div className="kpi-value">
                        {summary.completed_trade_count} / {summary.fill_count}
                      </div>
                      <div className="kpi-hint">지불한 가상 수수료 {formatUsdt(summary.total_fees)}</div>
                    </div>
                  </div>
                </section>

                <div className="grid-2">
                  <section className="panel">
                    <div className="panel-header">
                      <h2 className="panel-title">완료된 매매 내역 ({trades.length})</h2>
                    </div>
                    {trades.length === 0 ? (
                      <p className="secondary" style={{ fontSize: "0.86rem", margin: 0 }}>
                        사서 판 왕복 거래가 아직 끝나지 않았습니다(단순 보유 전략은 끝까지 들고 있어 0건으로 보일 수 있어요).
                      </p>
                    ) : (
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>산 가격</th>
                              <th>판 가격</th>
                              <th>수량</th>
                              <th>손익</th>
                            </tr>
                          </thead>
                          <tbody>
                            {trades.map((t, idx) => {
                              const pnl = Number(t.net_pnl ?? 0);
                              return (
                                <tr key={idx}>
                                  <td className="num cell-nowrap">{formatNum(t.entry_price)}</td>
                                  <td className="num cell-nowrap">{formatNum(t.exit_price)}</td>
                                  <td className="num cell-nowrap">{formatNum(t.quantity, 4)}</td>
                                  <td
                                    className="num cell-nowrap"
                                    style={{ color: pnl >= 0 ? "var(--bull)" : "var(--bear)" }}
                                  >
                                    {formatNum(t.net_pnl)}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>

                  <section className="panel">
                    <div className="panel-header">
                      <div>
                        <h2 className="panel-title">실행 이력 ({history.length})</h2>
                        <p className="panel-subtitle">줄을 누르면 그 테스트 결과를 위에서 다시 볼 수 있어요.</p>
                      </div>
                    </div>
                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>매매 전략</th>
                            <th>수익률</th>
                            <th>최대 손실폭</th>
                            <th>번호</th>
                          </tr>
                        </thead>
                        <tbody>
                          {history.map((r) => {
                            const isSelected = r.run_id === summary.run_id;
                            return (
                              <tr
                                key={r.run_id}
                                className={`selectable ${isSelected ? "selected-row" : ""}`}
                                onClick={() => setActiveRunId(r.run_id)}
                              >
                                <td className="cell-nowrap" style={{ fontWeight: 600 }}>
                                  {strategyTitle(r.strategy_id)}
                                </td>
                                <td className="num cell-nowrap">{r.cumulative_return_pct}</td>
                                <td className="num cell-nowrap">{r.max_drawdown_pct}</td>
                                <td className="num muted cell-nowrap">{r.run_id}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </section>
                </div>
              </>
            ) : (
              <EmptyState
                title="아직 실행한 백테스트가 없어요"
                description="왼쪽에서 매매 전략을 고른 뒤 '백테스트 실행'을 누르면 예상 수익률과 최대 손실폭이 여기에 계산됩니다."
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
