import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Award,
  Compass,
  FileCheck2,
  Landmark,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  Radar,
  RefreshCw,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { SituationRoomPayload } from "../api/types";
import { useTaskRunner } from "../api/ws";
import { usePageVisible, useSituationLiveQuote } from "../hooks/useSituationRealtime";
import { useWorkspaceStore } from "../store/useWorkspaceStore";
import { resolveDisplayQuote, signedPercent } from "../utils/displayQuote";
import { formatMarketPrice } from "../utils/situationFormat";
import { MarketPicker } from "./MarketPicker";
import { REFRESH_PANEL_ID, RefreshStatusPanel, type RefreshRequest } from "./RefreshStatusPanel";
import { SettingsModal } from "./SettingsModal";

export const SITUATION_ROOMS = [
  {
    path: "/",
    title: "지금 상황",
    shortTitle: "지금 상황",
    desc: "운영 상태와 내가 할 일",
    shortcut: "Ctrl+1",
    Icon: FileCheck2,
    end: true,
  },
  {
    path: "/surveillance",
    title: "제1·2본부 · 차트 & 이상 매매",
    shortTitle: "차트 관제",
    desc: "보조지표 판독 · 대량 거래 감시",
    shortcut: "Ctrl+2",
    Icon: Radar,
    end: false,
  },
  {
    path: "/intelligence",
    title: "제3·4·5본부 · 발언 해독 & 첩보",
    shortTitle: "발언 · 첩보",
    desc: "공직자 속뜻 해독 · 루머 격리",
    shortcut: "Ctrl+3",
    Icon: Landmark,
    end: false,
  },
  {
    path: "/scenarios",
    title: "비서실장실 · 시나리오 & 문답",
    shortTitle: "시나리오",
    desc: "미래 3대 작전판 · 참모단 문답",
    shortcut: "Ctrl+4",
    Icon: Compass,
    end: false,
  },
  {
    path: "/inspectorate",
    title: "감찰관실 · 사후 검증 & 결재",
    shortTitle: "사후 검증",
    desc: "적중률 채점 · 가중치 VIP 결재",
    shortcut: "Ctrl+5",
    Icon: Award,
    end: false,
  },
  {
    path: "/settings/connections",
    title: "API 연결 설정",
    shortTitle: "연결 설정",
    desc: "외부 연결과 사용 엔진",
    shortcut: "Ctrl+6",
    Icon: Network,
    end: false,
  },
] as const;

// Pages that already show the selected instrument's price in their own body.
const PAGES_WITH_OWN_QUOTE = new Set(["/", "/surveillance"]);

function TopbarQuote({ data }: { data: SituationRoomPayload }) {
  const live = useSituationLiveQuote(data);
  const quote = resolveDisplayQuote(data, live.data, live.liveSyncEnabled);
  if (!quote.hasPrice || quote.price === null) return null;
  const { change } = quote;
  const tone = change === null || change === 0 ? "" : change > 0 ? "up" : "down";
  const level = data.brief.freshness?.level;
  const caution = level === "stale" || level === "aging" ? "오래된 시세" : data.data_origin === "SNAPSHOT" ? "저장본" : null;
  return (
    <div className="topbar-quote" role="group" aria-label="선택 종목 시세" data-testid="topbar-quote">
      <span className="topbar-quote-price num">{formatMarketPrice(quote.price, quote.currency)}</span>
      {quote.isDelayed ? <span className="topbar-quote-note">(지연)</span> : null}
      {change !== null && Number.isFinite(change) ? (
        <span className={`topbar-quote-change num ${tone}`}>{signedPercent.format(change)}</span>
      ) : null}
      {caution ? <span className="topbar-quote-note warn">{caution}</span> : null}
    </div>
  );
}

export function Layout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const queryClient = useQueryClient();
  const { runTask, cancelActive } = useTaskRunner();

  const settings = useWorkspaceStore((s) => s.settings);
  const setSettings = useWorkspaceStore((s) => s.setSettings);
  const liveSyncEnabled = useWorkspaceStore((s) => s.liveSyncEnabled);
  const setLiveSyncEnabled = useWorkspaceStore((s) => s.setLiveSyncEnabled);
  const pageVisible = usePageVisible();
  const settingsOpen = useWorkspaceStore((s) => s.settingsOpen);
  const setSettingsOpen = useWorkspaceStore((s) => s.setSettingsOpen);
  const activeTask = useWorkspaceStore((s) => s.activeTask);
  const refreshTask = useWorkspaceStore((s) => s.refreshTask);
  const banner = useWorkspaceStore((s) => s.banner);
  const clearBanner = useWorkspaceStore((s) => s.clearBanner);
  const setBanner = useWorkspaceStore((s) => s.setBanner);
  const [refreshOpen, setRefreshOpen] = useState(false);
  const [refreshRequest, setRefreshRequest] = useState<RefreshRequest>(null);
  const refreshStatusButton = useRef<HTMLButtonElement>(null);
  const closeRefresh = useCallback(() => {
    setRefreshOpen(false);
    refreshStatusButton.current?.focus({ preventScroll: true });
  }, []);
  const refreshRunning = refreshRequest === "starting" || refreshTask?.status === "running";

  function startRefresh() {
    setRefreshOpen(true);
    setRefreshRequest("starting");
    let accepted = false;
    void runTask(async () => {
      const result = await api.refreshSituation();
      accepted = true;
      setRefreshRequest(null);
      return result;
    }, () => setRefreshRequest(accepted ? "tracking-failed" : "start-failed"));
  }

  function retryRefreshStatus() {
    if (!refreshTask || refreshTask.status !== "running") return;
    setRefreshRequest(null);
    void runTask(async () => ({ task: refreshTask }), () => setRefreshRequest("tracking-failed"));
  }

  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const situationQuery = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
    refetchInterval: liveSyncEnabled && pageVisible ? 60_000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: liveSyncEnabled,
  });

  const contextMutation = useMutation({
    onMutate: () => queryClient.cancelQueries({ queryKey: ["situation"], exact: true }),
    mutationFn: ({ symbol, timeframe }: { symbol: string; timeframe: string }) =>
      api.setSituationContext(symbol, timeframe),
    onSuccess: async ({ market_update_needed, ...updated }) => {
      await queryClient.cancelQueries({ queryKey: ["situation"], exact: true });
      queryClient.setQueryData(["situation"], updated);
      if (!market_update_needed) return;
      const { symbol, timeframe } = updated;
      void api.refreshContextMarket(symbol, timeframe).then(() => {
        const current = queryClient.getQueryData<SituationRoomPayload>(["situation"]);
        if (current?.symbol === symbol && current.timeframe === timeframe) {
          return queryClient.invalidateQueries({ queryKey: ["situation"], exact: true });
        }
      }).catch(() => { /* Keep the displayed data and its source if the request cannot be sent. */ });
    },
    onError: () => setBanner({ kind: "error", message: "관제 종목이나 시간 단위를 바꾸지 못했어요.", detail: "다시 선택해 주세요." }),
  });

  useEffect(() => {
    if (settingsQuery.data) {
      setSettings(settingsQuery.data);
    }
  }, [settingsQuery.data, setSettings]);

  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("data-theme", settings.theme_variant);
    root.setAttribute("data-reduce-motion", settings.reduce_motion ? "true" : "false");
    root.style.setProperty("--font-scale", String(settings.font_scale));
  }, [settings]);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if ((ev.ctrlKey || ev.metaKey) && /^[1-6]$/.test(ev.key)) {
        const idx = Number(ev.key) - 1;
        const room = SITUATION_ROOMS[idx];
        if (room) {
          ev.preventDefault();
          navigate(room.path);
        }
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key === "0") {
        ev.preventDefault();
        navigate("/");
        return;
      }
      if (ev.altKey && ev.key.toLowerCase() === "h") {
        ev.preventDefault();
        const nextHigh = settings.theme_variant !== "high_contrast";
        void api
          .putSettings({
            high_contrast: nextHigh,
            theme_variant: nextHigh ? "high_contrast" : "dark_slate",
          })
          .then(setSettings)
          .catch(() => {});
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && (ev.key === "=" || ev.key === "+")) {
        ev.preventDefault();
        const nextScale = Math.min(1.6, Math.round((settings.font_scale + 0.05) * 100) / 100);
        void api.putSettings({ font_scale: nextScale }).then(setSettings).catch(() => {});
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key === "-") {
        ev.preventDefault();
        const nextScale = Math.max(0.8, Math.round((settings.font_scale - 0.05) * 100) / 100);
        void api.putSettings({ font_scale: nextScale }).then(setSettings).catch(() => {});
        return;
      }
      if (ev.key === "Escape") {
        if (settingsOpen) {
          setSettingsOpen(false);
        } else if (refreshOpen) {
          closeRefresh();
        } else if (activeTask) {
          void cancelActive(activeTask.task_id);
        } else if (banner.kind !== "ready") {
          clearBanner();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    activeTask,
    banner.kind,
    cancelActive,
    clearBanner,
    closeRefresh,
    navigate,
    refreshOpen,
    setSettings,
    setSettingsOpen,
    settings.font_scale,
    settings.theme_variant,
    settingsOpen,
  ]);

  const toggleSidebar = async () => {
    const next = !settings.sidebar_collapsed;
    try {
      const updated = await api.putSettings({ sidebar_collapsed: next });
      setSettings(updated);
    } catch {
      setSettings({ ...settings, sidebar_collapsed: next });
    }
  };

  const sit = situationQuery.data;
  const currentSymbol = sit?.symbol ?? "BTCUSDT";
  const currentTimeframe = sit?.timeframe ?? "1h";
  const symbols = sit?.supported_symbols ?? [];
  const timeframes = sit?.supported_timeframes ?? [
    { value: "15m", label: "15분 흐름" },
    { value: "1h", label: "1시간 흐름" },
    { value: "4h", label: "4시간 흐름" },
    { value: "1d", label: "일간 흐름" },
  ];

  const anomalyCount = sit?.brief.desk2_anomaly.recent_anomaly_count ?? 0;
  const intelCount = sit?.brief.desk4_all_intel.length ?? 0;

  const badgeForRoom = (idx: number): string | null => {
    if (idx === 1 && anomalyCount > 0) return `${anomalyCount}`;
    if (idx === 2 && intelCount > 0) return `${intelCount}`;
    return null;
  };

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">본문 바로가기</a>
      <header className="sim-topbar">
        <div className="topbar-brand-group">
          <NavLink to="/" className="brand-mark">
            <FileCheck2 size={18} style={{ color: "var(--brass)" }} aria-hidden="true" />
            <span>백악관 트레이딩 상황실</span>
          </NavLink>

          <div
            className="sim-badge"
            title="실제 거래소 주문 기능이 원천 차단된 안전한 VIP 의사결정 관제실입니다."
          >
            <ShieldCheck size={14} aria-hidden="true" />
            <span>실거래 주문 원천 차단 · 읽기 전용 시세 관제</span>
          </div>
        </div>

        <div className="command-context-bar">
          <MarketPicker symbols={symbols} selected={contextMutation.isPending ? contextMutation.variables.symbol : currentSymbol}
            busy={contextMutation.isPending} onSelect={(symbol) => contextMutation.mutate({
              symbol: symbol.value,
              timeframe: symbol.daily_only ? "1d" : currentTimeframe,
            })} />

          <div className="command-select-group">
            <label htmlFor="global-timeframe-select">시간 단위</label>
            <select
              id="global-timeframe-select"
              className="select"
              value={currentTimeframe}
              disabled={contextMutation.isPending || timeframes.length === 1}
              onChange={(e) =>
                contextMutation.mutate({ symbol: currentSymbol, timeframe: e.target.value })
              }
            >
              {timeframes.map((tf) => (
                <option key={tf.value} value={tf.value}>
                  {timeframes.length === 1 ? "일간만 제공" : tf.label}
                </option>
              ))}
            </select>
          </div>

          {sit && !PAGES_WITH_OWN_QUOTE.has(pathname) ? <TopbarQuote data={sit} /> : null}

          <div className="refresh-controls">
            <button
              type="button"
              className={`btn live-sync-toggle ${liveSyncEnabled ? "active" : ""}`}
              aria-pressed={liveSyncEnabled}
              data-testid="live-sync-toggle"
              title={liveSyncEnabled ? "자동 갱신을 일시정지합니다." : "자동 갱신을 다시 켭니다."}
              onClick={() => setLiveSyncEnabled(!liveSyncEnabled)}
            >
              <span className={`live-sync-dot ${liveSyncEnabled ? "on" : "off"}`} aria-hidden="true" />
              {liveSyncEnabled ? <Pause size={13} aria-hidden="true" /> : <Play size={13} aria-hidden="true" />}
              <span>{liveSyncEnabled ? "자동 갱신 켜짐" : "자동 갱신 꺼짐"}</span>
            </button>
            <button type="button" className="btn btn-primary" disabled={contextMutation.isPending || refreshRunning || activeTask !== null} onClick={startRefresh}>
              <RefreshCw size={15} aria-hidden="true" />
              <span>새 자료 받기</span>
            </button>
            <button ref={refreshStatusButton} type="button" className="btn refresh-reopen" disabled={!refreshTask && !refreshRequest} aria-expanded={refreshOpen} aria-controls={refreshOpen ? REFRESH_PANEL_ID : undefined} onClick={() => refreshOpen ? closeRefresh() : setRefreshOpen(true)}>
              진행 상태 보기
            </button>
            {refreshOpen && <RefreshStatusPanel task={refreshTask} request={refreshRequest} onClose={closeRefresh} onCancel={cancelActive} onRetryStatus={retryRefreshStatus} />}
          </div>

          <button
            type="button"
            className="btn"
            aria-label="화면 및 접근성 설정"
            onClick={() => setSettingsOpen(true)}
          >
            <Settings size={15} aria-hidden="true" />
            <span className="topbar-optional-label">화면 설정</span>
          </button>
        </div>
      </header>

      <div className="workspace-body">
        <nav
          className={`sidebar ${settings.sidebar_collapsed ? "collapsed" : ""}`}
          aria-label="상황실 관제 메뉴"
        >
          {SITUATION_ROOMS.map((room, idx) => {
            const Icon = room.Icon;
            const badge = badgeForRoom(idx);
            return (
              <NavLink
                key={room.path}
                to={room.path}
                end={room.end}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
                aria-label={`${room.title} — ${room.desc} (${room.shortcut})`}
                title={`${room.title} — ${room.desc} (${room.shortcut})`}
              >
                <Icon size={18} aria-hidden="true" />
                <span className="nav-label">{room.shortTitle}</span>
                {badge ? <span className="nav-count">{badge}</span> : null}
              </NavLink>
            );
          })}

          <button
            type="button"
            className="sidebar-collapse-btn"
            onClick={() => void toggleSidebar()}
            aria-label={settings.sidebar_collapsed ? "메뉴 이름 보이기" : "메뉴 이름 숨기기"}
            title={settings.sidebar_collapsed ? "메뉴 이름 보이기" : "메뉴 이름 숨기기"}
          >
            {settings.sidebar_collapsed ? (
              <PanelLeftOpen size={16} aria-hidden="true" />
            ) : (
              <PanelLeftClose size={16} aria-hidden="true" />
            )}
          </button>
        </nav>

        <main className="main-pane" id="main-content" tabIndex={-1}>
          {(activeTask !== null || banner.kind !== "ready") && (
            <div
              className={`status-banner ${activeTask ? "loading" : banner.kind}`}
              role="status"
              aria-live="polite"
            >
              <div>
                <strong>{activeTask ? activeTask.label : banner.message}</strong>
                {activeTask?.message || banner.detail ? (
                  <span
                    style={{
                      marginLeft: 10,
                      color: "var(--text-secondary)",
                      fontSize: "var(--font-size-support)",
                    }}
                  >
                    {activeTask ? activeTask.message : banner.detail}
                  </span>
                ) : null}
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                {activeTask ? (
                  <>
                    <div className="progress-track" aria-label="작업 진행률">
                      <div
                        className="progress-fill"
                        style={{ width: `${activeTask.percent}%` }}
                      />
                    </div>
                    <span className="num" style={{ fontSize: "var(--font-size-support)" }}>
                      {activeTask.percent}%
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      onClick={() => void cancelActive(activeTask.task_id)}
                    >
                      취소
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn btn-sm"
                    aria-label="알림 닫기"
                    onClick={clearBanner}
                  >
                    <X size={14} aria-hidden="true" />
                  </button>
                )}
              </div>
            </div>
          )}

          <Outlet />
        </main>
      </div>

      <SettingsModal />
    </div>
  );
}
