"""Headless UI ViewModels, design tokens, and settings for the web UI."""

from __future__ import annotations

from cryptoquanttrading.ui.backtest_vm import (
    BacktestRunConfig,
    BacktestRunOutput,
    BacktestViewModel,
    parse_parameter_text,
)
from cryptoquanttrading.ui.blind_replay_vm import BlindReplayFrameState, BlindReplayViewModel
from cryptoquanttrading.ui.catalog_vm import DataCatalogViewModel, SnapshotSummaryRow
from cryptoquanttrading.ui.chart_viewport import (
    ChartFrame,
    RenderCandle,
    RenderMarker,
    RenderPoint,
    build_chart_frame,
    build_strategy_comparison_rows,
    downsample_lttb,
    downsample_ohlc,
    frame_from_backtest_output,
)
from cryptoquanttrading.ui.design_system import (
    DEFAULT_KEYBOARD_SHORTCUTS,
    MAX_FONT_SCALE,
    MIN_FONT_SCALE,
    AccessibilitySpec,
    KeyboardShortcutSpec,
    ThemeTokens,
    ThemeVariant,
    UIStatusKind,
    UIStatusState,
    WorkspaceTab,
    theme_for_variant,
    validate_font_scale,
)
from cryptoquanttrading.ui.paper_vm import PaperRiskViewModel
from cryptoquanttrading.ui.research_vm import AnalysisRunResult, ResearchViewModel
from cryptoquanttrading.ui.settings import UISettings, UISettingsStore
from cryptoquanttrading.ui.workers import (
    BackgroundTaskRunner,
    CancellationToken,
    TaskCancelledError,
    WorkerProgress,
    WorkerResult,
    WorkerStatus,
)

__all__ = [
    "AccessibilitySpec",
    "AnalysisRunResult",
    "BacktestRunConfig",
    "BacktestRunOutput",
    "BacktestViewModel",
    "BlindReplayFrameState",
    "BlindReplayViewModel",
    "BackgroundTaskRunner",
    "CancellationToken",
    "ChartFrame",
    "DEFAULT_KEYBOARD_SHORTCUTS",
    "DataCatalogViewModel",
    "KeyboardShortcutSpec",
    "MAX_FONT_SCALE",
    "MIN_FONT_SCALE",
    "PaperRiskViewModel",
    "RenderCandle",
    "RenderMarker",
    "RenderPoint",
    "ResearchViewModel",
    "SnapshotSummaryRow",
    "TaskCancelledError",
    "ThemeTokens",
    "ThemeVariant",
    "UISettings",
    "UISettingsStore",
    "UIStatusKind",
    "UIStatusState",
    "WorkerProgress",
    "WorkerResult",
    "WorkerStatus",
    "WorkspaceTab",
    "build_chart_frame",
    "build_strategy_comparison_rows",
    "downsample_lttb",
    "downsample_ohlc",
    "frame_from_backtest_output",
    "parse_parameter_text",
    "theme_for_variant",
    "validate_font_scale",
]
