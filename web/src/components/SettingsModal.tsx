import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { ThemeVariant, UISettingsPayload } from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

export function SettingsModal() {
  const open = useWorkspaceStore((s) => s.settingsOpen);
  const setOpen = useWorkspaceStore((s) => s.setSettingsOpen);
  const settings = useWorkspaceStore((s) => s.settings);
  const setSettings = useWorkspaceStore((s) => s.setSettings);
  const setBanner = useWorkspaceStore((s) => s.setBanner);
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: (patch: Partial<UISettingsPayload>) => api.putSettings(patch),
    onSuccess: (updated) => {
      setSettings(updated);
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (err: Error & { detail?: string }) => {
      setBanner({
        kind: "error",
        message: err.message,
        detail: err.detail ?? "",
      });
    },
  });

  if (!open) return null;

  const updateTheme = (variant: ThemeVariant) => {
    mutation.mutate({
      theme_variant: variant,
      high_contrast: variant === "high_contrast",
    });
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="화면 · 접근성 설정"
    >
      <div className="modal-card">
        <div className="panel-header" style={{ marginBottom: 0 }}>
          <h2 className="panel-title">화면 · 접근성 설정</h2>
          <button type="button" className="btn" onClick={() => setOpen(false)}>
            닫기
          </button>
        </div>

        <div className="field">
          <label htmlFor="theme-select">색상 테마</label>
          <select
            id="theme-select"
            className="select"
            value={settings.theme_variant}
            onChange={(e) => updateTheme(e.target.value as ThemeVariant)}
          >
            <option value="dark_slate">다크 슬레이트 (기본 터미널)</option>
            <option value="light">라이트 모드</option>
            <option value="high_contrast">고대비 (접근성 강조)</option>
          </select>
        </div>

        <div className="field">
          <label htmlFor="font-scale-range">
            글꼴 크기 배율:{" "}
            <span className="num">{Math.round(settings.font_scale * 100)}%</span>
          </label>
          <input
            id="font-scale-range"
            type="range"
            min={0.8}
            max={1.6}
            step={0.05}
            value={settings.font_scale}
            onChange={(e) => mutation.mutate({ font_scale: Number(e.target.value) })}
          />
        </div>

        <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <input
            type="checkbox"
            checked={settings.high_contrast}
            onChange={(e) =>
              mutation.mutate({
                high_contrast: e.target.checked,
                theme_variant: e.target.checked ? "high_contrast" : "dark_slate",
              })
            }
          />
          <span>고대비 모드 사용</span>
        </label>

        <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <input
            type="checkbox"
            checked={settings.reduce_motion}
            onChange={(e) => mutation.mutate({ reduce_motion: e.target.checked })}
          />
          <span>모션 줄이기 (애니메이션 비활성화)</span>
        </label>
      </div>
    </div>
  );
}
