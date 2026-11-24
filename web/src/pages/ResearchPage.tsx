import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { NextStepButton } from "../components/NextStepButton";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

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
  const [promptVer, setPromptVer] = useState("prompt-v1");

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
  };

  const handleScenarios = async () => {
    await runTask(() =>
      api.runScenarios({
        forecast_id: forecastId || state?.suggested_forecast_id || "예측_01",
        trend_direction: trendDir,
      }),
    );
    await queryClient.invalidateQueries({ queryKey: ["research"] });
  };

  const handleExport = async () => {
    await runTask(() => api.exportReports({ prefix: exportPrefix || "report" }));
    await queryClient.invalidateQueries({ queryKey: ["research"] });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">④ AI 리서치 · 근거 원장 · 보고서</h1>
            <p className="panel-subtitle">
              실험 해시를 영구 보관하고, 검증된 사실과 루머를 분리해 시나리오·수정 이력·보고서를 관리합니다.
            </p>
          </div>
          <NextStepButton targetTabIndex={4} label="다음 단계: ⑤ 블라인드 훈련" />
        </div>

        <div className="grid-3">
          <div className="field">
            <label htmlFor="res-exp-name">실험 이름</label>
            <input
              id="res-exp-name"
              className="input"
              placeholder={state?.suggested_experiment_name ?? "전략실험_01"}
              value={expName}
              onChange={(e) => setExpName(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="res-model-ver">모델 버전</label>
            <input
              id="res-model-ver"
              className="input num"
              value={modelVer}
              onChange={(e) => setModelVer(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="res-prompt-ver">프롬프트 버전</label>
            <input
              id="res-prompt-ver"
              className="input num"
              value={promptVer}
              onChange={(e) => setPromptVer(e.target.value)}
            />
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!hasLatestRun}
            onClick={() => void handleArchive()}
          >
            최근 백테스트 실험 보관
          </button>
          <input
            aria-label="보고서 파일 접두어"
            className="input num"
            style={{ width: 150 }}
            value={exportPrefix}
            onChange={(e) => setExportPrefix(e.target.value)}
          />
          <button
            type="button"
            className="btn"
            disabled={!hasLatestRun}
            onClick={() => void handleExport()}
          >
            보고서 내보내기 (JSON/CSV)
          </button>
          {!hasLatestRun ? (
            <span style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
              실험 보관·내보내기는 ② 백테스트 실행 후 활성화됩니다.
            </span>
          ) : null}
        </div>

        {state?.last_export_files && Object.keys(state.last_export_files).length > 0 ? (
          <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
            {Object.entries(state.last_export_files).map(([kind, file]) => (
              <a
                key={kind}
                className="btn btn-bull"
                href={file.download_url}
                download={file.filename}
                style={{ textDecoration: "none" }}
              >
                <Download size={14} aria-hidden="true" />
                <span>
                  {kind.toUpperCase()} 내려받기 ({file.filename})
                </span>
              </a>
            ))}
          </div>
        ) : null}
      </section>

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">보관된 실험 ({experiments.length})</h2>
        </div>
        {experiments.length === 0 ? (
          <p style={{ color: "var(--text-secondary)", fontSize: "0.86rem" }}>
            아직 보관된 실험이 없습니다.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>실험 ID</th>
                  <th>이름</th>
                  <th>전략</th>
                  <th>Spec 해시</th>
                  <th>결과 다이제스트</th>
                </tr>
              </thead>
              <tbody>
                {experiments.map((ex) => (
                  <tr key={ex.experiment_id}>
                    <td className="num">{ex.experiment_id}</td>
                    <td>{ex.experiment_name}</td>
                    <td>{ex.strategy_id}</td>
                    <td className="num">{ex.spec_hash.slice(0, 12)}</td>
                    <td className="num">{ex.result_digest.slice(0, 12)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">근거 원장 (사실 / 루머 분리)</h2>
        </div>
        <div className="grid-3" style={{ marginBottom: 12 }}>
          <div className="field">
            <label htmlFor="ev-summary">근거 요약</label>
            <input
              id="ev-summary"
              className="input"
              placeholder="예: 현물 ETF 순유입 2억 달러 공시 확인"
              value={evSummary}
              onChange={(e) => setEvSummary(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="ev-source">출처</label>
            <input
              id="ev-source"
              className="input"
              placeholder="예: 공식 공시 / 소셜 루머"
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
              <span>검증된 사실(Fact)로 분류 (해제 시 루머로 격리)</span>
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

        <div className="grid-2">
          <div>
            <h3 style={{ margin: "0 0 8px", fontSize: "0.92rem", color: "var(--bull)" }}>
              수용된 사실 근거 ({state?.fact_evidence.length ?? 0})
            </h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>출처</th>
                    <th>요약</th>
                  </tr>
                </thead>
                <tbody>
                  {(state?.fact_evidence ?? []).map((r) => (
                    <tr key={r.evidence_id}>
                      <td className="num">{r.evidence_id}</td>
                      <td>{r.source_name}</td>
                      <td>{r.summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <h3 style={{ margin: "0 0 8px", fontSize: "0.92rem", color: "var(--warn)" }}>
              격리된 루머·미확인 ({state?.rumor_evidence.length ?? 0})
            </h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>출처</th>
                    <th>요약</th>
                  </tr>
                </thead>
                <tbody>
                  {(state?.rumor_evidence ?? []).map((r) => (
                    <tr key={r.evidence_id}>
                      <td className="num">{r.evidence_id}</td>
                      <td>{r.source_name}</td>
                      <td>{r.summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">시나리오 3종 분석</h2>
          </div>
          <div style={{ display: "flex", gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
            <input
              aria-label="예측 ID"
              className="input num"
              placeholder={state?.suggested_forecast_id ?? "예측_01"}
              value={forecastId}
              onChange={(e) => setForecastId(e.target.value)}
            />
            <select
              aria-label="추세 방향"
              className="select"
              value={trendDir}
              onChange={(e) => setTrendDir(e.target.value)}
            >
              <option value="bullish">강세 가정 (bullish)</option>
              <option value="neutral">중립 가정 (neutral)</option>
              <option value="bearish">약세 가정 (bearish)</option>
            </select>
            <button type="button" className="btn btn-primary" onClick={() => void handleScenarios()}>
              시나리오 분석 실행
            </button>
          </div>
          <p style={{ fontSize: "0.85rem", color: "var(--text-secondary)", marginTop: 0 }}>
            상태: <strong>{state?.analyst_status_text ?? "-"}</strong>
          </p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>시나리오</th>
                  <th>방향</th>
                  <th>조건</th>
                  <th>무효화</th>
                </tr>
              </thead>
              <tbody>
                {(state?.scenario_rows ?? []).map((s, idx) => (
                  <tr key={idx}>
                    <td>{s.name}</td>
                    <td>{s.implied_bias}</td>
                    <td>{s.trigger_condition}</td>
                    <td>{s.invalidation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">예측 수정 이력</h2>
          </div>
          <div style={{ display: "flex", gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
            <input
              aria-label="수정 사유"
              className="input"
              style={{ flex: 1, minWidth: 160 }}
              placeholder="수정 사유 입력"
              value={revReason}
              onChange={(e) => setRevReason(e.target.value)}
            />
            <select
              aria-label="결정 종류"
              className="select"
              value={revDecision}
              onChange={(e) => setRevDecision(e.target.value)}
            >
              <option value="WAIT">관망 (WAIT)</option>
              <option value="NO_TRADE">매매 안 함 (NO_TRADE)</option>
              <option value="BUY">매수 검토 (BUY)</option>
              <option value="SELL">매도 검토 (SELL)</option>
            </select>
            <input
              aria-label="목표 비중"
              className="input num"
              style={{ width: 80 }}
              value={revWeight}
              onChange={(e) => setRevWeight(e.target.value)}
            />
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
                  <th>개정</th>
                  <th>판단</th>
                  <th>비중</th>
                  <th>사유</th>
                </tr>
              </thead>
              <tbody>
                {(state?.revision_rows ?? []).map((r) => (
                  <tr key={r.revision}>
                    <td className="num">v{r.revision}</td>
                    <td>{r.decision_kind}</td>
                    <td className="num">{r.target_weight}</td>
                    <td>{r.reason}</td>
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
