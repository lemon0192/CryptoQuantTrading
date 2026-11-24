"""Tests for P8-A design system, settings, accessibility, workers, and web UI smoke launch."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from cryptoquanttrading.cli import main as cli_main
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import StorageError, ValidationError
from cryptoquanttrading.ui import (
    DEFAULT_KEYBOARD_SHORTCUTS,
    BackgroundTaskRunner,
    ThemeVariant,
    UISettings,
    UISettingsStore,
    UIStatusKind,
    UIStatusState,
    WorkerStatus,
    WorkspaceTab,
    theme_for_variant,
    validate_font_scale,
)


def test_design_system_tokens_shortcuts_and_accessibility_bounds() -> None:
    dark = theme_for_variant(ThemeVariant.DARK_SLATE, font_scale=1.0)
    light = theme_for_variant(ThemeVariant.LIGHT, font_scale=1.0)
    beige = theme_for_variant(ThemeVariant.BEIGE, font_scale=1.0)
    hc = theme_for_variant(ThemeVariant.HIGH_CONTRAST, font_scale=1.4)

    assert dark.text_primary != hc.text_primary
    assert light.background == "#F8F9FA"
    assert beige.background == "#EFE7DA"
    assert beige.accent == "#2F6F73"
    assert beige.radius_control == 16
    assert beige.radius_quick_action == 24
    assert light.text_primary != dark.text_primary
    assert "," not in dark.sans_font_family
    assert "," not in dark.mono_font_family
    assert hc.background == "#000000"
    assert hc.base_font_px > dark.base_font_px
    assert validate_font_scale(1.234) == 1.23

    with pytest.raises(ValidationError, match="font_scale"):
        validate_font_scale(0.5)
    with pytest.raises(ValidationError, match="font_scale"):
        validate_font_scale(2.0)

    shortcuts = {s.shortcut for s in DEFAULT_KEYBOARD_SHORTCUTS}
    assert {"Ctrl+1", "Ctrl+6", "Esc", "Alt+H", "Ctrl+=", "Ctrl+-", "Right"} <= shortcuts
    assert UIStatusState.error("bad input", detail="field x").kind is UIStatusKind.ERROR


def test_ui_settings_store_no_implicit_writes_roundtrip_and_safety_checks(
    tmp_path: Path,
) -> None:
    store = UISettingsStore(tmp_path / "ui_dir")
    assert not store.path.exists()

    default_loaded = store.load()
    assert default_loaded == UISettings()
    assert not (tmp_path / "ui_dir").exists()

    custom = UISettings(
        theme_variant=ThemeVariant.HIGH_CONTRAST,
        font_scale=1.3,
        reduce_motion=True,
        active_tab=WorkspaceTab.BLIND_REPLAY,
        sidebar_collapsed=True,
    )
    saved_path = store.save(custom)
    assert saved_path.exists()
    assert store.load() == custom

    with pytest.raises(ValidationError, match="forbidden live/credential"):
        UISettings.from_mapping({"api_key": "secret"})
    with pytest.raises(ValidationError, match="simulation_only"):
        UISettings(simulation_only=False)

    store.path.write_text("{corrupt-json", encoding="utf-8")
    with pytest.raises(StorageError, match="failed reading"):
        store.load()
    fallback, warning = store.load_or_default()
    assert fallback == UISettings()
    assert warning is not None


def test_background_worker_runs_off_main_thread_and_cancels_cooperatively() -> None:
    runner = BackgroundTaskRunner(max_workers=2)
    main_tid = threading.get_ident()
    progress_events: list[int] = []
    seen_tids: list[int] = []

    def _work(token, report):
        seen_tids.append(threading.get_ident())
        for step in range(1, 5):
            token.raise_if_cancelled()
            report(step, 4, f"step {step}")
        return {"ok": True}

    task_id = runner.submit(
        "SampleCompute",
        _work,
        on_progress=lambda p: progress_events.append(p.percent),
    )
    res = runner.wait(task_id, timeout=3.0)
    assert res.status is WorkerStatus.SUCCEEDED
    assert res.value == {"ok": True}
    assert seen_tids and seen_tids[0] != main_tid
    assert progress_events == [25, 50, 75, 100]

    started = threading.Event()

    def _long_task(token, report):
        started.set()
        while not token.is_cancelled:
            time.sleep(0.01)
        token.raise_if_cancelled()

    cancel_id = runner.submit("LongBacktest", _long_task)
    assert started.wait(timeout=2.0)
    assert runner.cancel(cancel_id) is True
    cancel_res = runner.wait(cancel_id, timeout=3.0)
    assert cancel_res.status is WorkerStatus.CANCELLED
    runner.shutdown(wait=True)


def test_web_ui_smoke_launch_and_cli_entrypoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cryptoquanttrading.web.server import launch_web_ui

    cfg = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    monkeypatch.setenv("CQT_DATA_DIR", str(cfg.data_dir))
    monkeypatch.setenv("CQT_LOG_DIR", str(cfg.log_dir))

    assert launch_web_ui(cfg, smoke_test=True) == 0
    assert cli_main(["ui", "--smoke"]) == 0
