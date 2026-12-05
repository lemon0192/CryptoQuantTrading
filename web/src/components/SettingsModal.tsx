import { useEffect } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { ThemeVariant, UISettingsPayload } from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

const THEME_OPTIONS: Array<{
  value: ThemeVariant;
  label: string;
  hint: string;
  bg: string;
  accent: string;
}> = [
  {
    value: "dark_slate",
    label: "다크 슬레이트",
    hint: "차분한 어두운 화면 (기본값)",
    bg: "#0d1420",
    accent: "#38bdf8",
  },
  {
    value: "light",
    label: "라이트 모드",
    hint: "깔끔한 밝은 배경 · 낮 시간 작업용",
    bg: "#ffffff",
    accent: "#0284c7",
  },
  {
    value: "beige",
    label: "베이지 페이퍼",
    hint: "눈부심이 적은 따뜻한 종이 색감",
    bg: "#f3ede2",
    accent: "#0e6b82",
  },
  {
    value: "high_contrast",
    label: "고대비 모드",
    hint: "글자와 테두리가 또렷한 화면",
    bg: "#000000",
    accent: "#38bdf8",
  },
];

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

  useEffect(() => {
    if (!open) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, setOpen]);

  if (!open) return null;

  const updateTheme = (variant: ThemeVariant) => {
    mutation.mutate({
      theme_variant: variant,
      high_contrast: variant === "high_contrast",
    });
  };

  const shortcuts = [
    { keys: "Ctrl + 1", label: "집무실 브리핑 보드 (VIP 결재판)" },
    { keys: "Ctrl + 2", label: "제1·2본부 · 차트 및 이상 매매 감시실" },
    { keys: "Ctrl + 3", label: "제3·4·5본부 · 발언 해독 및 첩보 검증실" },
    { keys: "Ctrl + 4", label: "비서실장실 · 미래 3대 시나리오 및 문답" },
    { keys: "Ctrl + 6", label: "API 연결 설정" },
    { keys: "Alt + H", label: "고대비 모드 바로 켜기 / 끄기" },
    { keys: "Ctrl + = / -", label: "화면 글자 크기 키우기 / 줄이기" },
    { keys: "Esc", label: "설정창 또는 자료 받기 상태 창 닫기" },
  ];

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="화면 · 접근성 설정"
      onClick={(e) => {
        if (e.target === e.currentTarget) setOpen(false);
      }}
    >
      <div className="modal-card">
        <div className="panel-header" style={{ marginBottom: 0 }}>
          <div>
            <h2 className="panel-title">화면 · 접근성 설정</h2>
            <p className="panel-subtitle">선택한 테마와 글자 크기는 이 컴퓨터에 저장되어 다음에 열 때도 그대로 유지됩니다.</p>
          </div>
          <button type="button" className="btn btn-sm" onClick={() => setOpen(false)}>
            닫기
          </button>
        </div>

        <Link className="btn" to="/settings/connections" onClick={() => setOpen(false)}>API 연결 설정 열기</Link>

        <div className="field">
          <label htmlFor="theme-select">색상 테마 고르기</label>
          <div className="theme-swatch-grid" role="group" aria-label="색상 테마 빠른 선택">
            {THEME_OPTIONS.map((t) => {
              const active = settings.theme_variant === t.value;
              return (
                <button
                  key={t.value}
                  type="button"
                  className={`theme-swatch-btn ${active ? "active" : ""}`}
                  onClick={() => updateTheme(t.value)}
                >
                  <span
                    className="swatch-dot"
                    style={{
                      background: `linear-gradient(135deg, ${t.bg} 55%, ${t.accent} 55%)`,
                    }}
                  />
                  <div>
                    <div style={{ fontWeight: 700, fontSize: "0.86rem" }}>{t.label}</div>
                    <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>{t.hint}</div>
                  </div>
                </button>
              );
            })}
          </div>
          <select
            id="theme-select"
            aria-label="색상 테마"
            className="select"
            style={{ marginTop: 6 }}
            value={settings.theme_variant}
            onChange={(e) => updateTheme(e.target.value as ThemeVariant)}
          >
            {THEME_OPTIONS.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="font-scale-range">
            글자 크기 조절:{" "}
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
          <span className="field-hint">단축키 Ctrl + (= / -)로도 언제든 글자 크기를 키우거나 줄일 수 있어요.</span>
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
          <span>고대비 모드 바로 켜기 (단축키 Alt+H)</span>
        </label>

        <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <input
            type="checkbox"
            checked={settings.reduce_motion}
            onChange={(e) => mutation.mutate({ reduce_motion: e.target.checked })}
          />
          <span>화면 움직임 줄이기 (전환 애니메이션 끄기)</span>
        </label>

        {shortcuts.length > 0 ? (
          <div className="panel-soft" style={{ padding: "10px 12px" }}>
            <div style={{ fontSize: "0.82rem", fontWeight: 700, marginBottom: 6 }}>
              알아두면 편한 키보드 단축키
            </div>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "auto 1fr",
                gap: "4px 12px",
                fontSize: "0.78rem",
              }}
            >
              {shortcuts.slice(0, 8).map((s) => (
                <div key={s.keys} style={{ display: "contents" }}>
                  <span className="num pill" style={{ padding: "1px 6px" }}>
                    {s.keys}
                  </span>
                  <span className="secondary">{s.label}</span>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
