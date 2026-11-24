import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { EmptyState } from "../../src/components/EmptyState";
import { SettingsModal } from "../../src/components/SettingsModal";
import { useWorkspaceStore } from "../../src/store/useWorkspaceStore";
import { DataCatalogPage } from "../../src/pages/DataCatalogPage";
import { BacktestPage } from "../../src/pages/BacktestPage";
import { ChartsPage } from "../../src/pages/ChartsPage";
import { ResearchPage } from "../../src/pages/ResearchPage";
import { BlindReplayPage } from "../../src/pages/BlindReplayPage";
import { PaperRiskPage } from "../../src/pages/PaperRiskPage";
import { MacroCockpitPage } from "../../src/pages/MacroCockpitPage";

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Web UI units", () => {
  beforeEach(() => {
    useWorkspaceStore.setState({
      selectedSnapshotId: "",
      activeRunId: "",
      settingsOpen: false,
      activeTask: null,
      banner: { kind: "ready", message: "준비됨", detail: "" },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders EmptyState with Korean title and action", () => {
    wrap(
      <EmptyState
        title="비어 있음"
        description="샘플을 만드세요"
        action={<button type="button">생성</button>}
      />,
    );
    expect(screen.getByText("비어 있음")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "생성" })).toBeInTheDocument();
  });

  it("updates banner on task lifecycle events in workspace store", () => {
    const store = useWorkspaceStore.getState();
    store.handleTaskEvent({
      task_id: "t1",
      label: "백테스트 실행",
      kind: "backtest_run",
      status: "running",
      percent: 40,
      message: "진행 중",
      error: null,
      result: null,
      created_at: "2026-01-01T00:00:00Z",
    });
    expect(useWorkspaceStore.getState().banner.kind).toBe("loading");
    expect(useWorkspaceStore.getState().activeTask?.percent).toBe(40);

    store.handleTaskEvent({
      task_id: "t1",
      label: "백테스트 실행",
      kind: "backtest_run",
      status: "cancelled",
      percent: 40,
      message: "취소됨",
      error: null,
      result: null,
      created_at: "2026-01-01T00:00:00Z",
    });
    expect(useWorkspaceStore.getState().banner.kind).toBe("cancelled");
    expect(useWorkspaceStore.getState().activeTask).toBeNull();
  });

  it("renders SettingsModal when open and switches theme", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      text: async () =>
        JSON.stringify({
          theme_variant: "light",
          font_scale: 1.0,
          high_contrast: false,
          reduce_motion: false,
          active_tab: "data_catalog",
          sidebar_collapsed: false,
          simulation_only: true,
        }),
    });
    vi.stubGlobal("fetch", fetchMock);
    useWorkspaceStore.setState({ settingsOpen: true });
    wrap(<SettingsModal />);
    expect(screen.getByRole("dialog", { name: "화면 · 접근성 설정" })).toBeInTheDocument();
    const select = screen.getByLabelText("색상 테마") as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "light" } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  });

  it("renders DataCatalogPage empty state with sample action", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            snapshots: [],
            snapshot_choices: [],
            selected_snapshot_id: "",
            quality_summary_text: "아직 조회된 스냅샷이 없습니다.",
          }),
      }),
    );
    wrap(<DataCatalogPage />);
    expect(await screen.findByText("저장된 스냅샷이 아직 없어요")).toBeInTheDocument();
  });

  it("shows empty guidance on BacktestPage when no snapshots exist", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            snapshots: [],
            snapshot_choices: [],
            selected_snapshot_id: "",
            quality_summary_text: "",
            strategies: [],
            strategy_forms: [],
            runs: [],
            active_run_id: "",
            latest_summary: null,
            latest_trades: [],
          }),
      }),
    );
    wrap(<BacktestPage />);
    expect(await screen.findByText("백테스트할 스냅샷이 없어요")).toBeInTheDocument();
  });

  it("renders ChartsPage empty guidance when no runs exist", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            runs: [],
            active_run_id: "",
            latest_summary: null,
            latest_trades: [],
          }),
      }),
    );
    wrap(<ChartsPage />);
    expect(await screen.findByText("표시할 백테스트 차트가 없어요")).toBeInTheDocument();
  });

  it("renders ResearchPage evidence separation panels", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            active_experiment_id: "",
            active_experiment_detail: {},
            fact_evidence: [],
            rumor_evidence: [],
            scenario_rows: [],
            revision_rows: [],
            analyst_status_text: "-",
            active_forecast_id: "",
            suggested_forecast_id: "fc_01",
            suggested_experiment_name: "exp_01",
            last_export_files: {},
            experiments: [],
            runs: [],
            latest_summary: null,
            latest_trades: [],
          }),
      }),
    );
    wrap(<ResearchPage />);
    expect(await screen.findByText("근거 원장 (사실 / 루머 분리)")).toBeInTheDocument();
    expect(screen.getByText(/수용된 사실 근거/)).toBeInTheDocument();
    expect(screen.getByText(/격리된 루머·미확인/)).toBeInTheDocument();
  });

  it("renders BlindReplayPage empty guidance without snapshots", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            snapshots: [],
            snapshot_choices: [],
            selected_snapshot_id: "",
            started: false,
            phase: "IDLE",
            masked_display: {},
            chart_frame: null,
            sma_fast_text: "-",
            sma_slow_text: "-",
            predictions: [],
            scorecard: {},
          }),
      }),
    );
    wrap(<BlindReplayPage />);
    expect(await screen.findByText("훈련할 스냅샷이 없어요")).toBeInTheDocument();
  });

  it("never renders live order submission buttons in PaperRiskPage", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            snapshots: [],
            snapshot_choices: [],
            selected_snapshot_id: "",
            quality_summary_text: "",
            wallet: { cash: "10000", position_qty: "0", equity: "10000", cumulative_fees: "0" },
            health: { exchange_feed_status: "OK", ai_coordinator_status: "OK" },
            decision_history: [],
            audit_records: [],
            coordinator_mode: "hybrid",
            mode_cards: [
              { mode: "rule_only", title: "규칙 기반 전용", description: "규칙만", selected: false },
              { mode: "hybrid", title: "규칙 + AI 검수", description: "혼합", selected: true },
              { mode: "ai_advisory", title: "AI 참고 + 위험한도 강제", description: "참고", selected: false },
            ],
            emergency_stop_active: false,
            emergency_status_text: "정상 운영",
            live_order_controls_present: false,
          }),
      }),
    );
    wrap(<PaperRiskPage />);
    expect(await screen.findByText("판단 모드 선택 (3종)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /실거래|실주문/ })).toBeNull();
  });

  it("renders MacroCockpitPage write-only LLM key input", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        text: async () =>
          JSON.stringify({
            summary: {
              symbol: "BTCUSDT",
              timeframe: "1h",
              latest_price: "50000",
              price_change_pct: "+1.2%",
              data_origin_label: "DEMO",
              verdict: { stance_label: "관망" },
              llm: { provider: "fallback", has_key: false, masked_key: "" },
              weights: { liquidity: 25, diplomacy: 25, news: 25, market: 25 },
              emergency_stop_active: false,
            },
            feed_filter: "all",
            feed_rows: [],
            copilot_history: [],
            audit_logs: [],
            macro_pins: [],
            chart_frame: null,
            live_trading_enabled: false,
          }),
      }),
    );
    wrap(<MacroCockpitPage />);
    expect(await screen.findByText("매크로 콕핏 · 통합 상황실")).toBeInTheDocument();
    const secretInput = screen.getByLabelText("API 키 (저장 전용)") as HTMLInputElement;
    expect(secretInput.type).toBe("password");
    expect(secretInput.value).toBe("");
  });
});
