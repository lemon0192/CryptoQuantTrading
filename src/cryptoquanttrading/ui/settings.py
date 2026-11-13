"""Atomic local persistence for research UI preferences (P8-A)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptoquanttrading.errors import StorageError, ValidationError
from cryptoquanttrading.ui.design_system import (
    ThemeVariant,
    WorkspaceTab,
    validate_font_scale,
)

_FORBIDDEN_SETTING_KEYS = frozenset(
    {"api_key", "api_secret", "secret_key", "private_key", "live_trading_enabled"}
)


@dataclass(frozen=True, slots=True)
class UISettings:
    """Validated user preferences isolated from live-trading configuration."""

    theme_variant: ThemeVariant = ThemeVariant.DARK_SLATE
    font_scale: float = 1.0
    high_contrast: bool = False
    reduce_motion: bool = False
    active_tab: WorkspaceTab = WorkspaceTab.DATA_CATALOG
    sidebar_collapsed: bool = False
    simulation_only: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.theme_variant, ThemeVariant):
            raise ValidationError("theme_variant must be a ThemeVariant")
        if not isinstance(self.active_tab, WorkspaceTab):
            raise ValidationError("active_tab must be a WorkspaceTab")
        scale = validate_font_scale(self.font_scale)
        object.__setattr__(self, "font_scale", scale)
        if self.simulation_only is not True:
            raise ValidationError("simulation_only must remain True in UI settings")
        effective_high_contrast = (
            self.high_contrast or self.theme_variant is ThemeVariant.HIGH_CONTRAST
        )
        effective_variant = (
            ThemeVariant.HIGH_CONTRAST
            if effective_high_contrast
            else (
                ThemeVariant.DARK_SLATE
                if self.theme_variant is ThemeVariant.HIGH_CONTRAST
                else self.theme_variant
            )
        )
        object.__setattr__(self, "high_contrast", effective_high_contrast)
        object.__setattr__(self, "theme_variant", effective_variant)

    def as_dict(self) -> dict[str, object]:
        return {
            "theme_variant": self.theme_variant.value,
            "font_scale": self.font_scale,
            "high_contrast": self.high_contrast,
            "reduce_motion": self.reduce_motion,
            "active_tab": self.active_tab.value,
            "sidebar_collapsed": self.sidebar_collapsed,
            "simulation_only": True,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> UISettings:
        if not isinstance(payload, dict):
            raise ValidationError("ui_settings payload must be a JSON object")
        for forbidden in _FORBIDDEN_SETTING_KEYS:
            if forbidden in payload:
                if forbidden == "live_trading_enabled" and payload[forbidden] is False:
                    continue
                raise ValidationError(f"forbidden live/credential setting '{forbidden}'")

        theme_raw = payload.get("theme_variant", ThemeVariant.DARK_SLATE.value)
        high_contrast = bool(payload.get("high_contrast", False))
        try:
            variant = ThemeVariant(str(theme_raw))
        except ValueError as exc:
            raise ValidationError(f"unsupported theme_variant: {theme_raw!r}") from exc
        if high_contrast:
            variant = ThemeVariant.HIGH_CONTRAST

        tab_raw = payload.get("active_tab", WorkspaceTab.DATA_CATALOG.value)
        try:
            active_tab = WorkspaceTab(str(tab_raw))
        except ValueError as exc:
            raise ValidationError(f"unsupported active_tab: {tab_raw!r}") from exc

        return cls(
            theme_variant=variant,
            font_scale=validate_font_scale(float(payload.get("font_scale", 1.0))),
            high_contrast=variant is ThemeVariant.HIGH_CONTRAST,
            reduce_motion=bool(payload.get("reduce_motion", False)),
            active_tab=active_tab,
            sidebar_collapsed=bool(payload.get("sidebar_collapsed", False)),
            simulation_only=True,
        )


class UISettingsStore:
    """No-implicit-writes local JSON persistence for UISettings."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._path = self._data_dir / "ui_settings.json"

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> UISettings:
        """Load persisted UI settings or return defaults when not yet created."""
        if not self._path.exists():
            return UISettings()
        try:
            raw = self._path.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError(f"failed reading UI settings from {self._path}: {exc}") from exc
        return UISettings.from_mapping(payload)

    def load_or_default(self) -> tuple[UISettings, str | None]:
        """Load settings safely, falling back to defaults with warning if corrupted."""
        try:
            return self.load(), None
        except (StorageError, ValidationError) as exc:
            return UISettings(), str(exc)

    def save(self, settings: UISettings) -> Path:
        """Atomically persist UI settings to disk."""
        if not isinstance(settings, UISettings):
            raise ValidationError("settings must be a UISettings instance")
        self._data_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".json.tmp")
        try:
            encoded = json.dumps(settings.as_dict(), indent=2, ensure_ascii=False)
            tmp_path.write_text(encoded, encoding="utf-8")
            os.replace(tmp_path, self._path)
        except OSError as exc:
            raise StorageError(f"failed writing UI settings to {self._path}: {exc}") from exc
        return self._path
