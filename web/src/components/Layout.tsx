import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  Bot,
  Database,
  EyeOff,
  LineChart,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useTaskRunner } from "../api/ws";
import { useWorkspaceStore } from "../store/useWorkspaceStore";
import { TAB_PATHS } from "./NextStepButton";
import { SettingsModal } from "./SettingsModal";

const TAB_ICONS = [Database, Activity, LineChart, Bot, EyeOff, ShieldAlert];

export function Layout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { cancelActive } = useTaskRunner();

  const settings = useWorkspaceStore((s) => s.settings);
  const setSettings = useWorkspaceStore((s) => s.setSettings);
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setSelectedSnapshotId = useWorkspaceStore((s) => s.setSelectedSnapshotId);
  const setCockpitMode = useWorkspaceStore((s) => s.setCockpitMode);
  const setSettingsOpen = useWorkspaceStore((s) => s.setSettingsOpen);
  const activeTask = useWorkspaceStore((s) => s.activeTask);
  const banner = useWorkspaceStore((s) => s.banner);
  const clearBanner = useWorkspaceStore((s) => s.clearBanner);

  const appQuery = useQuery({ queryKey: ["app"], queryFn: api.getApp });
  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const selectionQuery = useQuery({ queryKey: ["selection"], queryFn: api.getSelection });
  const catalogQuery = useQuery({ queryKey: ["catalog", "snapshots"], queryFn: api.getSnapshots });

  useEffect(() => {
    if (settingsQuery.data) {
      setSettings(settingsQuery.data);
    }
  }, [settingsQuery.data, setSettings]);

  useEffect(() => {
    if (selectionQuery.data?.selected_snapshot_id && !selectedSnapshotId) {
      setSelectedSnapshotId(selectionQuery.data.selected_snapshot_id);
    }
  }, [selectionQuery.data, selectedSnapshotId, setSelectedSnapshotId]);

  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("data-theme", settings.theme_variant);
    root.setAttribute("data-reduce-motion", settings.reduce_motion ? "true" : "false");
    root.style.setProperty("--font-scale", String(settings.font_scale));
  }, [settings]);

  // Ctrl+1..6 keyboard shortcuts
  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key >= "1" && ev.key <= "6") {
        const idx = Number(ev.key) - 1;
        const path = TAB_PATHS[idx];
        if (path) {
          ev.preventDefault();
          setCockpitMode(false);
          navigate(path);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate, setCockpitMode]);

  const tabs = appQuery.data?.workspace_tabs ?? [];
  const choices = catalogQuery.data?.snapshot_choices ?? [];
  const isCockpit = location.pathname === "/cockpit";

  const handleSelectSnapshot = async (snapshotId: string) => {
    setSelectedSnapshotId(snapshotId);
    try {
      await api.putSelection({ selected_snapshot_id: snapshotId });
    } catch {
      // ignore background sync failure
    }
  };

  const toggleSidebar = async () => {
    const next = !settings.sidebar_collapsed;
    try {
      const updated = await api.putSettings({ sidebar_collapsed: next });
      setSettings(updated);
    } catch {
      setSettings({ ...settings, sidebar_collapsed: next });
    }
  };

  return (
    <div className="app-shell">
      <header className="sim-topbar">
        <div className="sim-badge">
          <ShieldCheck size={16} aria-hidden="true" />
          <span>
            {appQuery.data?.simulation_banner_text ??
              "모의투자 전용 · 읽기 전용 시세 · 실거래 주문 차단"}
          </span>
        </div>

        <div className="topbar-controls">
          <label htmlFor="global-snapshot-select" style={{ fontWeight: 600 }}>
            공유 스냅샷
          </label>
          <select
            id="global-snapshot-select"
            className="select"
            style={{ minWidth: 230 }}
            value={selectedSnapshotId}
            onChange={(e) => void handleSelectSnapshot(e.target.value)}
          >
            <option value="">스냅샷 미선택</option>
            {choices.map((c) => (
              <option key={c.snapshot_id} value={c.snapshot_id}>
                {c.display_label}
              </option>
            ))}
          </select>

          <button
            type="button"
            className={`btn ${isCockpit ? "btn-primary" : ""}`}
            onClick={() => {
              if (isCockpit) {
                setCockpitMode(false);
                navigate("/catalog");
              } else {
                setCockpitMode(true);
                navigate("/cockpit");
              }
            }}
          >
            <BarChart3 size={15} aria-hidden="true" />
            <span>{isCockpit ? "6단계 워크스페이스" : "매크로 콕핏"}</span>
          </button>

          <button
            type="button"
            className="btn"
            aria-label="화면 및 접근성 설정"
            onClick={() => setSettingsOpen(true)}
          >
            <Settings size={15} aria-hidden="true" />
            <span>설정</span>
          </button>
        </div>
      </header>

      <div className="workspace-body">
        <nav
          className={`sidebar ${settings.sidebar_collapsed ? "collapsed" : ""}`}
          aria-label="연구 단계 메뉴"
        >
          <button
            type="button"
            className="btn"
            style={{ justifyContent: "space-between", marginBottom: 4 }}
            onClick={() => void toggleSidebar()}
            aria-label={settings.sidebar_collapsed ? "사이드바 펼치기" : "사이드바 접기"}
          >
            {!settings.sidebar_collapsed ? <span>연구 흐름</span> : null}
            {settings.sidebar_collapsed ? (
              <PanelLeftOpen size={16} aria-hidden="true" />
            ) : (
              <PanelLeftClose size={16} aria-hidden="true" />
            )}
          </button>

          {tabs.map((tab, i) => {
            const Icon = TAB_ICONS[i] ?? Database;
            const path = TAB_PATHS[tab.index] ?? "/catalog";
            return (
              <NavLink
                key={tab.id}
                to={path}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
                title={`${tab.label} (${tab.shortcut})`}
              >
                <span className="nav-step">{tab.step_badge}</span>
                <Icon size={16} aria-hidden="true" />
                {!settings.sidebar_collapsed ? (
                  <span className="nav-meta">
                    <span>{tab.short_label}</span>
                    <span className="nav-shortcut">{tab.shortcut}</span>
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
                  <span style={{ marginLeft: 10, color: "var(--text-secondary)", fontSize: "0.86rem" }}>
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
                      className="btn btn-danger"
                      onClick={() => void cancelActive(activeTask.task_id)}
                    >
                      작업 취소
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn"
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
