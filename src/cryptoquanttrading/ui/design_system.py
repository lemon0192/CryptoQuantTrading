"""UI design system tokens, workspace tabs, keyboard shortcuts, and state descriptors (P8-A)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from cryptoquanttrading.errors import ValidationError


class ThemeVariant(StrEnum):
    """Supported visual contrast themes for desktop QML workstation."""

    DARK_SLATE = "dark_slate"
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

    @classmethod
    def from_index(cls, index: int) -> WorkspaceTab:
        tabs = list(cls)
        if not (0 <= index < len(tabs)):
            raise ValidationError(f"workspace tab index out of range: {index}")
        return tabs[index]


_TAB_META: dict[WorkspaceTab, tuple[str, str, str]] = {
    WorkspaceTab.DATA_CATALOG: (
        "Data Catalog",
        "Ctrl+1",
        "Collect OHLCV data, inspect completeness quality, and manage immutable snapshots",
    ),
    WorkspaceTab.BACKTEST: (
        "Backtest",
        "Ctrl+2",
        "Select registered strategies, configure fees/slippage, and run background backtests",
    ),
    WorkspaceTab.CHARTS: (
        "Charts & Compare",
        "Ctrl+3",
        "GPU viewport candles, trade markers, equity curves, drawdown, and strategy comparison",
    ),
    WorkspaceTab.RESEARCH: (
        "Research & AI",
        "Ctrl+4",
        "Experiment lineage, evidence ledger, scenario locks, forecasts, and report exports",
    ),
    WorkspaceTab.BLIND_REPLAY: (
        "Blind Replay",
        "Ctrl+5",
        "Causal bar-by-bar reveal with hidden future axis bounds and pre-reveal forecast lock",
    ),
    WorkspaceTab.PAPER_RISK: (
        "Paper & RiskGate",
        "Ctrl+6",
        "Simulated wallet, AI coordinator mode, RiskGate vetoes, and connection health monitor",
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
    """Single discoverable keyboard shortcut bound in Main.qml."""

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
        label="Cancel Task / Dismiss Error",
        description="Cooperatively cancel the running background task or reset error banners",
    ),
    KeyboardShortcutSpec(
        action_id="toggle_high_contrast",
        shortcut="Alt+H",
        label="High Contrast",
        description="Toggle high-contrast accessibility palette",
    ),
    KeyboardShortcutSpec(
        action_id="zoom_in_font",
        shortcut="Ctrl+=",
        label="Increase Font Scale",
        description="Increase UI typography scale up to 1.6x",
    ),
    KeyboardShortcutSpec(
        action_id="zoom_out_font",
        shortcut="Ctrl+-",
        label="Decrease Font Scale",
        description="Decrease UI typography scale down to 0.8x",
    ),
    KeyboardShortcutSpec(
        action_id="step_next_bar",
        shortcut="Right",
        label="Advance One Bar",
        description="Advance Blind Replay by one closed bar after forecast lock",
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
    """User accessibility configuration enforced consistently across QML controls."""

    high_contrast: bool = False
    reduce_motion: bool = False
    font_scale: float = 1.0
    screen_reader_hints: bool = True

    def __post_init__(self) -> None:
        validate_font_scale(self.font_scale)


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Visual color, contrast, typography, and spacing tokens bound into Theme.qml."""

    variant: ThemeVariant
    background: str
    surface: str
    surface_elevated: str
    border: str
    focus_ring: str
    text_primary: str
    text_secondary: str
    accent: str
    positive: str
    negative: str
    warning: str
    wait_badge: str
    danger: str
    mono_font_family: str
    sans_font_family: str
    base_font_px: int
    heading_font_px: int
    mono_font_px: int
    spacing_sm: int
    spacing_md: int
    spacing_lg: int
    radius_px: int
    font_scale: float

    def as_dict(self) -> dict[str, object]:
        return {
            "variant": self.variant.value,
            "background": self.background,
            "surface": self.surface,
            "surface_elevated": self.surface_elevated,
            "border": self.border,
            "focus_ring": self.focus_ring,
            "text_primary": self.text_primary,
            "text_secondary": self.text_secondary,
            "accent": self.accent,
            "positive": self.positive,
            "negative": self.negative,
            "warning": self.warning,
            "wait_badge": self.wait_badge,
            "danger": self.danger,
            "mono_font_family": self.mono_font_family,
            "sans_font_family": self.sans_font_family,
            "base_font_px": self.base_font_px,
            "heading_font_px": self.heading_font_px,
            "mono_font_px": self.mono_font_px,
            "spacing_sm": self.spacing_sm,
            "spacing_md": self.spacing_md,
            "spacing_lg": self.spacing_lg,
            "radius_px": self.radius_px,
            "font_scale": self.font_scale,
        }


def theme_for_variant(
    variant: ThemeVariant = ThemeVariant.DARK_SLATE,
    *,
    font_scale: float = 1.0,
) -> ThemeTokens:
    """Return concrete design tokens for dark slate or AAA high-contrast theme."""
    scale = validate_font_scale(font_scale)
    base_px = max(11, round(13 * scale))
    heading_px = max(14, round(18 * scale))
    mono_px = max(11, round(12 * scale))

    if variant is ThemeVariant.HIGH_CONTRAST:
        return ThemeTokens(
            variant=variant,
            background="#000000",
            surface="#0B0E14",
            surface_elevated="#141923",
            border="#8FA3BF",
            focus_ring="#FFD400",
            text_primary="#FFFFFF",
            text_secondary="#E2E8F0",
            accent="#00E5FF",
            positive="#00E676",
            negative="#FF5252",
            warning="#FFD400",
            wait_badge="#80D8FF",
            danger="#FF1744",
            mono_font_family="Consolas, Cascadia Mono, monospace",
            sans_font_family="Segoe UI, Noto Sans KR, sans-serif",
            base_font_px=base_px,
            heading_font_px=heading_px,
            mono_font_px=mono_px,
            spacing_sm=8,
            spacing_md=14,
            spacing_lg=22,
            radius_px=6,
            font_scale=scale,
        )

    return ThemeTokens(
        variant=ThemeVariant.DARK_SLATE,
        background="#0D1117",
        surface="#161B22",
        surface_elevated="#21262D",
        border="#30363D",
        focus_ring="#58A6FF",
        text_primary="#E6EDF3",
        text_secondary="#8B949E",
        accent="#58A6FF",
        positive="#2EA043",
        negative="#F85149",
        warning="#D29922",
        wait_badge="#A371F7",
        danger="#DA3633",
        mono_font_family="Cascadia Mono, Consolas, monospace",
        sans_font_family="Segoe UI, Noto Sans KR, sans-serif",
        base_font_px=base_px,
        heading_font_px=heading_px,
        mono_font_px=mono_px,
        spacing_sm=8,
        spacing_md=14,
        spacing_lg=20,
        radius_px=6,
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
    def ready(cls, message: str = "Ready (Simulation Only)") -> UIStatusState:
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
    def cancelled(cls, message: str = "Task cancelled safely") -> UIStatusState:
        return cls(kind=UIStatusKind.CANCELLED, message=message, recoverable=True)

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind.value,
            "message": self.message,
            "detail": self.detail,
            "recoverable": self.recoverable,
        }
