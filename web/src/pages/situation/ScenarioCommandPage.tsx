import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Compass, FileText, MessageSquare, RotateCcw, Send, Sliders } from "lucide-react";
import { ApiClientError, api } from "../../api/client";
import { directionPillClass } from "../../utils/situationFormat";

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
  const [warPrompt, setWarPrompt] = useState("FOMC가 기준금리를 0.5%p 올리면?");
  const [warError, setWarError] = useState("");
  const [debateError, setDebateError] = useState("");

  useEffect(() => {
    if (data?.brief?.weights) {
      setChartW(data.brief.weights.chart);
      setAnomalyW(data.brief.weights.anomaly);
      setOfficialW(data.brief.weights.official);
      setIntelW(data.brief.weights.intel);
    }
  }, [data?.brief?.weights]);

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

  const warMutation = useMutation({
    mutationFn: api.runWarGame,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setWarError("");
    },
    onError: (err: unknown) => {
      setWarError(err instanceof ApiClientError ? err.detail || err.message : "전쟁 게임 실행에 실패했어요.");
    },
  });

  const debateMutation = useMutation({
    mutationFn: api.runStaffDebate,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setDebateError("");
    },
    onError: (err: unknown) => {
      setDebateError(err instanceof ApiClientError ? err.detail || err.message : "참모 찬반 토론 생성에 실패했어요.");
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
            6개 부서의 상호 검증 결과와 레드팀 폐기 기준선을 3가지 미래 전개 시나리오로 압축하고, 비서실장에게 직접 후속 질문을 지시합니다.
          </p>
        </div>
        <span className="pill pill-brass">{brief.posture_label}</span>
      </div>

      {/* On-Demand Chief of Staff Executive Memo */}
      <section className="panel" style={{ borderLeft: "3px solid var(--brass)" }}>
        <div className="panel-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <FileText size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
            <h2 className="panel-title">비서실장 특별 작전 메모</h2>
          </div>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => memoMutation.mutate()}
            disabled={memoMutation.isPending}
          >
            <span>
              {memoMutation.isPending ? "특별 작전평 작성 중..." : "현재 상황 기준 특별 작전평 작성"}
            </span>
          </button>
        </div>
        {memoError ? (
          <div className="status-banner error" role="alert">
            <span>{memoError}</span>
          </div>
        ) : null}
        <p className="desk-prose" style={{ color: "var(--text-primary)", fontSize: "0.92rem" }}>
          {data.executive_memo ||
            `${brief.vip_summary.essence} ${brief.vip_summary.crosscheck} ${brief.vip_summary.directive}`}
        </p>
      </section>

      {/* 3 Future Scenarios */}
      <section aria-label="미래 3대 시나리오 작전판">
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
          <Compass size={17} style={{ color: "var(--accent)" }} aria-hidden="true" />
          <h2 className="panel-title" style={{ fontSize: "1.02rem" }}>
            미래 전개 3대 시나리오 작전판 ({data.symbol_label} · {data.timeframe_label})
          </h2>
        </div>

        <div className="scenario-grid" data-testid="scenario-cards-grid">
          {brief.scenarios.map((sc) => (
            <article key={sc.code} className={`scenario-card ${sc.stance}`}>
              <div className="desk-card-head">
                <h3 className="desk-dept-title" style={{ margin: 0 }}>
                  {sc.title}
                </h3>
                <span className={`${directionPillClass(sc.stance)} num`}>
                  예상 확률 {sc.probability_pct}%
                </span>
              </div>

              <div className="intel-layer-grid">
                <div className="intel-layer-row">
                  <div className="intel-layer-label">전개 전제 조건</div>
                  <p className="intel-layer-text" style={{ fontSize: "0.85rem" }}>
                    {sc.trigger_condition}
                  </p>
                </div>
                <div className="intel-layer-row">
                  <div className="intel-layer-label">핵심 가격 구간</div>
                  <p className="intel-layer-text num" style={{ fontSize: "0.85rem", fontWeight: 700 }}>
                    {sc.target_zone}
                  </p>
                </div>
                <div className="intel-layer-row">
                  <div className="intel-layer-label">권고 대응 지침</div>
                  <p className="intel-layer-text" style={{ fontSize: "0.85rem" }}>
                    {sc.vip_action}
                  </p>
                </div>
                <div className="intel-layer-row">
                  <div className="intel-layer-label" style={{ color: "var(--bear)" }}>
                    시나리오 폐기 기준선
                  </div>
                  <p className="intel-layer-text" style={{ fontSize: "0.84rem" }}>
                    {sc.invalidation_line}
                  </p>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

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
                disabled={askMutation.isPending}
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

      {/* Phase 16: War Game Simulator & 2-Round Staff Debate */}
      <div className="grid-2-asymmetric">
        <section className="panel" aria-label="전쟁 게임 가정 시뮬레이터" data-testid="wargame-panel">
          <div className="panel-header">
            <h2 className="panel-title">전쟁 게임 · 가정 시뮬레이터</h2>
            <span className="pill pill-warn">실제 브리핑과 분리</span>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {[
              "FOMC가 기준금리를 0.5%p 올리면?",
              "원/달러 1,450원 돌파 및 외국인 순매도",
              "대형주 유상증자 희석 공시 발생",
            ].map((preset) => (
              <button key={preset} type="button" className="btn btn-sm" onClick={() => setWarPrompt(preset)}>
                {preset}
              </button>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input
              type="text"
              className="input"
              aria-label="가정 시나리오 입력"
              value={warPrompt}
              onChange={(e) => setWarPrompt(e.target.value)}
              style={{ flex: 1 }}
            />
            <button
              type="button"
              className="btn btn-sm btn-primary"
              data-testid="run-wargame-btn"
              onClick={() => warMutation.mutate(warPrompt)}
              disabled={warMutation.isPending}
            >
              <span>{warMutation.isPending ? "계산 중..." : "가정 시뮬레이션"}</span>
            </button>
          </div>
          {warError ? <div className="status-banner error" role="alert">{warError}</div> : null}
          {data.last_war_game ? (
            <div className="evidence-trace-item" data-testid="wargame-result">
              <div style={{ fontWeight: 700, color: "var(--brass)", marginBottom: 4 }}>
                {data.last_war_game.isolation_notice}
              </div>
              <div style={{ fontWeight: 700, marginBottom: 4 }}>
                예상 태세: {data.last_war_game.simulated_posture_label} (상승 {data.last_war_game.simulated_up_pct}% · 횡보 {data.last_war_game.simulated_flat_pct}% · 하락 {data.last_war_game.simulated_down_pct}%)
              </div>
              <ul style={{ margin: "4px 0", paddingLeft: 18, fontSize: "0.82rem" }}>
                {data.last_war_game.desk_impacts.map((imp, idx) => <li key={idx}>{imp}</li>)}
              </ul>
              <div className="secondary">{data.last_war_game.recommended_contingency}</div>
            </div>
          ) : null}
        </section>

        <section className="panel" aria-label="참모 찬반 토론 회의록" data-testid="staff-debate-panel">
          <div className="panel-header">
            <h2 className="panel-title">참모 찬반 토론 회의록 (2라운드)</h2>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              data-testid="run-debate-btn"
              onClick={() => debateMutation.mutate()}
              disabled={debateMutation.isPending}
            >
              <span>{debateMutation.isPending ? "토론 진행 중..." : "찬반 토론 소집"}</span>
            </button>
          </div>
          {debateError ? <div className="status-banner error" role="alert">{debateError}</div> : null}
          {data.last_debate ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }} data-testid="debate-transcript">
              <div style={{ fontWeight: 700, color: "var(--accent)" }}>
                {data.last_debate.verdict_headline} ({data.last_debate.mode === "ai" ? "AI 심층" : "규칙 기반"})
              </div>
              {data.last_debate.turns.map((turn, idx) => (
                <div key={idx} className="evidence-trace-item">
                  <div style={{ fontWeight: 700, fontSize: "0.82rem" }}>
                    [{turn.round_no}라운드] {turn.speaker}
                  </div>
                  <div className="secondary">{turn.argument}</div>
                </div>
              ))}
              <div className="secondary">권고 지침: {data.last_debate.action_guideline}</div>
            </div>
          ) : (
            <p className="field-hint" style={{ margin: 0 }}>
              강세 참모와 레드팀의 2라운드 공방이 필요할 때만 버튼을 눌러 실행합니다.
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
