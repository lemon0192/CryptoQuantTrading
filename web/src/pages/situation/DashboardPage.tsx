import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Bot,
  CheckCircle2,
  Circle,
  Database,
  EyeOff,
  LineChart,
  Play,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { useTaskRunner } from "../../api/ws";
import { SingleChart, SnapshotCandleChart } from "../../components/FinancialCharts";
import { useWorkspaceStore } from "../../store/useWorkspaceStore";
import {
  domainLabel,
  formatNum,
  formatUsdt,
  modeLabel,
  strategyTitle,
  timeframeLabel,
} from "../../utils/labels";

export function DashboardPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { runTask } = useTaskRunner();
  const setCockpitMode = useWorkspaceStore((s) => s.setCockpitMode);

  const dashQuery = useQuery({
    queryKey: ["dashboard"],
    queryFn: api.getDashboard,
  });

  const d = dashQuery.data;

  const handleQuickSample = async () => {
    const done = await runTask(api.startSampleSnapshot);
    if (done?.status === "succeeded") {
      await queryClient.invalidateQueries({ queryKey: ["catalog"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      await queryClient.invalidateQueries({ queryKey: ["selection"] });
    }
  };

  if (dashQuery.isLoading && !d) {
    return (
      <section className="panel">
        <h1 className="page-title">통합 대시보드 불러오는 중...</h1>
        <p className="panel-subtitle">현재 연구실과 모의 지갑 상태를 정리하고 있습니다.</p>
      </section>
    );
  }

  const snap = d?.active_snapshot ?? null;
  const run = d?.latest_run ?? null;
  const paper = d?.paper;
  const wallet = (paper?.wallet ?? {}) as Record<string, unknown>;
  const cockpitSummary = (d?.cockpit?.summary ?? {}) as Record<string, unknown>;
  const verdict = (cockpitSummary.verdict ?? {}) as Record<string, unknown>;
  const emergencyActive = Boolean(paper?.emergency_stop_active);

  const hasSnapshot = (d?.snapshot_count ?? 0) > 0;
  const hasRun = (d?.run_count ?? 0) > 0;
  const hasResearch = (d?.research?.experiment_count ?? 0) > 0 || (d?.research?.fact_count ?? 0) > 0;
  const hasBlind = (d?.blind?.prediction_count ?? 0) > 0;

  const nextAction = !hasSnapshot
    ? {
        title: "추천 첫 걸음 · 연습용 시세 데이터 1초 만에 만들기",
        desc: "아직 불러온 과거 시세가 없습니다. '샘플 시세로 바로 시작'을 누르면 480시간치 가상 코인 가격이 만들어져 바로 테스트할 수 있어요.",
        cta: "샘플 시세로 바로 시작",
        onClick: () => void handleQuickSample(),
      }
    : !hasRun
      ? {
          title: "다음 추천 · 매매 규칙을 과거 시세에 시험해 보기",
          desc: "시세 데이터가 준비되었습니다! 이제 이동평균 교차 같은 매매 전략을 돌려보면 수익률과 위험도를 바로 계산해 드립니다.",
          cta: "② 전략 테스트로 이동",
          onClick: () => navigate("/backtest"),
        }
      : {
          title: "다음 추천 · 차트에서 매매 위치 확인하고 모의투자 점검하기",
          desc: "방금 돌린 전략이 어느 가격에 사고팔았는지 차트에서 보거나, 안전장치가 켜진 가상 지갑을 확인해 보세요.",
          cta: "③ 차트 · 비교 자세히 보기",
          onClick: () => navigate("/charts"),
        };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Hero Summary Strip */}
      <section className="panel-hero">
        <div className="panel-header" style={{ marginBottom: 12 }}>
          <div>
            <div className="step-kicker">내 컴퓨터 전용 · 실거래 없이 안전하게 연습하는 곳</div>
            <h1 className="page-title">
              {hasSnapshot
                ? `${snap?.symbol ?? "시세"} (${timeframeLabel(snap?.timeframe)}) 연구 대시보드`
                : "처음 오셨나요? 안전한 모의 퀀트 연구실에 오신 걸 환영해요"}
            </h1>
            <p className="panel-subtitle">
              {hasSnapshot
                ? "현재 선택한 과거 시세, 최근 전략 성적, 가상 지갑 안전 상태, 시장 뉴스 요약까지 한눈에 볼 수 있어요."
                : "이곳은 실제 돈이나 거래소 계좌를 연결하지 않습니다. ① 연습 시세를 만들고 → ② 매매 규칙을 시험한 뒤 → ③ 차트로 결과를 확인해 보세요."}
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {!hasSnapshot ? (
              <button type="button" className="btn btn-bull" onClick={() => void handleQuickSample()}>
                <Play size={15} aria-hidden="true" />
                <span>샘플 시세로 바로 시작</span>
              </button>
            ) : (
              <>
                <button type="button" className="btn btn-primary" onClick={() => navigate("/backtest")}>
                  <Activity size={15} aria-hidden="true" />
                  <span>전략 테스트 실행</span>
                </button>
                <button type="button" className="btn" onClick={() => navigate("/paper")}>
                  <ShieldAlert size={15} aria-hidden="true" />
                  <span>모의투자 · 안전장치</span>
                </button>
              </>
            )}
            <button
              type="button"
              className="btn"
              onClick={() => {
                setCockpitMode(true);
                navigate("/cockpit");
              }}
            >
              <BarChart3 size={15} aria-hidden="true" />
              <span>매크로 콕핏</span>
            </button>
          </div>
        </div>

        {/* Next Recommended Action Callout */}
        <div
          className="panel-soft"
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 14,
            flexWrap: "wrap",
          }}
        >
          <div>
            <div style={{ fontWeight: 700, fontSize: "0.95rem" }}>{nextAction.title}</div>
            <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)", marginTop: 2 }}>
              {nextAction.desc}
            </div>
          </div>
          <button type="button" className="btn btn-primary" onClick={nextAction.onClick}>
            <span>{nextAction.cta}</span>
            <ArrowRight size={15} aria-hidden="true" />
          </button>
        </div>
      </section>

      {/* 4 Executive KPI Cards */}
      <section className="grid-4" aria-label="핵심 요약 지표">
        <div className="kpi-card">
          <div className="kpi-label">1. 지금 분석 중인 시세</div>
          <div className="kpi-value">
            {snap ? `${snap.symbol} · ${formatNum(snap.latest_close)}` : "아직 없음"}
          </div>
          <div className="kpi-hint">
            {snap
              ? `${timeframeLabel(snap.timeframe)} · ${snap.row_count}봉 · 기간 등락 ${
                  (snap.change_pct ?? 0) >= 0 ? "+" : ""
                }${snap.change_pct ?? 0}%`
              : "먼저 ① 데이터 준비에서 샘플을 만들어 주세요"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">2. 최근 전략 수익률</div>
          <div
            className="kpi-value"
            style={{
              color: run
                ? Number(run.net_pnl) >= 0
                  ? "var(--bull)"
                  : "var(--bear)"
                : undefined,
            }}
          >
            {run ? run.cumulative_return_pct : "테스트 전"}
          </div>
          <div className="kpi-hint">
            {run
              ? `${strategyTitle(run.strategy_id)} · 최대 손실폭 ${run.max_drawdown_pct} · 승률 ${run.win_rate}`
              : "② 전략 테스트에서 수익률을 계산해 보세요"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">3. 가상 지갑 · 안전장치</div>
          <div className="kpi-value">{formatUsdt(wallet.equity ?? 10000)}</div>
          <div className="kpi-hint" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            {emergencyActive ? (
              <span className="pill pill-bear">비상 정지 중</span>
            ) : (
              <span className="pill pill-bull">안전장치 정상</span>
            )}
            <span>{modeLabel(paper?.coordinator_mode)}</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">4. 오늘의 시장 분위기 (AI 요약)</div>
          <div className="kpi-value" style={{ fontSize: "1.02rem" }}>
            {String(verdict.regime_label ?? verdict.stance_label ?? verdict.stance ?? "준비 완료")}
          </div>
          <div className="kpi-hint">
            {verdict.target_weight_pct !== undefined
              ? `추천 투자 비중 ${String(verdict.target_weight_pct)}% · `
              : ""}
            확인된 근거 {d?.research.fact_count ?? 0}건 · 미확인 소문 {d?.research.rumor_count ?? 0}건 격리 중
          </div>
        </div>
      </section>

      {/* Main Chart + Guided Roadmap */}
      <div className="grid-2-wide">
        <div>
          {d?.latest_chart_frame ? (
            <SingleChart
              title={`최근 전략의 가상 자산 변화 (${strategyTitle(run?.strategy_id)})`}
              subtitle="선이 위로 올라갈수록 가상 자금이 불어났다는 뜻입니다"
              height={290}
              frame={d.latest_chart_frame}
              kind="equity"
            />
          ) : snap && snap.candles.length > 0 ? (
            <SnapshotCandleChart
              candles={snap.candles}
              title={`선택한 시세 흐름 (${snap.symbol} · ${timeframeLabel(snap.timeframe)})`}
              subtitle="최근 최대 120봉의 가격 움직임(초록=상승, 빨강=하락)입니다"
              height={290}
            />
          ) : (
            <section
              className="panel"
              style={{
                minHeight: 290,
                display: "flex",
                flexDirection: "column",
                justifyContent: "center",
                alignItems: "center",
                textAlign: "center",
                gap: 10,
              }}
            >
              <Database size={28} style={{ color: "var(--accent)" }} aria-hidden="true" />
              <div style={{ fontWeight: 700, fontSize: "1rem" }}>시세 차트가 여기에 나타납니다</div>
              <div className="secondary" style={{ fontSize: "0.86rem", maxWidth: "42ch" }}>
                샘플 시세 데이터를 만들거나 거래소 과거 가격을 불러오면 캔들 차트와 자산 곡선을 바로 볼 수 있어요.
              </div>
              <button type="button" className="btn btn-bull" onClick={() => void handleQuickSample()}>
                샘플 시세로 바로 시작
              </button>
            </section>
          )}
        </div>

        {/* 6-Step Research Checklist */}
        <section className="panel">
          <div className="panel-header" style={{ marginBottom: 10 }}>
            <div>
              <h2 className="panel-title">처음 사용자 추천 순서 (1 → 6단계)</h2>
              <p className="panel-subtitle">각 줄을 누르면 해당 화면으로 바로 이동합니다.</p>
            </div>
          </div>
          <div className="stack-list">
            {[
              {
                done: hasSnapshot,
                step: "① 데이터 준비 — 과거 시세 가져오기",
                hint: hasSnapshot ? `${d?.snapshot_count ?? 0}개 시세 묶음 저장됨` : "연습용 샘플 또는 거래소 과거 가격 받기",
                path: "/catalog",
                icon: Database,
              },
              {
                done: hasRun,
                step: "② 전략 테스트 — 수익률 계산하기",
                hint: hasRun ? `${d?.run_count ?? 0}회 테스트 완료` : "매매 규칙을 골라 과거 수익률 시험하기",
                path: "/backtest",
                icon: Activity,
              },
              {
                done: hasRun,
                step: "③ 차트 · 비교 — 매매 위치 확인",
                hint: hasRun ? "어디서 사고팔았는지 비교 가능" : "테스트 후 매수·매도 화살표 확인하기",
                path: "/charts",
                icon: LineChart,
              },
              {
                done: hasResearch,
                step: "④ 근거 · 리포트 — 기록 및 파일 저장",
                hint: hasResearch
                  ? `저장된 실험 ${d?.research.experiment_count ?? 0}건 · 사실 근거 ${d?.research.fact_count ?? 0}건`
                  : "믿을 수 있는 뉴스만 골라 시나리오 정리",
                path: "/research",
                icon: Bot,
              },
              {
                done: hasBlind,
                step: "⑤ 예측 훈련 — 미래 가리고 실력 테스트",
                hint: hasBlind ? `${d?.blind.prediction_count ?? 0}회 예측 연습` : "이름과 미래 가격을 숨기고 방향 맞히기",
                path: "/blind",
                icon: EyeOff,
              },
              {
                done: false,
                step: "⑥ 모의투자 · 안전 — 가상 지갑 점검",
                hint: emergencyActive ? "현재 비상 정지가 켜져 있습니다" : "실제 돈 없이 위험 한도와 비상 정지 점검",
                path: "/paper",
                icon: ShieldCheck,
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.path}
                  type="button"
                  className="checklist-item"
                  style={{ cursor: "pointer", textAlign: "left" }}
                  onClick={() => navigate(item.path)}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    {item.done ? (
                      <CheckCircle2 size={18} style={{ color: "var(--bull)", flexShrink: 0 }} aria-hidden="true" />
                    ) : (
                      <Circle size={18} style={{ color: "var(--text-muted)", flexShrink: 0 }} aria-hidden="true" />
                    )}
                    <div>
                      <div style={{ fontWeight: 700, fontSize: "0.9rem" }}>{item.step}</div>
                      <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>{item.hint}</div>
                    </div>
                  </div>
                  <Icon size={16} style={{ color: "var(--text-muted)", flexShrink: 0 }} aria-hidden="true" />
                </button>
              );
            })}
          </div>
        </section>
      </div>

      {/* Bottom 2-column Activity Summary */}
      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">최근 돌려본 전략 성적표</h2>
              <p className="panel-subtitle">이번 세션에서 테스트한 전략들의 수익률과 최대 손실폭입니다.</p>
            </div>
            <button type="button" className="btn btn-sm" onClick={() => navigate("/charts")}>
              전체 비교
            </button>
          </div>
          {d?.recent_runs && d.recent_runs.length > 0 ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>매매 전략</th>
                    <th>총 수익률</th>
                    <th>최대 손실폭</th>
                    <th>승률</th>
                  </tr>
                </thead>
                <tbody>
                  {d.recent_runs.map((r) => (
                    <tr
                      key={r.run_id}
                      className="selectable"
                      onClick={() => navigate("/charts")}
                    >
                      <td className="cell-nowrap" style={{ fontWeight: 600 }}>
                        {strategyTitle(r.strategy_id)}
                      </td>
                      <td
                        className="num cell-nowrap"
                        style={{ color: Number(r.net_pnl) >= 0 ? "var(--bull)" : "var(--bear)" }}
                      >
                        {r.cumulative_return_pct}
                      </td>
                      <td className="num cell-nowrap">{r.max_drawdown_pct}</td>
                      <td className="num cell-nowrap">{r.win_rate}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="secondary" style={{ fontSize: "0.86rem", margin: 0 }}>
              아직 돌려본 전략이 없습니다. ② 전략 테스트에서 한 번 실행하면 여기에 성적표가 나타나요.
            </p>
          )}
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">최근 시장·경제 주요 소식</h2>
              <p className="panel-subtitle">금리·외교·뉴스 중 최근 수집된 항목을 요약합니다.</p>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setCockpitMode(true);
                navigate("/cockpit");
              }}
            >
              상황실 열기
            </button>
          </div>
          {d?.cockpit.recent_feeds && d.cockpit.recent_feeds.length > 0 ? (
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
                  {d.cockpit.recent_feeds.map((f, idx) => (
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
          ) : (
            <p className="secondary" style={{ fontSize: "0.86rem", margin: 0 }}>
              아직 불러온 경제 소식이 없습니다. 오른쪽 위 '상황실 열기'에서 무료 뉴스 피드를 모아볼 수 있어요.
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
