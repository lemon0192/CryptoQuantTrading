import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { CandleOnlyChart } from "../components/FinancialCharts";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

export function MacroCockpitPage() {
  const queryClient = useQueryClient();
  const { runTask } = useTaskRunner();
  const setBanner = useWorkspaceStore((s) => s.setBanner);

  const cockpitQuery = useQuery({ queryKey: ["cockpit"], queryFn: api.getCockpit });
  const data = cockpitQuery.data;
  const summary = (data?.summary ?? {}) as Record<string, unknown>;
  const verdict = (summary.verdict ?? {}) as Record<string, unknown>;
  const llm = (summary.llm ?? {}) as Record<string, unknown>;
  const weights = (summary.weights ?? {}) as Record<string, number>;

  const [intelText, setIntelText] = useState("");
  const [intelDomain, setIntelDomain] = useState("news");
  const [intelRumor, setIntelRumor] = useState(false);
  const [intelDir, setIntelDir] = useState("neutral");
  const [question, setQuestion] = useState("");

  const [provider, setProvider] = useState("fallback");
  const [modelName, setModelName] = useState("");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [llmSecret, setLlmSecret] = useState("");

  const onError = (err: Error & { detail?: string }) => {
    setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
  };
  const invalidate = () => void queryClient.invalidateQueries({ queryKey: ["cockpit"] });

  const ctxMut = useMutation({
    mutationFn: ({ sym, tf }: { sym: string; tf: string }) => api.setCockpitContext(sym, tf),
    onSuccess: invalidate,
    onError,
  });
  const filterMut = useMutation({
    mutationFn: api.setCockpitFeedFilter,
    onSuccess: invalidate,
    onError,
  });
  const emergencyMut = useMutation({
    mutationFn: api.toggleCockpitEmergency,
    onSuccess: invalidate,
    onError,
  });
  const stepMut = useMutation({
    mutationFn: api.stepCockpitBar,
    onSuccess: invalidate,
    onError,
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">매크로 콕핏 · 통합 상황실</h1>
            <p className="panel-subtitle">
              시세, 거시 피드, 첩보/루머, AI 참모 맥락 판단을 한 화면에서 점검합니다.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <select
              aria-label="콕핏 종목"
              className="select num"
              value={String(summary.symbol ?? "BTCUSDT")}
              onChange={(e) =>
                ctxMut.mutate({ sym: e.target.value, tf: String(summary.timeframe ?? "1h") })
              }
            >
              <option value="BTCUSDT">BTCUSDT</option>
              <option value="ETHUSDT">ETHUSDT</option>
              <option value="SOLUSDT">SOLUSDT</option>
            </select>
            <select
              aria-label="콕핏 시간봉"
              className="select num"
              value={String(summary.timeframe ?? "1h")}
              onChange={(e) =>
                ctxMut.mutate({ sym: String(summary.symbol ?? "BTCUSDT"), tf: e.target.value })
              }
            >
              <option value="1h">1h</option>
              <option value="4h">4h</option>
              <option value="1d">1d</option>
            </select>
            <button
              type="button"
              className="btn"
              onClick={() => void runTask(api.refreshCockpitFeeds)}
            >
              매크로 피드 수집
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => void runTask(api.fetchCockpitCandles)}
            >
              최신 시세 갱신
            </button>
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => emergencyMut.mutate()}
            >
              {summary.emergency_stop_active ? "비상 정지 해제" : "비상 정지"}
            </button>
          </div>
        </div>

        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">현재가 · 등락 ({String(summary.data_origin_label ?? "DEMO")})</div>
            <div className="kpi-value">
              {String(summary.latest_price ?? "-")} ({String(summary.price_change_pct ?? "-")})
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">AI 종합 맥락</div>
            <div className="kpi-value">{String(verdict.stance_label ?? verdict.stance ?? "-")}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">가중치 (유동/외교/뉴스/시장)</div>
            <div className="kpi-value">
              {weights.liquidity ?? 25}/{weights.diplomacy ?? 25}/{weights.news ?? 25}/
              {weights.market ?? 25}
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">AI 엔진</div>
            <div className="kpi-value">
              {String(llm.provider ?? "fallback")} ({llm.has_key ? String(llm.masked_key) : "키 없음"})
            </div>
          </div>
        </div>
      </section>

      {data?.chart_frame ? (
        <CandleOnlyChart frame={data.chart_frame} title="상황실 기준 캔들" height={280} />
      ) : null}

      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">첩보 등록 · 피드 ({data?.feed_rows.length ?? 0})</h2>
            <select
              aria-label="피드 필터"
              className="select"
              value={data?.feed_filter ?? "all"}
              onChange={(e) => filterMut.mutate(e.target.value)}
            >
              <option value="all">전체</option>
              <option value="rumor">루머만</option>
              <option value="liquidity">유동성</option>
              <option value="diplomacy">외교</option>
              <option value="news">뉴스</option>
            </select>
          </div>

          <div style={{ display: "flex", gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
            <input
              aria-label="첩보 요약"
              className="input"
              style={{ flex: 1, minWidth: 160 }}
              placeholder="새 뉴스 또는 첩보 입력"
              value={intelText}
              onChange={(e) => setIntelText(e.target.value)}
            />
            <select
              aria-label="첩보 분야"
              className="select"
              value={intelDomain}
              onChange={(e) => setIntelDomain(e.target.value)}
            >
              <option value="news">뉴스</option>
              <option value="liquidity">유동성</option>
              <option value="diplomacy">외교</option>
              <option value="market">시장</option>
            </select>
            <select
              aria-label="첩보 방향"
              className="select"
              value={intelDir}
              onChange={(e) => setIntelDir(e.target.value)}
            >
              <option value="bullish">강세</option>
              <option value="neutral">중립</option>
              <option value="bearish">약세</option>
            </select>
            <label style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <input
                type="checkbox"
                checked={intelRumor}
                onChange={(e) => setIntelRumor(e.target.checked)}
              />
              <span>루머</span>
            </label>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                void runTask(() =>
                  api.addCockpitIntel({
                    summary: intelText,
                    domain: intelDomain,
                    is_rumor: intelRumor,
                    direction: intelDir,
                  }),
                );
                setIntelText("");
              }}
            >
              등록
            </button>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>분야</th>
                  <th>구분</th>
                  <th>내용</th>
                </tr>
              </thead>
              <tbody>
                {(data?.feed_rows ?? []).map((f, idx) => (
                  <tr key={idx}>
                    <td>{String(f.domain ?? "-")}</td>
                    <td>{f.is_rumor ? "루머" : "확인"}</td>
                    <td>{String(f.summary ?? "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">AI 참모 · 모델 설정 (키 쓰기 전용)</h2>
            <button type="button" className="btn" onClick={() => stepMut.mutate()}>
              가상 1봉 진행
            </button>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 12 }}>
            {(data?.copilot_history ?? []).map((msg, idx) => (
              <div
                key={idx}
                style={{
                  padding: "8px 10px",
                  borderRadius: "var(--radius-sm)",
                  background: msg.role === "user" ? "var(--accent-bg)" : "var(--bg-surface)",
                  fontSize: "0.86rem",
                }}
              >
                <strong>{msg.role === "user" ? "질문" : "AI 참모"}:</strong> {msg.text}
              </div>
            ))}
          </div>

          <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
            <input
              aria-label="AI 참모 질문"
              className="input"
              style={{ flex: 1 }}
              placeholder="매크로 상황에 대해 질문해 보세요"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                void runTask(() => api.askCopilot(question));
                setQuestion("");
              }}
            >
              질문
            </button>
          </div>

          <div className="grid-2">
            <select
              aria-label="LLM 제공자"
              className="select"
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            >
              <option value="fallback">내장 규칙 폴백 (키 불필요)</option>
              <option value="gemini">Gemini</option>
              <option value="openai">OpenAI</option>
              <option value="ollama">Ollama (로컬)</option>
            </select>
            <input
              aria-label="모델명"
              className="input"
              placeholder="모델명 (예: gemini-2.5-flash)"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
            />
            <input
              aria-label="엔드포인트 URL"
              className="input"
              placeholder="엔드포인트 URL (선택)"
              value={endpointUrl}
              onChange={(e) => setEndpointUrl(e.target.value)}
            />
            <input
              aria-label="API 키 (저장 전용)"
              type="password"
              autoComplete="off"
              className="input"
              placeholder="API 키 (화면으로 다시 내려보내지 않음)"
              value={llmSecret}
              onChange={(e) => setLlmSecret(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="btn"
            style={{ marginTop: 8 }}
            onClick={() => {
              void runTask(() =>
                api.configureCockpitLlm({
                  provider,
                  model_name: modelName,
                  endpoint_url: endpointUrl,
                  llm_secret: llmSecret,
                }),
              );
              setLlmSecret("");
            }}
          >
            AI 모델 설정 적용
          </button>
        </section>
      </div>
    </div>
  );
}
