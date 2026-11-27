import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Send, ShieldAlert, Sliders, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import { useTaskRunner } from "../../api/ws";
import { CandleOnlyChart } from "../../components/FinancialCharts";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { dataOriginFriendly, domainLabel } from "../../utils/labels";

const SAMPLE_QUESTIONS = [
  "지금 시장 분위기는 매수 쪽인가요, 조심해야 하나요?",
  "최근 금리와 뉴스 중 가장 주의할 위험 요인은 뭔가요?",
];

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

  const [rightTab, setRightTab] = useState<"copilot" | "weights" | "model">("copilot");

  const [wLiquidity, setWLiquidity] = useState(weights.liquidity ?? 40);
  const [wDiplomacy, setWDiplomacy] = useState(weights.diplomacy ?? 35);
  const [wNews, setWNews] = useState(weights.news ?? 15);
  const [wMarket, setWMarket] = useState(weights.market ?? 10);

  useEffect(() => {
    if (weights.liquidity !== undefined) {
      setWLiquidity(weights.liquidity);
      setWDiplomacy(weights.diplomacy ?? 25);
      setWNews(weights.news ?? 25);
      setWMarket(weights.market ?? 25);
    }
  }, [weights.liquidity, weights.diplomacy, weights.news, weights.market]);

  const onError = (err: Error & { detail?: string }) => {
    setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
  };
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["cockpit"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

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
  const weightMut = useMutation({
    mutationFn: api.setCockpitWeights,
    onSuccess: invalidate,
    onError,
  });
  const applyWeightMut = useMutation({
    mutationFn: api.applyCockpitWeight,
    onSuccess: invalidate,
    onError,
  });

  const weightTotal = wLiquidity + wDiplomacy + wNews + wMarket;
  const providerName = String(llm.provider ?? "fallback");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Header & KPIs */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="step-kicker">거시 경제 · 뉴스 · AI 참모 종합 상황실</div>
            <h1 className="page-title">매크로 콕핏 · 통합 상황실</h1>
            <p className="panel-subtitle">
              차트 가격만 보지 않고 금리·국제 뉴스·시장 흐름을 함께 모아, 지금이 적극적으로 투자할 때인지 조심할 때인지 AI 참모에게 물어볼 수 있어요.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <select
              aria-label="콕핏 종목"
              className="select input-auto num"
              value={String(summary.symbol ?? "BTCUSDT")}
              onChange={(e) =>
                ctxMut.mutate({ sym: e.target.value, tf: String(summary.timeframe ?? "1h") })
              }
            >
              <option value="BTCUSDT">BTCUSDT (비트코인)</option>
              <option value="ETHUSDT">ETHUSDT (이더리움)</option>
              <option value="SOLUSDT">SOLUSDT (솔라나)</option>
            </select>
            <select
              aria-label="콕핏 시간봉"
              className="select input-auto num"
              value={String(summary.timeframe ?? "1h")}
              onChange={(e) =>
                ctxMut.mutate({ sym: String(summary.symbol ?? "BTCUSDT"), tf: e.target.value })
              }
            >
              <option value="1h">1시간봉</option>
              <option value="4h">4시간봉</option>
              <option value="1d">일봉</option>
            </select>
            <button
              type="button"
              className="btn"
              onClick={() => void runTask(api.refreshCockpitFeeds)}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>최신 경제·뉴스 불러오기</span>
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => void runTask(api.fetchCockpitCandles)}
            >
              <span>차트 가격 새로고침</span>
            </button>
            <button
              type="button"
              className={`btn ${summary.emergency_stop_active ? "btn-bull" : "btn-danger"}`}
              onClick={() => emergencyMut.mutate()}
            >
              <ShieldAlert size={14} aria-hidden="true" />
              <span>{summary.emergency_stop_active ? "비상 정지 해제" : "모의 매매 비상 정지"}</span>
            </button>
          </div>
        </div>

        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">참고 가격 ({dataOriginFriendly(summary.data_origin_label)})</div>
            <div className="kpi-value">
              {String(summary.latest_price ?? "-")} ({String(summary.price_change_pct ?? "-")})
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">AI 종합 시장 판단</div>
            <div className="kpi-value" style={{ fontSize: "1.02rem" }}>
              {String(verdict.regime_label ?? verdict.stance_label ?? verdict.stance ?? "-")}
            </div>
            <div className="kpi-hint">
              추천 투자 비율{" "}
              {String(verdict.target_weight_pct ?? verdict.recommended_weight_pct ?? "-")}%
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">중요도 비율 (유동/외교/뉴스/시장)</div>
            <div className="kpi-value">
              {weights.liquidity ?? 25}/{weights.diplomacy ?? 25}/{weights.news ?? 25}/
              {weights.market ?? 25}
            </div>
            <div className="kpi-hint">
              {summary.auto_weight_mode ? "AI 자동 비중 조절 중" : "내가 정한 비율"}
            </div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">사용 중인 AI 엔진</div>
            <div className="kpi-value" style={{ fontSize: "0.98rem" }}>
              {providerName === "fallback"
                ? "내장 기본 규칙 (키 불필요)"
                : `${providerName} (${llm.has_key ? String(llm.masked_key) : "키 없음"})`}
            </div>
          </div>
        </div>
      </section>

      {data?.chart_frame ? (
        <CandleOnlyChart
          frame={data.chart_frame}
          title="상황실 참고 가격 차트"
          subtitle="위에서 고른 코인과 시간 단위의 최근 가격 움직임입니다"
          height={260}
        />
      ) : null}

      <div className="grid-2-wide">
        {/* Left: Intel Feed (Wrapped text, clean filters) */}
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">시장 소식·메모 ({data?.feed_rows.length ?? 0})</h2>
              <p className="panel-subtitle">
                중요한 뉴스나 메모를 직접 적으면 AI 종합 판단에 바로 반영됩니다. '미확인 소문'에 체크하면 안전을 위해 보수적으로 거릅니다.
              </p>
            </div>
            <select
              aria-label="피드 필터"
              className="select input-auto"
              value={data?.feed_filter ?? "all"}
              onChange={(e) => filterMut.mutate(e.target.value)}
            >
              <option value="all">전체 소식 보기</option>
              <option value="rumor">미확인 소문만 보기</option>
              <option value="liquidity">금리 · 유동성</option>
              <option value="diplomacy">외교 · 국제 정세</option>
              <option value="news">뉴스 · 공시</option>
            </select>
          </div>

          <div className="panel-soft" style={{ marginBottom: 12, display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <input
                aria-label="첩보 요약"
                className="input"
                style={{ flex: 1, minWidth: 200 }}
                placeholder="새 경제 뉴스나 시장 메모를 한 줄로 적어보세요"
                value={intelText}
                onChange={(e) => setIntelText(e.target.value)}
              />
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
                소식 등록
              </button>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <select
                aria-label="첩보 분야"
                className="select input-auto"
                value={intelDomain}
                onChange={(e) => setIntelDomain(e.target.value)}
              >
                <option value="news">뉴스 · 공시</option>
                <option value="liquidity">금리 · 유동성</option>
                <option value="diplomacy">외교 · 정세</option>
                <option value="market">시장 흐름</option>
              </select>
              <select
                aria-label="첩보 방향"
                className="select input-auto"
                value={intelDir}
                onChange={(e) => setIntelDir(e.target.value)}
              >
                <option value="bullish">호재 (가격 상승 요인)</option>
                <option value="neutral">중립 (영향 보통)</option>
                <option value="bearish">악재 (가격 하락 요인)</option>
              </select>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.84rem" }}>
                <input
                  type="checkbox"
                  checked={intelRumor}
                  onChange={(e) => setIntelRumor(e.target.checked)}
                />
                <span>미확인 소문으로 표시</span>
              </label>
            </div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>분야</th>
                  <th>신뢰 구분</th>
                  <th>내용</th>
                </tr>
              </thead>
              <tbody>
                {(data?.feed_rows ?? []).map((f, idx) => (
                  <tr key={idx}>
                    <td className="cell-nowrap">{domainLabel(String(f.domain ?? ""))}</td>
                    <td className="cell-nowrap">
                      <span className={`pill ${f.is_rumor ? "pill-warn" : "pill-bull"}`}>
                        {f.is_rumor ? "미확인 소문" : "확인된 정보"}
                      </span>
                    </td>
                    <td className="cell-wrap">{String(f.summary ?? "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* Right: Clean Tabbed Assistant (Copilot | Weights | Model Settings) */}
        <section className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="panel-header" style={{ marginBottom: 0 }}>
            <div className="seg-group" role="tablist" aria-label="상황실 도구 전환">
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "copilot"}
                className={`seg-btn ${rightTab === "copilot" ? "active" : ""}`}
                onClick={() => setRightTab("copilot")}
              >
                <Sparkles size={13} style={{ marginRight: 4, verticalAlign: "middle" }} aria-hidden="true" />
                AI 참모 대화
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "weights"}
                className={`seg-btn ${rightTab === "weights" ? "active" : ""}`}
                onClick={() => setRightTab("weights")}
              >
                <Sliders size={13} style={{ marginRight: 4, verticalAlign: "middle" }} aria-hidden="true" />
                중요도 · 비중
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={rightTab === "model"}
                className={`seg-btn ${rightTab === "model" ? "active" : ""}`}
                onClick={() => setRightTab("model")}
              >
                AI 모델 설정
              </button>
            </div>

            <button
              type="button"
              className="btn btn-sm"
              onClick={() => stepMut.mutate()}
              title="모의 지갑에서 다음 1개 봉을 가상으로 진행해 봅니다"
            >
              모의 1봉 진행
            </button>
          </div>

          {rightTab === "copilot" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {SAMPLE_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setQuestion(q)}
                  >
                    예시 질문: {q}
                  </button>
                ))}
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 8, maxHeight: 320, overflowY: "auto" }}>
                {(data?.copilot_history ?? []).length === 0 ? (
                  <div className="panel-soft secondary" style={{ fontSize: "0.84rem" }}>
                    궁금한 점을 입력하거나 위 예시 질문을 눌러 AI 참모에게 현재 시장 분위기를 물어보세요.
                  </div>
                ) : (
                  (data?.copilot_history ?? []).map((msg, idx) => (
                    <div
                      key={idx}
                      style={{
                        padding: "10px 12px",
                        borderRadius: "var(--radius-sm)",
                        background: msg.role === "user" ? "var(--accent-bg)" : "var(--bg-surface)",
                        border: "1px solid var(--border-subtle)",
                        fontSize: "0.86rem",
                        lineHeight: 1.55,
                      }}
                    >
                      <strong>{msg.role === "user" ? "내 질문" : "AI 참모"}:</strong> {msg.text}
                    </div>
                  ))
                )}
              </div>

              <div style={{ display: "flex", gap: 8 }}>
                <input
                  aria-label="AI 참모 질문"
                  className="input"
                  style={{ flex: 1 }}
                  placeholder="예: 지금 유동성이나 뉴스 분위기가 어떤가요?"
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
                  <Send size={14} aria-hidden="true" />
                  <span>질문</span>
                </button>
              </div>
            </div>
          ) : null}

          {rightTab === "weights" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="panel-soft">
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                  <strong>4가지 정보 분야 중요도(%) 정하기</strong>
                  <span className="num" style={{ color: weightTotal === 100 ? "var(--bull)" : "var(--warn)" }}>
                    합계 {weightTotal}%
                  </span>
                </div>
                <p className="field-hint" style={{ margin: "0 0 10px" }}>
                  금리, 국제 정세, 뉴스, 시장 흐름 중 어떤 소식을 더 크게 반영할지 합계 100%로 맞춥니다.
                </p>
                <div className="grid-2">
                  <div className="field">
                    <label htmlFor="cw-liq">금리 · 유동성 (%)</label>
                    <input
                      id="cw-liq"
                      type="number"
                      className="input num"
                      value={wLiquidity}
                      onChange={(e) => setWLiquidity(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="cw-dip">외교 · 국제 정세 (%)</label>
                    <input
                      id="cw-dip"
                      type="number"
                      className="input num"
                      value={wDiplomacy}
                      onChange={(e) => setWDiplomacy(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="cw-news">뉴스 · 공시 (%)</label>
                    <input
                      id="cw-news"
                      type="number"
                      className="input num"
                      value={wNews}
                      onChange={(e) => setWNews(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="cw-mkt">시장 흐름 (%)</label>
                    <input
                      id="cw-mkt"
                      type="number"
                      className="input num"
                      value={wMarket}
                      onChange={(e) => setWMarket(Number(e.target.value))}
                    />
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() =>
                      weightMut.mutate({
                        liquidity: wLiquidity,
                        diplomacy: wDiplomacy,
                        news: wNews,
                        market: wMarket,
                      })
                    }
                  >
                    중요도 저장
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() =>
                      void runTask(() => api.setCockpitAutoWeight(!summary.auto_weight_mode))
                    }
                  >
                    {summary.auto_weight_mode ? "내가 직접 비율 정하기" : "AI에게 비율 자동 맡기기"}
                  </button>
                </div>
              </div>

              <div
                className="panel-soft"
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <div style={{ fontWeight: 700, fontSize: "0.88rem" }}>
                    AI 추천 투자 비율:{" "}
                    {String(verdict.target_weight_pct ?? verdict.recommended_weight_pct ?? "-")}%
                  </div>
                  <div className="field-hint">
                    최신 소식으로 판단을 다시 계산하거나, 추천 비율을 모의 지갑에 바로 적용합니다.
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void runTask(api.recomputeCockpitVerdict)}
                  >
                    시장 판단 다시 계산
                  </button>
                  <button
                    type="button"
                    className="btn btn-bull btn-sm"
                    onClick={() => applyWeightMut.mutate()}
                  >
                    추천 비율 적용
                  </button>
                </div>
              </div>
            </div>
          ) : null}

          {rightTab === "model" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <p className="panel-subtitle" style={{ margin: 0 }}>
                별도 설정 없이도 내장 기본 규칙 AI가 무료로 작동합니다. 외부 AI(Gemini, OpenAI 등)를 연결하고 싶을 때만 아래에 입력하세요. API 키는 이 PC에만 안전하게 저장되며 화면에 다시 표시되지 않습니다.
              </p>
              <div className="grid-2">
                <div className="field">
                  <label htmlFor="llm-provider">AI 제공자</label>
                  <select
                    id="llm-provider"
                    aria-label="LLM 제공자"
                    className="select"
                    value={provider}
                    onChange={(e) => setProvider(e.target.value)}
                  >
                    <option value="fallback">내장 기본 규칙 (API 키 불필요)</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="openai">OpenAI</option>
                    <option value="ollama">Ollama (내 PC 로컬 모델)</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="llm-model">모델 이름</label>
                  <input
                    id="llm-model"
                    aria-label="모델명"
                    className="input"
                    placeholder="예: gemini-2.5-flash"
                    value={modelName}
                    onChange={(e) => setModelName(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="llm-endpoint">연결 주소 (로컬 모델용 · 선택)</label>
                  <input
                    id="llm-endpoint"
                    aria-label="엔드포인트 URL"
                    className="input"
                    placeholder="기본 제공자는 비워 두세요"
                    value={endpointUrl}
                    onChange={(e) => setEndpointUrl(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="llm-secret">API 키 (저장 전용)</label>
                  <input
                    id="llm-secret"
                    aria-label="API 키 (저장 전용)"
                    type="password"
                    autoComplete="off"
                    className="input"
                    placeholder="저장 후 화면에 다시 표시되지 않음"
                    value={llmSecret}
                    onChange={(e) => setLlmSecret(e.target.value)}
                  />
                </div>
              </div>
              <button
                type="button"
                className="btn btn-primary"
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
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
