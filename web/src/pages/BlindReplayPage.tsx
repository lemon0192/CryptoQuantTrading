import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { CandleOnlyChart } from "../components/FinancialCharts";
import { NextStepButton } from "../components/NextStepButton";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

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
  const [blindLabel, setBlindLabel] = useState("BLIND-ASSET-01");

  const [forecastId, setForecastId] = useState("blind_01");
  const [upProb, setUpProb] = useState("0.5");
  const [downProb, setDownProb] = useState("0.3");
  const [flatProb, setFlatProb] = useState("0.2");
  const [invalidation, setInvalidation] = useState("직전 저점 이탈 시 무효");
  const [rationale, setRationale] = useState("초기 추세 관찰");

  const onError = (err: Error & { detail?: string }) => {
    setBanner({ kind: "error", message: err.message, detail: err.detail ?? "" });
  };

  const startMutation = useMutation({
    mutationFn: api.startBlindSession,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["blind"] }),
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
      void queryClient.invalidateQueries({ queryKey: ["blind"] });
    },
    onError,
  });

  const revealMutation = useMutation({
    mutationFn: api.revealNextBar,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["blind"] }),
    onError,
  });

  const data = blindQuery.data;
  const masked = data?.masked_display ?? {};
  const score = data?.scorecard ?? {};

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">⑤ 블라인드 리플레이 훈련</h1>
            <p className="panel-subtitle">
              미래 가격과 종목명을 가린 상태로 예측을 먼저 잠근 뒤 1봉씩 공개해 실력을 채점합니다.
            </p>
          </div>
          <NextStepButton targetTabIndex={5} label="다음 단계: ⑥ 모의투자 · 안전" snapshotId={snapId} />
        </div>

        {choices.length === 0 ? (
          <EmptyState
            title="훈련할 스냅샷이 없어요"
            description="먼저 ① 데이터 탭에서 시세 스냅샷이나 샘플 데이터를 만들어 주세요."
            action={<NextStepButton targetTabIndex={0} label="① 데이터 탭으로 이동" />}
          />
        ) : (
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
            <div className="field">
              <label htmlFor="bl-init-bars">초기 공개 봉 수</label>
              <input
                id="bl-init-bars"
                type="number"
                className="input num"
                style={{ width: 110 }}
                value={initialBars}
                onChange={(e) => setInitialBars(Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="bl-label">블라인드 가명</label>
              <input
                id="bl-label"
                className="input num"
                value={blindLabel}
                onChange={(e) => setBlindLabel(e.target.value)}
              />
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6 }}>
              <input
                type="checkbox"
                checked={blindMode}
                onChange={(e) => setBlindMode(e.target.checked)}
              />
              <span>종목·시각 마스킹 모드</span>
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
              블라인드 훈련 시작
            </button>
          </div>
        )}
      </section>

      {data?.started && data.chart_frame ? (
        <>
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">현재 단계</div>
              <div className="kpi-value">{data.phase}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">가려진 종목 / 종가</div>
              <div className="kpi-value">
                {String(masked.symbol ?? "-")} · {String(masked.latest_close ?? "-")}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">SMA(3) / SMA(5)</div>
              <div className="kpi-value">
                {data.sma_fast_text} / {data.sma_slow_text}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">방향 정확도 · Brier</div>
              <div className="kpi-value">
                {String(score.directional_accuracy ?? "N/A")} · {String(score.brier_score ?? "N/A")}
              </div>
            </div>
          </div>

          <CandleOnlyChart frame={data.chart_frame} />

          <div className="grid-2">
            <section className="panel">
              <div className="panel-header">
                <h2 className="panel-title">예측 잠금 → 1봉 공개</h2>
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
                  <label htmlFor="bl-inv">무효화 조건</label>
                  <input
                    id="bl-inv"
                    className="input"
                    value={invalidation}
                    onChange={(e) => setInvalidation(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-up">상승 확률</label>
                  <input
                    id="bl-up"
                    className="input num"
                    value={upProb}
                    onChange={(e) => setUpProb(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-dn">하락 확률</label>
                  <input
                    id="bl-dn"
                    className="input num"
                    value={downProb}
                    onChange={(e) => setDownProb(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-fl">횡보 확률</label>
                  <input
                    id="bl-fl"
                    className="input num"
                    value={flatProb}
                    onChange={(e) => setFlatProb(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bl-rat">판단 근거</label>
                  <input
                    id="bl-rat"
                    className="input"
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                  />
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
                <button
                  type="button"
                  className="btn btn-primary"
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
                  예측 잠금
                </button>
                <button
                  type="button"
                  className="btn btn-bull"
                  onClick={() => revealMutation.mutate()}
                >
                  1봉 공개
                </button>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <h2 className="panel-title">예측 기록 · 성적표</h2>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>예측 ID</th>
                      <th>실현 결과</th>
                      <th>실현 수익률</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.predictions.map((p, idx) => (
                      <tr key={idx}>
                        <td className="num">{String(p.forecast_id ?? "-")}</td>
                        <td className="num">{String(p.realized_outcome ?? "PENDING")}</td>
                        <td className="num">{String(p.realized_return ?? "-")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
}
