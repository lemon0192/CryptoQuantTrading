"""UI design system tokens, workspace tabs, keyboard shortcuts, and state descriptors (P8-A)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from cryptoquanttrading.errors import ValidationError


class ThemeVariant(StrEnum):
    """Supported visual contrast themes for the research workstation UI."""

    DARK_SLATE = "dark_slate"
    LIGHT = "light"
    BEIGE = "beige"
    HIGH_CONTRAST = "high_contrast"


class WorkspaceTab(StrEnum):
    """Primary top-level research workstation sections mapped to Ctrl+1..6."""

    DATA_CATALOG = "data_catalog"
    BACKTEST = "backtest"
    CHARTS = "charts"
    RESEARCH = "research"
    BLIND_REPLAY = "blind_replay"
    PAPER_RISK = "paper_risk"

    @property
    def index(self) -> int:
        return list(WorkspaceTab).index(self)

    @property
    def label(self) -> str:
        return _TAB_META[self][0]

    @property
    def shortcut(self) -> str:
        return _TAB_META[self][1]

    @property
    def description(self) -> str:
        return _TAB_META[self][2]

    @property
    def icon_name(self) -> str:
        return _TAB_META[self][3]

    @classmethod
    def from_index(cls, index: int) -> WorkspaceTab:
        tabs = list(cls)
        if not (0 <= index < len(tabs)):
            raise ValidationError(f"workspace tab index out of range: {index}")
        return tabs[index]


_TAB_META: dict[WorkspaceTab, tuple[str, str, str, str]] = {
    WorkspaceTab.DATA_CATALOG: (
        "데이터 카탈로그",
        "Ctrl+1",
        "거래소 과거 캔들 시세(OHLCV)를 내려받고 결측 여부를 검증해 고정 스냅샷으로 저장합니다.",
        "catalog",
    ),
    WorkspaceTab.BACKTEST: (
        "전략 백테스트",
        "Ctrl+2",
        "전략과 수수료·슬리피지 조건을 설정해 과거 스냅샷 기준으로 매매 시뮬레이션을 실행합니다.",
        "backtest",
    ),
    WorkspaceTab.CHARTS: (
        "차트 · 비교",
        "Ctrl+3",
        "캔들, 매매 타점, 자산 곡선, 최대 낙폭(MDD)을 확인하고 여러 전략 성과를 비교합니다.",
        "charts",
    ),
    WorkspaceTab.RESEARCH: (
        "AI 리서치",
        "Ctrl+4",
        "실험 기록을 보관하고 팩트/루머 근거를 분리 검증한 뒤 3가지 시나리오 예측과 보고서를 생성합니다.",
        "research",
    ),
    WorkspaceTab.BLIND_REPLAY: (
        "블라인드 훈련",
        "Ctrl+5",
        "미래 가격과 종목명을 가린 채 사전 예측을 먼저 잠그고 캔들을 한 봉씩 공개하며 훈련합니다.",
        "blind",
    ),
    WorkspaceTab.PAPER_RISK: (
        "모의투자 · 안전장치",
        "Ctrl+6",
        "모의 지갑, AI 판단 모드, RiskGate 위험 차단 기록 및 비상 정지를 제어합니다.",
        "paper",
    ),
}


class UIStatusKind(StrEnum):
    """Standard asynchronous feedback states across all workspaces."""

    READY = "ready"
    LOADING = "loading"
    EMPTY = "empty"
    ERROR = "error"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class KeyboardShortcutSpec:
    """Single discoverable keyboard shortcut bound in the web workspace."""

    action_id: str
    shortcut: str
    label: str
    description: str

    def as_dict(self) -> dict[str, str]:
        return {
            "action_id": self.action_id,
            "shortcut": self.shortcut,
            "label": self.label,
            "description": self.description,
        }


DEFAULT_KEYBOARD_SHORTCUTS: tuple[KeyboardShortcutSpec, ...] = (
    *(
        KeyboardShortcutSpec(
            action_id=f"tab_{tab.value}",
            shortcut=tab.shortcut,
            label=tab.label,
            description=tab.description,
        )
        for tab in WorkspaceTab
    ),
    KeyboardShortcutSpec(
        action_id="cancel_task",
        shortcut="Esc",
        label="작업 취소 / 배너 닫기",
        description="실행 중인 백그라운드 작업을 안전하게 중단하거나 오류 알림 배너를 닫습니다.",
    ),
    KeyboardShortcutSpec(
        action_id="toggle_high_contrast",
        shortcut="Alt+H",
        label="고대비 테마 전환",
        description="시인성을 높인 흑백/고대비 접근성 테마를 켜거나 끕니다.",
    ),
    KeyboardShortcutSpec(
        action_id="zoom_in_font",
        shortcut="Ctrl+=",
        label="글자 크게",
        description="화면 전체 글자 배율을 최대 1.6배까지 키웁니다.",
    ),
    KeyboardShortcutSpec(
        action_id="zoom_out_font",
        shortcut="Ctrl+-",
        label="글자 작게",
        description="화면 전체 글자 배율을 최소 0.8배까지 줄입니다.",
    ),
    KeyboardShortcutSpec(
        action_id="step_next_bar",
        shortcut="Right",
        label="다음 봉 1개 공개",
        description="블라인드 훈련에서 예측을 잠근 뒤 다음 캔들 1개를 순차 공개합니다.",
    ),
)


MIN_FONT_SCALE = 0.8
MAX_FONT_SCALE = 1.6


def validate_font_scale(scale: float) -> float:
    """Clamp/validate finite typography zoom scale within [0.8, 1.6]."""
    if isinstance(scale, bool) or not isinstance(scale, (int, float)):
        raise ValidationError("font_scale must be numeric")
    val = float(scale)
    if not math.isfinite(val):
        raise ValidationError("font_scale must be finite")
    if val < MIN_FONT_SCALE or val > MAX_FONT_SCALE:
        raise ValidationError(
            f"font_scale must be between {MIN_FONT_SCALE} and {MAX_FONT_SCALE}"
        )
    return round(val, 2)


@dataclass(frozen=True, slots=True)
class AccessibilitySpec:
    """User accessibility configuration enforced consistently across UI controls."""

    high_contrast: bool = False
    reduce_motion: bool = False
    font_scale: float = 1.0
    screen_reader_hints: bool = True

    def __post_init__(self) -> None:
        validate_font_scale(self.font_scale)


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Visual color, contrast, typography, and spacing tokens bound into the UI."""

    variant: ThemeVariant
    background: str
    surface: str
    surface_elevated: str
    panel_soft: str
    surface_raised: str
    surface_sunken: str
    surface_hover: str
    selected_panel: str
    selected_panel_strong: str
    field_bg: str
    field_bg_alt: str
    disabled_bg: str
    border: str
    border_soft: str
    focus_ring: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_border: str
    positive: str
    positive_soft: str
    negative: str
    negative_soft: str
    warning: str
    warning_soft: str
    wait_badge: str
    danger: str
    danger_soft: str
    material_tint: str
    material_rim: str
    mono_font_family: str
    sans_font_family: str
    page_title_px: int
    section_title_px: int
    panel_title_px: int
    heading_font_px: int
    base_font_px: int
    description_font_px: int
    help_font_px: int
    weak_font_px: int
    mono_font_px: int
    spacing_xs: int
    spacing_sm: int
    spacing_md: int
    spacing_lg: int
    spacing_xl: int
    radius_px: int
    radius_control: int
    radius_button: int
    radius_dialog: int
    radius_quick_action: int
    font_scale: float

    def as_dict(self) -> dict[str, object]:
        return {
            "variant": self.variant.value,
            "is_light": self.variant in {ThemeVariant.LIGHT, ThemeVariant.BEIGE},
            "is_beige": self.variant is ThemeVariant.BEIGE,
            "is_high_contrast": self.variant is ThemeVariant.HIGH_CONTRAST,
            "background": self.background,
            "surface": self.surface,
            "surface_elevated": self.surface_elevated,
            "panel_soft": self.panel_soft,
            "surface_raised": self.surface_raised,
            "surface_sunken": self.surface_sunken,
            "surface_hover": self.surface_hover,
            "selected_panel": self.selected_panel,
            "selected_panel_strong": self.selected_panel_strong,
            "field_bg": self.field_bg,
            "field_bg_alt": self.field_bg_alt,
            "disabled_bg": self.disabled_bg,
            "border": self.border,
            "border_soft": self.border_soft,
            "focus_ring": self.focus_ring,
            "text_primary": self.text_primary,
            "text_secondary": self.text_secondary,
            "text_muted": self.text_muted,
            "text_on_accent": self.text_on_accent,
            "accent": self.accent,
            "accent_hover": self.accent_hover,
            "accent_soft": self.accent_soft,
            "accent_border": self.accent_border,
            "positive": self.positive,
            "positive_soft": self.positive_soft,
            "negative": self.negative,
            "negative_soft": self.negative_soft,
            "warning": self.warning,
            "warning_soft": self.warning_soft,
            "wait_badge": self.wait_badge,
            "danger": self.danger,
            "danger_soft": self.danger_soft,
            "material_tint": self.material_tint,
            "material_rim": self.material_rim,
            "mono_font_family": self.mono_font_family,
            "sans_font_family": self.sans_font_family,
            "page_title_px": self.page_title_px,
            "section_title_px": self.section_title_px,
            "panel_title_px": self.panel_title_px,
            "heading_font_px": self.heading_font_px,
            "base_font_px": self.base_font_px,
            "description_font_px": self.description_font_px,
            "help_font_px": self.help_font_px,
            "weak_font_px": self.weak_font_px,
            "mono_font_px": self.mono_font_px,
            "spacing_xs": self.spacing_xs,
            "spacing_sm": self.spacing_sm,
            "spacing_md": self.spacing_md,
            "spacing_lg": self.spacing_lg,
            "spacing_xl": self.spacing_xl,
            "radius_px": self.radius_px,
            "radius_control": self.radius_control,
            "radius_button": self.radius_button,
            "radius_dialog": self.radius_dialog,
            "radius_quick_action": self.radius_quick_action,
            "font_scale": self.font_scale,
        }


def theme_for_variant(
    variant: ThemeVariant = ThemeVariant.DARK_SLATE,
    *,
    font_scale: float = 1.0,
) -> ThemeTokens:
    """Return Malbit-aligned design tokens for dark, beige, white, or AAA high-contrast theme."""
    scale = validate_font_scale(font_scale)
    page_title_px = max(18, round(22 * scale))
    section_title_px = max(14, round(16 * scale))
    panel_title_px = max(13, round(15 * scale))
    heading_px = max(15, round(18 * scale))
    base_px = max(11, round(14 * scale))
    description_px = max(11, round(13 * scale))
    help_px = max(10, round(12 * scale))
    weak_px = max(10, round(11 * scale))
    mono_px = max(11, round(12 * scale))

    # Single font family names avoid Qt treating comma-separated fallbacks as literal font names.
    sans_font = "Malgun Gothic"
    mono_font = "Consolas"

    if variant is ThemeVariant.HIGH_CONTRAST:
        return ThemeTokens(
            variant=variant,
            background="#000000",
            surface="#0B0E14",
            surface_elevated="#141923",
            panel_soft="#0B0E14",
            surface_raised="#141923",
            surface_sunken="#000000",
            surface_hover="#1F2937",
            selected_panel="#172554",
            selected_panel_strong="#1E3A8A",
            field_bg="#000000",
            field_bg_alt="#0B0E14",
            disabled_bg="#1E293B",
            border="#CBD5E1",
            border_soft="#64748B",
            focus_ring="#FFD400",
            text_primary="#FFFFFF",
            text_secondary="#E2E8F0",
            text_muted="#CBD5E1",
            text_on_accent="#000000",
            accent="#00E5FF",
            accent_hover="#67E8F9",
            accent_soft="#083344",
            accent_border="#FFD400",
            positive="#00E676",
            positive_soft="#052E16",
            negative="#FF5252",
            negative_soft="#450A0A",
            warning="#FFD400",
            warning_soft="#422006",
            wait_badge="#80D8FF",
            danger="#FF1744",
            danger_soft="#450A0A",
            material_tint="#0B0E14",
            material_rim="#FFFFFF",
            mono_font_family=mono_font,
            sans_font_family=sans_font,
            page_title_px=page_title_px,
            section_title_px=section_title_px,
            panel_title_px=panel_title_px,
            heading_font_px=heading_px,
            base_font_px=base_px,
            description_font_px=description_px,
            help_font_px=help_px,
            weak_font_px=weak_px,
            mono_font_px=mono_px,
            spacing_xs=4,
            spacing_sm=8,
            spacing_md=12,
            spacing_lg=16,
            spacing_xl=20,
            radius_px=16,
            radius_control=16,
            radius_button=30,
            radius_dialog=18,
            radius_quick_action=24,
            font_scale=scale,
        )

    if variant is ThemeVariant.BEIGE:
        return ThemeTokens(
            variant=variant,
            background="#EFE7DA",
            surface="#F5EADB",
            surface_elevated="#FFFAF2",
            panel_soft="#FFFAF2",
            surface_raised="#FFFDF8",
            surface_sunken="#E7DACA",
            surface_hover="#EADCC8",
            selected_panel="#D9EEE8",
            selected_panel_strong="#B9DDD8",
            field_bg="#FFFDF8",
            field_bg_alt="#F7EEE2",
            disabled_bg="#D7CAB8",
            border="#D2BEA4",
            border_soft="#EADFCE",
            focus_ring="#2F6F73",
            text_primary="#252018",
            text_secondary="#6D6257",
            text_muted="#948575",
            text_on_accent="#FFFFFF",
            accent="#2F6F73",
            accent_hover="#3D8588",
            accent_soft="#D9EEE8",
            accent_border="#7CA8A8",
            positive="#4F7F52",
            positive_soft="#DCEBD9",
            negative="#B94A48",
            negative_soft="#F1D6D3",
            warning="#A66A2C",
            warning_soft="#F2DFC2",
            wait_badge="#2F6F73",
            danger="#B94A48",
            danger_soft="#F1D6D3",
            material_tint="#FFFAF2",
            material_rim="#D2BEA4",
            mono_font_family=mono_font,
            sans_font_family=sans_font,
            page_title_px=page_title_px,
            section_title_px=section_title_px,
            panel_title_px=panel_title_px,
            heading_font_px=heading_px,
            base_font_px=base_px,
            description_font_px=description_px,
            help_font_px=help_px,
            weak_font_px=weak_px,
            mono_font_px=mono_px,
            spacing_xs=4,
            spacing_sm=8,
            spacing_md=12,
            spacing_lg=16,
            spacing_xl=20,
            radius_px=16,
            radius_control=16,
            radius_button=30,
            radius_dialog=18,
            radius_quick_action=24,
            font_scale=scale,
        )

    if variant is ThemeVariant.LIGHT:
        return ThemeTokens(
            variant=variant,
            background="#F8F9FA",
            surface="#FFFFFF",
            surface_elevated="#FFFFFF",
            panel_soft="#FFFFFF",
            surface_raised="#FFFFFF",
            surface_sunken="#F1F3F5",
            surface_hover="#F1F3F5",
            selected_panel="#E0F2FE",
            selected_panel_strong="#BAE6FD",
            field_bg="#FFFFFF",
            field_bg_alt="#F8FAFC",
            disabled_bg="#F1F3F5",
            border="#E2E8F0",
            border_soft="#EDF2F7",
            focus_ring="#0EA5E9",
            text_primary="#0F172A",
            text_secondary="#475569",
            text_muted="#8E8E93",
            text_on_accent="#FFFFFF",
            accent="#0EA5E9",
            accent_hover="#0284C7",
            accent_soft="#E0F2FE",
            accent_border="#7DD3FC",
            positive="#207C37",
            positive_soft="#EBF9EE",
            negative="#D70015",
            negative_soft="#FFE7E6",
            warning="#C93400",
            warning_soft="#FFF0DB",
            wait_badge="#7C3AED",
            danger="#D70015",
            danger_soft="#FFE7E6",
            material_tint="#F8FAFC",
            material_rim="#FFFFFF",
            mono_font_family=mono_font,
            sans_font_family=sans_font,
            page_title_px=page_title_px,
            section_title_px=section_title_px,
            panel_title_px=panel_title_px,
            heading_font_px=heading_px,
            base_font_px=base_px,
            description_font_px=description_px,
            help_font_px=help_px,
            weak_font_px=weak_px,
            mono_font_px=mono_px,
            spacing_xs=4,
            spacing_sm=8,
            spacing_md=12,
            spacing_lg=16,
            spacing_xl=20,
            radius_px=16,
            radius_control=16,
            radius_button=30,
            radius_dialog=18,
            radius_quick_action=24,
            font_scale=scale,
        )

    return ThemeTokens(
        variant=ThemeVariant.DARK_SLATE,
        background="#101114",
        surface="#1B1C20",
        surface_elevated="#242936",
        panel_soft="#242936",
        surface_raised="#2B303D",
        surface_sunken="#14161A",
        surface_hover="#303849",
        selected_panel="#214754",
        selected_panel_strong="#173D48",
        field_bg="#2B303D",
        field_bg_alt="#181B22",
        disabled_bg="#3A3F47",
        border="#393D45",
        border_soft="#2C3037",
        focus_ring="#5EC3D0",
        text_primary="#F1F3F5",
        text_secondary="#A8ADB7",
        text_muted="#737B88",
        text_on_accent="#10161C",
        accent="#42B3C2",
        accent_hover="#63CCD8",
        accent_soft="#173D48",
        accent_border="#5EC3D0",
        positive="#49A96A",
        positive_soft="#173B28",
        negative="#DC5656",
        negative_soft="#4A1717",
        warning="#D49A3A",
        warning_soft="#433516",
        wait_badge="#A371F7",
        danger="#DC5656",
        danger_soft="#4A1717",
        material_tint="#1E242E",
        material_rim="#4B5566",
        mono_font_family=mono_font,
        sans_font_family=sans_font,
        page_title_px=page_title_px,
        section_title_px=section_title_px,
        panel_title_px=panel_title_px,
        heading_font_px=heading_px,
        base_font_px=base_px,
        description_font_px=description_px,
        help_font_px=help_px,
        weak_font_px=weak_px,
        mono_font_px=mono_px,
        spacing_xs=4,
        spacing_sm=8,
        spacing_md=12,
        spacing_lg=16,
        spacing_xl=20,
        radius_px=16,
        radius_control=16,
        radius_button=30,
        radius_dialog=18,
        radius_quick_action=24,
        font_scale=scale,
    )


@dataclass(frozen=True, slots=True)
class UIStatusState:
    """Explicit ready / loading / empty / error / cancelled state for banners."""

    kind: UIStatusKind
    message: str
    detail: str = ""
    recoverable: bool = True

    @classmethod
    def ready(cls, message: str = "준비됨 (모의투자 전용)") -> UIStatusState:
        return cls(kind=UIStatusKind.READY, message=message)

    @classmethod
    def loading(cls, message: str, *, detail: str = "") -> UIStatusState:
        return cls(kind=UIStatusKind.LOADING, message=message, detail=detail, recoverable=False)

    @classmethod
    def empty(cls, message: str, *, detail: str = "") -> UIStatusState:
        return cls(kind=UIStatusKind.EMPTY, message=message, detail=detail, recoverable=True)

    @classmethod
    def error(cls, message: str, *, detail: str = "", recoverable: bool = True) -> UIStatusState:
        return cls(
            kind=UIStatusKind.ERROR,
            message=message,
            detail=detail,
            recoverable=recoverable,
        )

    @classmethod
    def cancelled(cls, message: str = "작업이 안전하게 취소되었습니다") -> UIStatusState:
        return cls(kind=UIStatusKind.CANCELLED, message=message, recoverable=True)

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind.value,
            "message": self.message,
            "detail": self.detail,
            "recoverable": self.recoverable,
        }
