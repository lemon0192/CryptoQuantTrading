import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Award,
  Compass,
  FileCheck2,
  Landmark,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  RefreshCw,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { useWorkspaceStore } from "../store/useWorkspaceStore";
import { SettingsModal } from "./SettingsModal";

export const SITUATION_ROOMS = [
  {
    path: "/",
    title: "집무실 브리핑 보드",
    desc: "VIP 일일 종합 결재판",
    shortcut: "Ctrl+1",
    Icon: FileCheck2,
    end: true,
  },
  {
    path: "/surveillance",
    title: "제1·2본부 · 차트 & 이상 매매",
    desc: "보조지표 판독 · 대량 거래 감시",
    shortcut: "Ctrl+2",
    Icon: Radar,
    end: false,
  },
  {
    path: "/intelligence",
    title: "제3·4·5본부 · 발언 해독 & 첩보",
    desc: "공직자 속뜻 해독 · 루머 격리",
    shortcut: "Ctrl+3",
    Icon: Landmark,
    end: false,
  },
  {
    path: "/scenarios",
    title: "비서실장실 · 시나리오 & 문답",
    desc: "미래 3대 작전판 · 참모단 문답",
    shortcut: "Ctrl+4",
    Icon: Compass,
    end: false,
  },
  {
    path: "/inspectorate",
    title: "감찰관실 · 사후 검증 & 결재",
    desc: "적중률 채점 · 가중치 VIP 결재",
    shortcut: "Ctrl+5",
    Icon: Award,
    end: false,
  },
] as const;

export function Layout() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { runTask, cancelActive } = useTaskRunner();

  const settings = useWorkspaceStore((s) => s.settings);
  const setSettings = useWorkspaceStore((s) => s.setSettings);
  const settingsOpen = useWorkspaceStore((s) => s.settingsOpen);
  const setSettingsOpen = useWorkspaceStore((s) => s.setSettingsOpen);
  const activeTask = useWorkspaceStore((s) => s.activeTask);
  const banner = useWorkspaceStore((s) => s.banner);
  const clearBanner = useWorkspaceStore((s) => s.clearBanner);

  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const situationQuery = useQuery({ queryKey: ["situation"], queryFn: api.getSituation });

  const contextMutation = useMutation({
    mutationFn: ({ symbol, timeframe }: { symbol: string; timeframe: string }) =>
      api.setSituationContext(symbol, timeframe),
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
    },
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
      if ((ev.ctrlKey || ev.metaKey) && ev.key >= "1" && ev.key <= "5") {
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
    navigate,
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
  const symbols = sit?.supported_symbols ?? [
    { value: "BTCUSDT", label: "BTCUSDT · 비트코인" },
    { value: "ETHUSDT", label: "ETHUSDT · 이더리움" },
    { value: "SOLUSDT", label: "SOLUSDT · 솔라나" },
  ];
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
          <div className="command-select-group">
            <label htmlFor="global-symbol-select">관제 종목</label>
            <select
              id="global-symbol-select"
              className="select"
              value={currentSymbol}
              disabled={contextMutation.isPending}
              onChange={(e) =>
                contextMutation.mutate({ symbol: e.target.value, timeframe: currentTimeframe })
              }
            >
              {symbols.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>

          <div className="command-select-group">
            <label htmlFor="global-timeframe-select">시간 단위</label>
            <select
              id="global-timeframe-select"
              className="select"
              value={currentTimeframe}
              disabled={contextMutation.isPending}
              onChange={(e) =>
                contextMutation.mutate({ symbol: currentSymbol, timeframe: e.target.value })
              }
            >
              {timeframes.map((tf) => (
                <option key={tf.value} value={tf.value}>
                  {tf.label}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={activeTask !== null}
            onClick={() => void runTask(() => api.refreshSituation())}
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>{activeTask ? "상황 갱신 중..." : "일제 상황 갱신"}</span>
          </button>

          <button
            type="button"
            className="btn"
            aria-label="화면 및 접근성 설정"
            onClick={() => setSettingsOpen(true)}
          >
            <Settings size={15} aria-hidden="true" />
            <span>화면 설정</span>
          </button>
        </div>
      </header>

      <div className="workspace-body">
        <nav
          className={`sidebar ${settings.sidebar_collapsed ? "collapsed" : ""}`}
          aria-label="상황실 관제 메뉴"
        >
          <button
            type="button"
            className="btn btn-sm sidebar-collapse-btn"
            style={{ justifyContent: "space-between", marginBottom: 4 }}
            onClick={() => void toggleSidebar()}
            aria-label={settings.sidebar_collapsed ? "사이드바 펼치기" : "사이드바 접기"}
          >
            {!settings.sidebar_collapsed ? <span>상황실 메뉴 접기</span> : null}
            {settings.sidebar_collapsed ? (
              <PanelLeftOpen size={15} aria-hidden="true" />
            ) : (
              <PanelLeftClose size={15} aria-hidden="true" />
            )}
          </button>

          <div className="sidebar-section-label">6대 참모 본부 통합 관제</div>

          {SITUATION_ROOMS.map((room, idx) => {
            const Icon = room.Icon;
            const badge = badgeForRoom(idx);
            return (
              <NavLink
                key={room.path}
                to={room.path}
                end={room.end}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
                title={`${room.title} — ${room.desc} (${room.shortcut})`}
              >
                <Icon
                  size={16}
                  style={{ color: idx === 0 ? "var(--brass)" : "var(--accent)", flexShrink: 0 }}
                  aria-hidden="true"
                />
                {!settings.sidebar_collapsed ? (
                  <span className="nav-meta">
                    <span className="nav-title-row">
                      <span>{room.title}</span>
                      {badge ? <span className="nav-count">{badge}</span> : null}
                    </span>
                    <span className="nav-shortcut">
                      {room.desc} · {room.shortcut}
                    </span>
                  </span>
                ) : null}
              </NavLink>
            );
          })}
        </nav>

        <main className="main-pane">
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
                      fontSize: "0.86rem",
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
                    <span className="num" style={{ fontSize: "0.82rem" }}>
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
