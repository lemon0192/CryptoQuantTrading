import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Compass, FileText, MessageSquare, RotateCcw, Send, Sliders } from "lucide-react";
import { ApiClientError, api } from "../api/client";
import { MarketExerciseDesk } from "../components/MarketExerciseDesk";
import { directionPillClass } from "../utils/situationFormat";

const PRESET_QUESTIONS = [
  "현재 공직자 발언 속뜻과 차트 거래량 흔적이 서로 일치하나요?",
  "지금 우세한 시나리오가 틀렸다고 즉시 판단해야 할 가격 기준선은 어디인가요?",
  "격리된 3급 미확인 루머가 실제 위험으로 번지려면 어떤 신호를 확인해야 하나요?",
];

export function ScenarioCommandPage() {
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });

  const [chartW, setChartW] = useState(25);
  const [anomalyW, setAnomalyW] = useState(25);
  const [officialW, setOfficialW] = useState(30);
  const [intelW, setIntelW] = useState(20);
  const [weightError, setWeightError] = useState("");

  const [question, setQuestion] = useState("");
  const [askError, setAskError] = useState("");
  const [memoError, setMemoError] = useState("");
  const [selectedScenarioCode, setSelectedScenarioCode] = useState("");

  useEffect(() => {
    if (data?.brief?.weights) {
      setChartW(data.brief.weights.chart);
      setAnomalyW(data.brief.weights.anomaly);
      setOfficialW(data.brief.weights.official);
      setIntelW(data.brief.weights.intel);
    }
  }, [data?.brief?.weights]);

  useEffect(() => {
    const scenarios = data?.brief?.scenarios ?? [];
    if (scenarios.length > 0 && !scenarios.some((scenario) => scenario.code === selectedScenarioCode)) {
      setSelectedScenarioCode(
        [...scenarios].sort((a, b) => b.probability_pct - a.probability_pct)[0]?.code ?? "",
      );
    }
  }, [data?.brief?.scenarios, selectedScenarioCode]);

  const weightsMutation = useMutation({
    mutationFn: api.setSituationWeights,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setWeightError("");
    },
    onError: (err: unknown) => {
      if (err instanceof ApiClientError) {
        setWeightError(err.detail || err.message);
      } else {
        setWeightError("네 부서의 반영 비중 합계가 100%가 되도록 맞춰 주세요.");
      }
    },
  });

  const askMutation = useMutation({
    mutationFn: api.askSituationStaff,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setQuestion("");
      setAskError("");
    },
    onError: (err: unknown) => {
      if (err instanceof ApiClientError) {
        setAskError(err.detail || err.message);
      } else {
        setAskError("AI 요청을 완료하지 못했어요. 작성하신 질문은 그대로 두었으니 다시 시도해 주세요.");
      }
    },
  });

  const memoMutation = useMutation({
    mutationFn: api.generateSituationMemo,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setMemoError("");
    },
    onError: (err: unknown) => {
      if (err instanceof ApiClientError) {
        setMemoError(err.detail || err.message);
      } else {
        setMemoError("특별 작전평 요청을 완료하지 못했어요. 잠시 후 다시 시도해 주세요.");
      }
    },
  });

  if (isLoading && !data) {
    return (
      <div className="panel">
        <p className="desk-prose">비서실장실 미래 시나리오 작전판과 참모 문답 기록을 불러오고 있어요.</p>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="status-banner error">
        <strong>비서실장실 작전판을 불러오지 못했어요. 다시 시도해 주세요.</strong>
      </div>
    );
  }

  const { brief } = data;
  const hasPrice = data.data_origin !== "UNAVAILABLE";
  const scenarioProbabilityTotal = brief.scenarios.reduce((sum, scenario) => sum + scenario.probability_pct, 0);
  const totalWeight = chartW + anomalyW + officialW + intelW;

  const handleApplyWeights = () => {
    if (totalWeight !== 100) {
      setWeightError(`현재 합계가 ${totalWeight}%예요. 네 부서 비중의 합이 정확히 100%가 되도록 조절해 주세요.`);
      return;
    }
    setWeightError("");
    weightsMutation.mutate({
      chart: chartW,
      anomaly: anomalyW,
      official: officialW,
      intel: intelW,
    });
  };

  const handleResetWeights = () => {
    setChartW(25);
    setAnomalyW(25);
    setOfficialW(30);
    setIntelW(20);
    setWeightError("");
    weightsMutation.mutate({ chart: 25, anomaly: 25, official: 30, intel: 20 });
  };

  const handleAskSubmit = (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!hasPrice) return;
    if (!question.trim()) {
      setAskError("참모단에게 물어볼 질문을 입력해 주세요.");
      return;
    }
    setAskError("");
    askMutation.mutate(question);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">비서실장실 · 미래 3대 시나리오 작전판 및 참모 문답</h1>
          <p className="page-desc">
            세 가지 전개 가능성과 판단 기준을 확인하고 참모단에 후속 질문을 할 수 있어요.
          </p>
        </div>
        <span className="pill pill-brass">{brief.posture_label}</span>
      </div>

      {/* On-Demand Chief of Staff Executive Memo */}
      <details className="panel" style={{ border: "2px solid var(--brass)" }}>
        <summary className="panel-header" style={{ cursor: "pointer" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <FileText size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
            <h2 className="panel-title">비서실장 특별 작전 메모</h2>
          </div>
          <span className="field-hint">필요할 때 펼쳐 보기</span>
        </summary>
        <div style={{ padding: "0 14px 14px" }}>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => memoMutation.mutate()}
            disabled={!hasPrice || memoMutation.isPending}
          >
            <span>
              {memoMutation.isPending ? "특별 작전평 작성 중..." : "현재 상황 기준 특별 작전평 작성"}
            </span>
          </button>
        {memoError ? (
          <div className="status-banner error" role="alert">
            <span>{memoError}</span>
          </div>
        ) : null}
        <p className="desk-prose" style={{ color: "var(--text-primary)", fontSize: "0.92rem" }}>
          {(hasPrice && data.executive_memo) ||
            `${brief.vip_summary.essence} ${brief.vip_summary.crosscheck} ${brief.vip_summary.directive}`}
        </p>
        </div>
      </details>

      {/* 3 Future Scenarios */}
      <section aria-label="미래 3대 시나리오 작전판">
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
          <Compass size={17} style={{ color: "var(--accent)" }} aria-hidden="true" />
          <h2 className="panel-title" style={{ fontSize: "1.02rem" }}>
            미래 전개 3대 시나리오 작전판 ({data.symbol_label} · {data.timeframe_label})
          </h2>
        </div>

        {hasPrice ? <>
          <div className="scenario-probability" role="group" aria-label="시나리오 예상 확률 분포">
            <div className="scenario-probability-head">
              <strong>세 가지 전개의 예상 확률</strong>
              <span>합계 {scenarioProbabilityTotal}%</span>
            </div>
            <div
              className="scenario-probability-track"
              role="img"
              aria-label={brief.scenarios.map((scenario) => `${scenario.title} ${scenario.probability_pct}%`).join(", ")}
            >
              {brief.scenarios.map((scenario) => (
                <span
                  key={scenario.code}
                  className={`scenario-probability-segment ${scenario.stance}`}
                  style={{ width: `${scenarioProbabilityTotal > 0 ? scenario.probability_pct / scenarioProbabilityTotal * 100 : 0}%` }}
                  aria-hidden="true"
                />
              ))}
            </div>
            <ul className="scenario-probability-legend">
              {brief.scenarios.map((scenario) => (
                <li key={scenario.code}>
                  <span className={`scenario-probability-dot ${scenario.stance}`} aria-hidden="true" />
                  <span className="scenario-probability-name" title={scenario.title}>
                    {scenario.stance === "bullish" ? "상승" : scenario.stance === "bearish" ? "하락" : "횡보"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <div className="scenario-choice-grid" role="group" aria-label="상세 내용을 볼 시나리오 선택" data-testid="scenario-cards-grid">
            {brief.scenarios.map((sc) => (
              <button
                key={sc.code}
                type="button"
                className={`scenario-choice ${sc.stance}${selectedScenarioCode === sc.code ? " selected" : ""}`}
                aria-pressed={selectedScenarioCode === sc.code}
                onClick={() => setSelectedScenarioCode(sc.code)}
              >
                <span className={`scenario-choice-icon ${sc.stance}`} aria-hidden="true">
                  {sc.stance === "bullish" ? "↗" : sc.stance === "bearish" ? "↘" : "↔"}
                </span>
                <span className="scenario-choice-copy">
                  <span className="scenario-choice-title">{sc.title}</span>
                  <span className="scenario-choice-hint">
                    {sc.stance === "bullish" ? "상승" : sc.stance === "bearish" ? "하락" : "횡보"} 가능성
                  </span>
                </span>
                <strong className="scenario-choice-probability num">{sc.probability_pct}%</strong>
              </button>
            ))}
          </div>
          {brief.scenarios.filter((sc) => sc.code === selectedScenarioCode).map((sc) => (
            <article key={sc.code} className={`scenario-detail-card ${sc.stance}`} aria-live="polite">
              <div className="scenario-detail-head">
                <div>
                  <span className="field-hint">선택한 전개</span>
                  <h3 className="panel-title">{sc.stance === "bullish" ? "상승 전개" : sc.stance === "bearish" ? "하락 전개" : "횡보 전개"} 대응 세부</h3>
                </div>
                <span className={directionPillClass(sc.stance)}>
                  {sc.stance === "bullish" ? "상승 시" : sc.stance === "bearish" ? "하락 시" : "횡보 시"} 대응
                </span>
              </div>
              <div className="scenario-detail-grid">
                <div className="scenario-detail-item"><span>이 전개가 이어질 조건</span><p>{sc.trigger_condition}</p></div>
                <div className="scenario-detail-item"><span>살펴볼 가격 구간</span><p className="num">{sc.target_zone}</p></div>
                <div className="scenario-detail-item"><span>권고 대응</span><p>{sc.vip_action}</p></div>
                <div className="scenario-detail-item invalidation"><span>판단을 거둘 기준</span><p>{sc.invalidation_line}</p></div>
              </div>
            </article>
          ))}
        </> : <p className="desk-prose" role="status">일간 시세를 받으면 시나리오와 참모 문답을 이용할 수 있어요.</p>}
      </section>

      <MarketExerciseDesk symbol={data.symbol} timeframe={data.timeframe}
        instrumentLabel={data.supported_symbols?.find((row) => row.value === data.symbol)?.label ?? data.symbol} />

      <div className="grid-2-asymmetric">
        {/* Left: 4-Desk Briefing Weights */}
        <section className="panel" aria-label="4대 본부 브리핑 반영 비중 조절">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Sliders size={16} style={{ color: "var(--accent)" }} aria-hidden="true" />
              <h2 className="panel-title">본부별 브리핑 반영 비중</h2>
            </div>
            <span className={`pill num ${totalWeight === 100 ? "pill-bull" : "pill-warn"}`}>
              합계 {totalWeight}%
            </span>
          </div>

          <p className="field-hint" style={{ margin: 0 }}>
            시장 성격에 따라 차트 추세와 공직자 발언 중 어디에 더 무게를 둘지 조정하면 경계 태세와 시나리오 확률이 즉시 다시 계산됩니다.
          </p>

          <div className="field">
            <label htmlFor="weight-chart" className="num">
              제1본부 · 차트 보조지표 감시 ({chartW}%)
            </label>
            <input
              id="weight-chart"
              type="range"
              min={0}
              max={100}
              step={5}
              value={chartW}
              onChange={(e) => setChartW(Number(e.target.value))}
            />
          </div>

          <div className="field">
            <label htmlFor="weight-anomaly" className="num">
              제2본부 · 이상 매매 · 거래량 추적 ({anomalyW}%)
            </label>
            <input
              id="weight-anomaly"
              type="range"
              min={0}
              max={100}
              step={5}
              value={anomalyW}
              onChange={(e) => setAnomalyW(Number(e.target.value))}
            />
          </div>

          <div className="field">
            <label htmlFor="weight-official" className="num">
              제3본부 · 고위 공직자 발언 해독 ({officialW}%)
            </label>
            <input
              id="weight-official"
              type="range"
              min={0}
              max={100}
              step={5}
              value={officialW}
              onChange={(e) => setOfficialW(Number(e.target.value))}
            />
          </div>

          <div className="field">
            <label htmlFor="weight-intel" className="num">
              제4본부 · 글로벌 뉴스 · 검증 첩보 ({intelW}%)
            </label>
            <input
              id="weight-intel"
              type="range"
              min={0}
              max={100}
              step={5}
              value={intelW}
              onChange={(e) => setIntelW(Number(e.target.value))}
            />
          </div>

          {weightError ? (
            <div className="status-banner error" role="alert">
              <span>{weightError}</span>
            </div>
          ) : null}

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleApplyWeights}
              disabled={weightsMutation.isPending}
            >
              <span>{weightsMutation.isPending ? "적용 중..." : "반영 비중 적용"}</span>
            </button>
            <button
              type="button"
              className="btn"
              onClick={handleResetWeights}
              disabled={weightsMutation.isPending}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>기본 비중 복원</span>
            </button>
          </div>
        </section>

        {/* Right: Chief-of-Staff Direct Q&A Intercom */}
        <section className="panel" aria-label="참모단 직통 문답창">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <MessageSquare size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
              <h2 className="panel-title">참모단 직통 문답창 (비서실장 종합 보고)</h2>
            </div>
            <span className="pill pill-muted">6개 부서 근거 통합 답변</span>
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {PRESET_QUESTIONS.map((pq) => (
              <button
                key={pq}
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setQuestion(pq);
                  setAskError("");
                }}
              >
                {pq}
              </button>
            ))}
          </div>

          <div className="intercom-log" data-testid="staff-qa-log">
            {data.qa_messages.map((msg) => (
              <div key={msg.id} className={`intercom-msg ${msg.role}`}>
                <div className="intercom-msg-meta">
                  <span>
                    {msg.role === "user" ? "최고 결정권자 질문" : "상황실 비서실장 보고"}
                  </span>
                  <span className="num">
                    {msg.symbol} · {msg.timeframe} · {msg.created_at}
                  </span>
                </div>
                <div>{msg.content}</div>
              </div>
            ))}
          </div>

          <form onSubmit={handleAskSubmit} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div className="field">
              <label htmlFor="vip-question-input">참모단에게 내릴 질문 *</label>
              <textarea
                id="vip-question-input"
                className="textarea"
                rows={2}
                placeholder="궁금한 시장 변수나 특정 발언의 파급력, 방어 기준선을 자유롭게 물어보세요."
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
              />
            </div>

            {askError ? (
              <div className="status-banner error" role="alert">
                <span>{askError}</span>
              </div>
            ) : null}

            <div style={{ display: "flex", justifyContent: "flex-end" }}>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={!hasPrice || askMutation.isPending}
              >
                <Send size={15} aria-hidden="true" />
                <span>
                  {askMutation.isPending ? "6개 본부 교차 보고 작성 중..." : "참모단에게 질문하기"}
                </span>
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
