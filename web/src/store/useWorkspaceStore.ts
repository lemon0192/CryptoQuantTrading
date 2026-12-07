import { create } from "zustand";
import type { TaskRecord, UISettingsPayload } from "../api/types";

export interface BannerState {
  kind: "ready" | "loading" | "error" | "cancelled";
  message: string;
  detail: string;
}

interface WorkspaceStore {
  selectedSnapshotId: string;
  activeRunId: string;
  cockpitMode: boolean;
  liveSyncEnabled: boolean;
  settingsOpen: boolean;
  activeTask: TaskRecord | null;
  refreshTask: TaskRecord | null;
  banner: BannerState;
  settings: UISettingsPayload;
  setSelectedSnapshotId: (id: string) => void;
  setActiveRunId: (id: string) => void;
  setCockpitMode: (enabled: boolean) => void;
  setLiveSyncEnabled: (enabled: boolean) => void;
  setSettingsOpen: (open: boolean) => void;
  setSettings: (s: UISettingsPayload) => void;
  setBanner: (b: BannerState) => void;
  clearBanner: () => void;
  handleTaskEvent: (task: TaskRecord) => void;
}

export const useWorkspaceStore = create<WorkspaceStore>((set) => ({
  selectedSnapshotId: "",
  activeRunId: "",
  cockpitMode: false,
  liveSyncEnabled: true,
  settingsOpen: false,
  activeTask: null,
  refreshTask: null,
  banner: { kind: "ready", message: "준비됨", detail: "" },
  settings: {
    theme_variant: "dark_slate",
    font_scale: 1.0,
    high_contrast: false,
    reduce_motion: false,
    active_tab: "data_catalog",
    sidebar_collapsed: false,
    simulation_only: true,
  },
  setSelectedSnapshotId: (id) => set({ selectedSnapshotId: id }),
  setActiveRunId: (id) => set({ activeRunId: id }),
  setCockpitMode: (enabled) => set({ cockpitMode: enabled }),
  setLiveSyncEnabled: (enabled) => set({ liveSyncEnabled: enabled }),
  setSettingsOpen: (open) => set({ settingsOpen: open }),
  setSettings: (s) => set({ settings: s }),
  setBanner: (b) => set({ banner: b }),
  clearBanner: () => set({ banner: { kind: "ready", message: "준비됨", detail: "" } }),
  handleTaskEvent: (task) =>
    set((state) => {
      if (task.kind === "situation_refresh") {
        const previous = state.refreshTask;
        // A progress poll can arrive after the WebSocket has already reported completion.
        if (previous && (
          task.created_at < previous.created_at ||
          (previous.task_id === task.task_id && task.status === "running" && (
            previous.status !== "running" || task.percent < previous.percent
          ))
        )) return state;
        return { refreshTask: task };
      }
      if (task.status === "running") {
        return {
          activeTask: task,
          banner: {
            kind: "loading",
            message: task.label,
            detail: task.message || `${task.percent}% 진행 중`,
          },
        };
      }
      if (task.status === "succeeded") {
        return {
          activeTask: null,
          banner: { kind: "ready", message: `${task.label} 완료`, detail: "" },
        };
      }
      if (task.status === "cancelled") {
        return {
          activeTask: null,
          banner: { kind: "cancelled", message: `${task.label} 취소됨`, detail: "" },
        };
      }
      return {
        activeTask: null,
        banner: {
          kind: "error",
          message: task.error?.message ?? `${task.label} 실패`,
          detail: task.error?.detail ?? "",
        },
      };
    }),
}));
