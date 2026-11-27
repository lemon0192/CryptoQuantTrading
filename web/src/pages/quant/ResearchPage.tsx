import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Download, FileCheck2, ShieldAlert } from "lucide-react";
import { api } from "../../api/client";
import { useTaskRunner } from "../../api/ws";
import { NextStepButton } from "../../components/NextStepButton";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { decisionLabel, strategyTitle } from "../../utils/labels";

export function ResearchPage() {
  const queryClient = useQueryClient();
  const { runTask } = useTaskRunner();
  const setBanner = useWorkspaceStore((s) => s.setBanner);

  const stateQuery = useQuery({ queryKey: ["research", "state"], queryFn: api.getResearchState });
  const expQuery = useQuery({ queryKey: ["research", "experiments"], queryFn: api.getExperiments });
  const runsQuery = useQuery({ queryKey: ["backtest", "runs"], queryFn: api.getBacktestRuns });

  const state = stateQuery.data;
  const experiments = expQuery.data?.experiments ?? [];
  const hasLatestRun = Boolean(runsQuery.data?.latest_summary);

  const [expName, setExpName] = useState("");
  const [modelVer, setModelVer] = useState("rule-v1");
  const [promptVer, setPromptVer] = useState("memo-v1");

  const [evSummary, setEvSummary] = useState("");
  const [evSource, setEvSource] = useState("");
  const [evIsFact, setEvIsFact] = useState(true);

  const [forecastId, setForecastId] = useState("");
  const [trendDir, setTrendDir] = useState("bullish");

  const [revReason, setRevReason] = useState("");
  const [revDecision, setRevDecision] = useState("WAIT");
  const [revWeight, setRevWeight] = useState("0");

  const [exportPrefix, setExportPrefix] = useState("report");

  const addEvidenceMutation = useMutation({
    mutationFn: api.addEvidence,
    onSuccess: () => {
      setEvSummary("");
      setEvSource("");
      void queryClient.invalidateQueries({ queryKey: ["research"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err: Error & { detail?: string }) => {
      setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
    },
  });

  const reviseMutation = useMutation({
    mutationFn: api.reviseForecast,
    onSuccess: () => {
      setRevReason("");
      void queryClient.invalidateQueries({ queryKey: ["research"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err: Error & { detail?: string }) => {
      setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
    },
  });

  const handleArchive = async () => {
    await runTask(() =>
      api.archiveExperiment({
        experiment_name: expName || state?.suggested_experiment_name || "전략실험",
        model_version: modelVer,
        prompt_version: promptVer,
      }),
    );
    await queryClient.invalidateQueries({ queryKey: ["research"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const handleScenarios = async () => {
    await runTask(() =>
      api.runScenarios({
        forecast_id: forecastId || state?.suggested_forecast_id || "예측_01",
        trend_direction: trendDir,
      }),
    );
    await queryClient.invalidateQueries({ queryKey: ["research"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const handleExport = async () => {
    await runTask(() => api.exportReports({ prefix: exportPrefix || "report" }));
    await queryClient.invalidateQueries({ queryKey: ["research"] });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Page Intro */}
      <section className="panel">
        <div className="panel-header" style={{ marginBottom: 0 }}>
          <div>
            <div className="step-kicker">4단계 · 결과 저장 및 근거 정리</div>
            <h1 className="page-title">④ AI 리서치 · 근거 정리 · 보고서 저장</h1>
            <p className="panel-subtitle">
              테스트 결과를 내 컴퓨터에 영구 보관하고, 믿을 수 있는 사실과 확인 안 된 소문을 나눠 적은 뒤 3가지 시장 시나리오와 보고서 파일로 만듭니다.
            </p>
          </div>
          <NextStepButton targetTabIndex={4} label="다음 단계: ⑤ 블라인드 훈련" />
        </div>
      </section>

      {/* Step 1: Experiment Archive & Export */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">1) 전략 실험 보관 · 보고서 파일 내려받기</h2>
            <p className="panel-subtitle">
              ② 전략 테스트에서 돌려본 결과를 나중에 다시 볼 수 있게 저장하거나, 엑셀용 CSV·상세 JSON 파일로 내려받습니다.
            </p>
          </div>
          {!hasLatestRun ? (
            <span className="pill pill-warn">먼저 ② 전략 테스트를 1회 실행하면 열립니다</span>
          ) : null}
        </div>

        <div className="grid-2">
          <div className="panel-soft" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="grid-3">
              <div className="field">
                <label htmlFor="res-exp-name">실험 이름</label>
                <input
                  id="res-exp-name"
                  className="input"
                  placeholder={state?.suggested_experiment_name ?? "예: 이평선_첫테스트"}
                  value={expName}
                  onChange={(e) => setExpName(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="res-model-ver">규칙 버전</label>
                <input
                  id="res-model-ver"
                  className="input num"
                  value={modelVer}
                  onChange={(e) => setModelVer(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="res-prompt-ver">메모 구분</label>
                <input
                  id="res-prompt-ver"
                  className="input num"
                  value={promptVer}
                  onChange={(e) => setPromptVer(e.target.value)}
                />
              </div>
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!hasLatestRun}
                onClick={() => void handleArchive()}
              >
                <Archive size={15} aria-hidden="true" />
                <span>최근 백테스트 실험 보관</span>
              </button>

              <div className="field" style={{ minWidth: 140 }}>
                <label htmlFor="res-export-prefix">내려받을 파일 이름</label>
                <input
                  id="res-export-prefix"
                  aria-label="보고서 파일 접두어"
                  className="input num"
                  value={exportPrefix}
                  onChange={(e) => setExportPrefix(e.target.value)}
                />
              </div>

              <button
                type="button"
                className="btn"
                disabled={!hasLatestRun}
                onClick={() => void handleExport()}
              >
                <Download size={15} aria-hidden="true" />
                <span>보고서 내보내기 (JSON/CSV)</span>
              </button>
            </div>

            {state?.last_export_files && Object.keys(state.last_export_files).length > 0 ? (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {Object.entries(state.last_export_files).map(([kind, file]) => (
                  <a
                    key={kind}
                    className="btn btn-bull btn-sm"
                    href={file.download_url}
                    download={file.filename}
                  >
                    <Download size={14} aria-hidden="true" />
                    <span>
                      {kind.toUpperCase()} 내려받기 ({file.filename})
                    </span>
                  </a>
                ))}
              </div>
            ) : null}
          </div>

          <div>
            <div style={{ fontWeight: 700, fontSize: "0.9rem", marginBottom: 8 }}>
              보관된 실험 ({experiments.length})
            </div>
            {experiments.length === 0 ? (
              <div className="panel-soft secondary" style={{ fontSize: "0.85rem" }}>
                아직 저장한 실험이 없습니다. 테스트 결과를 남기려면 왼쪽에서 '최근 백테스트 실험 보관'을 눌러주세요.
              </div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>실험 이름</th>
                      <th>전략</th>
                      <th>검증 코드</th>
                    </tr>
                  </thead>
                  <tbody>
                    {experiments.map((ex) => (
                      <tr key={ex.experiment_id}>
                        <td className="cell-wrap" style={{ fontWeight: 600 }}>
                          {ex.experiment_name}
                        </td>
                        <td className="cell-nowrap">{strategyTitle(ex.strategy_id)}</td>
                        <td className="num muted cell-nowrap">
                          {ex.spec_hash.slice(0, 8)} · {ex.result_digest.slice(0, 8)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </section>

      {/* Step 2: Fact vs Rumor Evidence Ledger */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">근거 원장 (사실 / 루머 분리)</h2>
            <p className="panel-subtitle">
              카더라 소문 때문에 잘못 판단하지 않도록, 출처가 확실한 사실과 미확인 소문을 따로 모아 AI 판단에 사실만 반영합니다.
            </p>
          </div>
        </div>

        <div className="panel-soft" style={{ marginBottom: 14 }}>
          <div className="grid-3">
            <div className="field">
              <label htmlFor="ev-summary">근거 요약</label>
              <input
                id="ev-summary"
                className="input"
                placeholder="예: 미국 ETF 자금 유입 공식 발표"
                value={evSummary}
                onChange={(e) => setEvSummary(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="ev-source">출처</label>
              <input
                id="ev-source"
                className="input"
                placeholder="예: 공식 공시 / 익명 게시판"
                value={evSource}
                onChange={(e) => setEvSource(e.target.value)}
              />
            </div>
            <div className="field" style={{ justifyContent: "flex-end" }}>
              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={evIsFact}
                  onChange={(e) => setEvIsFact(e.target.checked)}
                />
                <span>검증된 사실로 등록 (체크 해제 시 소문으로 격리)</span>
              </label>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() =>
                  addEvidenceMutation.mutate({
                    summary: evSummary,
                    source_name: evSource,
                    is_fact: evIsFact,
                  })
                }
              >
                근거 등록
              </button>
            </div>
          </div>
        </div>

        <div className="grid-2">
          <div>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 6,
                marginBottom: 8,
                fontWeight: 700,
                fontSize: "0.92rem",
                color: "var(--bull)",
              }}
            >
              <FileCheck2 size={16} aria-hidden="true" />
              <span>수용된 사실 근거 ({state?.fact_evidence.length ?? 0})</span>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>출처</th>
                    <th>내용</th>
                    <th>등록 번호</th>
                  </tr>
                </thead>
                <tbody>
                  {(state?.fact_evidence ?? []).length === 0 ? (
                    <tr>
                      <td colSpan={3} className="muted">
                        아직 등록된 사실 근거가 없습니다.
                      </td>
                    </tr>
                  ) : (
                    (state?.fact_evidence ?? []).map((r) => (
                      <tr key={r.evidence_id}>
                        <td className="cell-nowrap">{r.source_name}</td>
                        <td className="cell-wrap">{r.summary}</td>
                        <td className="num muted cell-nowrap">{r.evidence_id}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 6,
                marginBottom: 8,
                fontWeight: 700,
                fontSize: "0.92rem",
                color: "var(--warn)",
              }}
            >
              <ShieldAlert size={16} aria-hidden="true" />
              <span>격리된 루머·미확인 ({state?.rumor_evidence.length ?? 0})</span>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>출처</th>
                    <th>내용</th>
                    <th>등록 번호</th>
                  </tr>
                </thead>
                <tbody>
                  {(state?.rumor_evidence ?? []).length === 0 ? (
                    <tr>
                      <td colSpan={3} className="muted">
                        격리된 미확인 소문이 없습니다.
                      </td>
                    </tr>
                  ) : (
                    (state?.rumor_evidence ?? []).map((r) => (
                      <tr key={r.evidence_id}>
                        <td className="cell-nowrap">{r.source_name}</td>
                        <td className="cell-wrap">{r.summary}</td>
                        <td className="num muted cell-nowrap">{r.evidence_id}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      {/* Step 3: 3-Scenario Analysis & Forecast Revisions */}
      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">3) 상승·중립·하락 시나리오 3종 만들기</h2>
              <p className="panel-subtitle">
                위에서 모은 '사실 근거'를 바탕으로 앞으로 일어날 수 있는 3가지 상황과 손절(무효) 기준을 미리 정해 둡니다.
              </p>
            </div>
          </div>

          <div className="grid-2" style={{ marginBottom: 10 }}>
            <div className="field">
              <label htmlFor="res-forecast-id">시나리오 이름</label>
              <input
                id="res-forecast-id"
                aria-label="예측 ID"
                className="input num"
                placeholder={state?.suggested_forecast_id ?? "예측_01"}
                value={forecastId}
                onChange={(e) => setForecastId(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="res-trend-dir">현재 내가 보는 시장 방향</label>
              <select
                id="res-trend-dir"
                aria-label="추세 방향"
                className="select"
                value={trendDir}
                onChange={(e) => setTrendDir(e.target.value)}
              >
                <option value="bullish">오를 가능성이 높음 (상승 우위)</option>
                <option value="neutral">방향을 모르겠음 (중립·관망)</option>
                <option value="bearish">내릴 가능성이 높음 (하락 우위)</option>
              </select>
            </div>
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 10,
              marginBottom: 12,
              flexWrap: "wrap",
            }}
          >
            <span className="pill pill-accent">
              상태: {state?.analyst_status_text || "아직 시나리오 분석 전"}
            </span>
            <button type="button" className="btn btn-primary" onClick={() => void handleScenarios()}>
              시나리오 분석 실행
            </button>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>시나리오</th>
                  <th>방향</th>
                  <th>언제 이렇게 되나요?</th>
                  <th>틀렸다고 볼 기준</th>
                </tr>
              </thead>
              <tbody>
                {(state?.scenario_rows ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={4} className="muted">
                      위에서 '시나리오 분석 실행'을 누르면 상승·기본·하락 3가지 계획이 만들어집니다.
                    </td>
                  </tr>
                ) : (
                  (state?.scenario_rows ?? []).map((s, idx) => (
                    <tr key={idx}>
                      <td className="cell-nowrap" style={{ fontWeight: 600 }}>{s.name}</td>
                      <td className="cell-nowrap">{s.implied_bias}</td>
                      <td className="cell-wrap">{s.trigger_condition}</td>
                      <td className="cell-wrap">{s.invalidation}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">4) 계획 변경 메모 (예측 수정 이력)</h2>
              <p className="panel-subtitle">
                시장 상황이 달라져 기존 투자 비중이나 의견을 바꿀 때 왜 바꿨는지 기록을 남깁니다.
              </p>
            </div>
          </div>

          <div className="grid-3" style={{ marginBottom: 10 }}>
            <div className="field">
              <label htmlFor="res-rev-reason">수정 사유</label>
              <input
                id="res-rev-reason"
                aria-label="수정 사유"
                className="input"
                placeholder="예: 변동성이 커져 비중을 줄임"
                value={revReason}
                onChange={(e) => setRevReason(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="res-rev-decision">변경할 판단</label>
              <select
                id="res-rev-decision"
                aria-label="결정 종류"
                className="select"
                value={revDecision}
                onChange={(e) => setRevDecision(e.target.value)}
              >
                <option value="WAIT">지켜보기 (관망)</option>
                <option value="NO_TRADE">매매 쉬기</option>
                <option value="BUY">매수 검토</option>
                <option value="SELL">매도 검토</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="res-rev-weight">목표 투자 비율 (0~1)</label>
              <input
                id="res-rev-weight"
                aria-label="목표 비중"
                className="input num"
                value={revWeight}
                onChange={(e) => setRevWeight(e.target.value)}
              />
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
            <button
              type="button"
              className="btn"
              disabled={!state?.active_forecast_id}
              onClick={() =>
                reviseMutation.mutate({
                  reason: revReason,
                  decision_kind: revDecision,
                  weight_text: revWeight,
                })
              }
            >
              예측 수정 기록
            </button>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>버전</th>
                  <th>판단</th>
                  <th>목표 비율</th>
                  <th>바꾼 이유</th>
                </tr>
              </thead>
              <tbody>
                {(state?.revision_rows ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={4} className="muted">
                      먼저 왼쪽에서 시나리오 분석을 실행하면 수정 메모를 남길 수 있습니다.
                    </td>
                  </tr>
                ) : (
                  (state?.revision_rows ?? []).map((r) => (
                    <tr key={r.revision}>
                      <td className="num cell-nowrap">v{r.revision}</td>
                      <td className="cell-nowrap">{decisionLabel(r.decision_kind)}</td>
                      <td className="num cell-nowrap">{r.target_weight}</td>
                      <td className="cell-wrap">{r.reason}</td>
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
