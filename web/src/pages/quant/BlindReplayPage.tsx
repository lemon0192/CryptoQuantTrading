import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Lock, Play } from "lucide-react";
import { api } from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { CandleOnlyChart } from "../../components/FinancialCharts";
import { NextStepButton } from "../../components/NextStepButton";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import { blindOutcomeLabel, blindPhaseLabel } from "../../utils/labels";

export function BlindReplayPage() {
  const queryClient = useQueryClient();
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setBanner = useWorkspaceStore((s) => s.setBanner);

  const snapshotsQuery = useQuery({ queryKey: ["catalog", "snapshots"], queryFn: api.getSnapshots });
  const blindQuery = useQuery({ queryKey: ["blind", "session"], queryFn: api.getBlindSession });

  const choices = snapshotsQuery.data?.snapshot_choices ?? [];
  const snapId = selectedSnapshotId || choices[0]?.snapshot_id || "";

  const [initialBars, setInitialBars] = useState(4);
  const [blindMode, setBlindMode] = useState(true);
  const [blindLabel, setBlindLabel] = useState("연습코인-01");

  const [forecastId, setForecastId] = useState("blind_01");
  const [upProb, setUpProb] = useState("0.5");
  const [downProb, setDownProb] = useState("0.3");
  const [flatProb, setFlatProb] = useState("0.2");
  const [invalidation, setInvalidation] = useState("직전 최저가 아래로 내려가면 틀린 것으로 봄");
  const [rationale, setRationale] = useState("초기 가격 흐름 관찰");

  const onError = (err: Error & { detail?: string }) => {
    setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
  };

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["blind"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const startMutation = useMutation({
    mutationFn: api.startBlindSession,
    onSuccess: invalidateAll,
    onError,
  });

  const lockMutation = useMutation({
    mutationFn: api.lockBlindPrediction,
    onSuccess: () => {
      setForecastId((prev) => {
        const m = /(\d+)$/.exec(prev);
        if (!m) return `${prev}_next`;
        const nextNum = String(Number(m[1]) + 1).padStart(m[1].length, "0");
        return prev.replace(/\d+$/, nextNum);
      });
      invalidateAll();
    },
    onError,
  });

  const revealMutation = useMutation({
    mutationFn: api.revealNextBar,
    onSuccess: invalidateAll,
    onError,
  });

  const data = blindQuery.data;
  const masked = data?.masked_display ?? {};
  const score = data?.scorecard ?? {};

  const upVal = Number(upProb) || 0;
  const dnVal = Number(downProb) || 0;
  const flVal = Number(flatProb) || 0;
  const probSum = upVal + dnVal + flVal;
  const probBalanced = Math.abs(probSum - 1) <= 0.015;

  const setProbPreset = (up: string, flat: string, down: string) => {
    setUpProb(up);
    setFlatProb(flat);
    setDownProb(down);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="step-kicker">5단계 · 편견 없이 미래 가격 맞히기 연습</div>
            <h1 className="page-title">⑤ 실전 예측 훈련 (블라인드 리플레이)</h1>
            <p className="panel-subtitle">
              무슨 코인인지, 몇 월 며칠인지 가린 채 지금까지 나온 차트만 보고 다음 봉의 방향을 맞혀 보세요. 내 예상을 먼저 잠가야만 다음 봉이 열립니다.
            </p>
          </div>
          <NextStepButton targetTabIndex={5} label="다음 단계: ⑥ 모의투자 · 안전" snapshotId={snapId} />
        </div>

        {choices.length === 0 ? (
          <EmptyState
            title="훈련할 스냅샷이 없어요"
            description="먼저 ① 데이터 준비 화면에서 과거 시세나 연습용 샘플 데이터를 만들어 주세요."
            action={<NextStepButton targetTabIndex={0} label="① 데이터 준비로 이동" />}
          />
        ) : (
          <div className="panel-soft" style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-end" }}>
            <div className="field" style={{ width: 170 }}>
              <label htmlFor="bl-init-bars">처음 보여줄 캔들 개수</label>
              <input
                id="bl-init-bars"
                type="number"
                className="input num"
                value={initialBars}
                onChange={(e) => setInitialBars(Number(e.target.value))}
              />
            </div>
            <div className="field" style={{ minWidth: 180 }}>
              <label htmlFor="bl-label">가려진 종목 별명</label>
              <input
                id="bl-label"
                className="input"
                value={blindLabel}
                onChange={(e) => setBlindLabel(e.target.value)}
              />
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
              <input
                type="checkbox"
                checked={blindMode}
                onChange={(e) => setBlindMode(e.target.checked)}
              />
              <span>코인 이름·날짜 숨기기 (편견 없이 연습)</span>
            </label>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!snapId || startMutation.isPending}
              onClick={() =>
                startMutation.mutate({
                  snapshot_id: snapId,
                  initial_bars: initialBars,
                  blind_mode: blindMode,
                  blind_label: blindLabel,
                })
              }
            >
              <Play size={15} aria-hidden="true" />
              <span>{data?.started ? "새 훈련 다시 시작" : "블라인드 훈련 시작"}</span>
            </button>
          </div>
        )}
      </section>

      {data?.started && data.chart_frame ? (
        <>
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">지금 할 일</div>
              <div className="kpi-value" style={{ fontSize: "0.96rem" }}>
                {blindPhaseLabel(data.phase)}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">연습 종목 / 마지막 가격</div>
              <div className="kpi-value">
                {String(masked.symbol ?? "-")} · {String(masked.latest_close ?? "-")}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">단기(3봉) / 장기(5봉) 평균가</div>
              <div className="kpi-value">
                {data.sma_fast_text} / {data.sma_slow_text}
              </div>
              <div className="kpi-hint">단기 평균이 장기보다 높으면 최근 상승세</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">맞힌 비율 · 예측 점수</div>
              <div className="kpi-value">
                {String(score.directional_accuracy ?? "기록 전")} · {String(score.brier_score ?? "-")}
              </div>
              <div className="kpi-hint">예측 점수(Brier)는 0에 가까울수록 정확합니다</div>
            </div>
          </div>

          <div className="grid-2-wide">
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <CandleOnlyChart
                frame={data.chart_frame}
                title="미래 가격이 가려진 차트"
                subtitle="오른쪽에서 '예측 잠금'을 누르기 전에는 다음 봉을 절대 볼 수 없어요"
              />

              <section className="panel">
                <div className="panel-header">
                  <h2 className="panel-title">내 예측 채점표 ({data.predictions.length})</h2>
                </div>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>예측 번호</th>
                        <th>실제 결과</th>
                        <th>실제 변동률</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.predictions.length === 0 ? (
                        <tr>
                          <td colSpan={3} className="muted">
                            오른쪽에서 확률을 고르고 '예측 잠금'을 누른 뒤 '1봉 공개'를 누르면 결과가 채점됩니다.
                          </td>
                        </tr>
                      ) : (
                        data.predictions.map((p, idx) => {
                          const outcome = String(p.realized_outcome ?? "PENDING");
                          return (
                            <tr key={idx}>
                              <td className="num cell-nowrap">{String(p.forecast_id ?? "-")}</td>
                              <td className="cell-nowrap">
                                <span
                                  className={`pill ${
                                    outcome === "UP"
                                      ? "pill-bull"
                                      : outcome === "DOWN"
                                        ? "pill-bear"
                                        : "pill-accent"
                                  }`}
                                >
                                  {blindOutcomeLabel(outcome)}
                                </span>
                              </td>
                              <td className="num cell-nowrap">{String(p.realized_return ?? "-")}</td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>

            <section className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="panel-header" style={{ marginBottom: 0 }}>
                <div>
                  <h2 className="panel-title">1) 확률 정하고 잠그기 → 2) 1봉 공개</h2>
                  <p className="panel-subtitle">
                    다음 1봉이 오를지, 비슷할지, 내릴지 합계가 100%(1.00)가 되게 입력해 보세요. 아래 빠른 버튼을 눌러도 됩니다.
                  </p>
                </div>
              </div>

              <div className="seg-group" role="group" aria-label="예측 확률 빠른 선택">
                <button
                  type="button"
                  className="seg-btn"
                  onClick={() => setProbPreset("0.6", "0.2", "0.2")}
                >
                  상승 우세 (60%)
                </button>
                <button
                  type="button"
                  className="seg-btn"
                  onClick={() => setProbPreset("0.34", "0.33", "0.33")}
                >
                  반반 · 중립
                </button>
                <button
                  type="button"
                  className="seg-btn"
                  onClick={() => setProbPreset("0.2", "0.2", "0.6")}
                >
                  하락 우세 (60%)
                </button>
              </div>

              {/* Probability Gauge Bar */}
              <div className="panel-soft">
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem", marginBottom: 6 }}>
                  <span>내 예측 비율 한눈에 보기</span>
                  <span className="num" style={{ color: probBalanced ? "var(--bull)" : "var(--warn)", fontWeight: 700 }}>
                    합계 {probSum.toFixed(2)} ({Math.round(probSum * 100)}%)
                  </span>
                </div>
                <div className="prob-bar" aria-hidden="true">
                  <div style={{ width: `${Math.max(0, upVal * 100)}%`, background: "var(--bull)" }} />
                  <div style={{ width: `${Math.max(0, flVal * 100)}%`, background: "var(--text-muted)" }} />
                  <div style={{ width: `${Math.max(0, dnVal * 100)}%`, background: "var(--bear)" }} />
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.74rem", marginTop: 6, color: "var(--text-muted)" }}>
                  <span>상승 {Math.round(upVal * 100)}%</span>
                  <span>횡보 {Math.round(flVal * 100)}%</span>
                  <span>하락 {Math.round(dnVal * 100)}%</span>
                </div>
              </div>

              <div className="grid-3">
                <div className="field">
                  <label htmlFor="bl-up">상승 확률 (0~1)</label>
                  <input
                    id="bl-up"
                    className="input num"
                    value={upProb}
                    onChange={(e) => setUpProb(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-fl">횡보 확률 (0~1)</label>
                  <input
                    id="bl-fl"
                    className="input num"
                    value={flatProb}
                    onChange={(e) => setFlatProb(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-dn">하락 확률 (0~1)</label>
                  <input
                    id="bl-dn"
                    className="input num"
                    value={downProb}
                    onChange={(e) => setDownProb(e.target.value)}
                  />
                </div>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label htmlFor="bl-fid">예측 ID</label>
                  <input
                    id="bl-fid"
                    className="input num"
                    value={forecastId}
                    onChange={(e) => setForecastId(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-inv">내 예상이 틀렸다고 볼 기준</label>
                  <input
                    id="bl-inv"
                    className="input"
                    value={invalidation}
                    onChange={(e) => setInvalidation(e.target.value)}
                  />
                </div>
              </div>

              <div className="field">
                <label htmlFor="bl-rat">왜 그렇게 예상했나요? (메모)</label>
                <input
                  id="bl-rat"
                  className="input"
                  value={rationale}
                  onChange={(e) => setRationale(e.target.value)}
                />
              </div>

              <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ flex: 1 }}
                  onClick={() =>
                    lockMutation.mutate({
                      forecast_id: forecastId,
                      up_prob: upProb,
                      down_prob: downProb,
                      flat_prob: flatProb,
                      invalidation,
                      rationale,
                    })
                  }
                >
                  <Lock size={15} aria-hidden="true" />
                  <span>예측 잠금</span>
                </button>
                <button
                  type="button"
                  className="btn btn-bull"
                  style={{ flex: 1 }}
                  onClick={() => revealMutation.mutate()}
                >
                  <Eye size={15} aria-hidden="true" />
                  <span>1봉 공개</span>
                </button>
              </div>
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
}
