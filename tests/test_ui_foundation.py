"""Tests for P8-A QML design system, settings, accessibility, workers, and live Qt bridge."""

from __future__ import annotations

import os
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


def _require_qt() -> tuple[object, object, object]:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QCoreApplication, QObject
        from PySide6.QtGui import QGuiApplication
    except ImportError as exc:
        if os.environ.get("CQT_REQUIRE_UI_DEPS") == "1":
            pytest.fail(f"PySide6-Essentials is required when CQT_REQUIRE_UI_DEPS=1: {exc}")
        pytest.skip(f"PySide6-Essentials not installed: {exc}")
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(["pytest-ui"])
    return app, QCoreApplication, QObject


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


def test_qml_engine_loads_main_window_shortcuts_worker_and_cli_smoke(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, qcore, qobject = _require_qt()
    from cryptoquanttrading.ui.bridge import (
        ResearchAppController,
        create_qml_engine,
        launch_ui,
    )

    cfg = AppConfig(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    ctrl = ResearchAppController(config=cfg)
    engine, _ = create_qml_engine(config=cfg, controller=ctrl)
    try:
        roots = engine.rootObjects()
        assert len(roots) == 1
        win = roots[0]

        assert ctrl.liveTradingEnabled is False
        sim_badge = win.findChild(qobject, "simulationOnlyBadge")
        stack = win.findChild(qobject, "workspaceStack")
        assert sim_badge is not None
        assert stack is not None
        assert stack.property("currentIndex") == 0

        # Switch tab, Malbit beige theme & accessibility settings via controller slots -> verifies QML bindings & persistence
        assert win.findChild(qobject, "highContrastButton") is not None
        assert win.findChild(qobject, "themeBeigeButton") is not None
        assert win.findChild(qobject, "quickActionsButton") is not None
        assert win.findChild(qobject, "fontDecreaseButton") is not None
        assert win.findChild(qobject, "fontIncreaseButton") is not None
        assert win.findChild(qobject, "reduceMotionCheck") is not None

        ctrl.setThemeVariant("beige")
        qcore.processEvents()
        assert ctrl.themeVariant == "beige"
        assert ctrl.themeTokens["is_beige"] is True
        assert ctrl.themeTokens["background"] == "#EFE7DA"

        ctrl.selectTab(WorkspaceTab.BLIND_REPLAY.index)
        ctrl.toggleHighContrast()
        ctrl.adjustFontScale(0.2)
        qcore.processEvents()

        assert stack.property("currentIndex") == WorkspaceTab.BLIND_REPLAY.index
        assert ctrl.highContrast is True
        assert ctrl.fontScale == 1.2

        reloaded = UISettingsStore(cfg.data_dir).load()
        assert reloaded.active_tab is WorkspaceTab.BLIND_REPLAY
        assert reloaded.high_contrast is True
        assert reloaded.font_scale == 1.2

        # Run non-blocking background worker via controller and verify state marshalling
        done_values: list[object] = []
        ctrl.run_async_task(
            "VerifyWorker",
            lambda _tok, rep: (rep(1, 1, "done"), 42)[1],
            on_success=done_values.append,
        )
        deadline = time.monotonic() + 3.0
        while not done_values and time.monotonic() < deadline:
            qcore.processEvents()
            time.sleep(0.01)
        assert done_values == [42]
        assert ctrl.busy is False
        assert ctrl.statusKind == UIStatusKind.READY.value

        ctrl.reportError("Simulated failure", "detail text")
        assert ctrl.statusKind == UIStatusKind.ERROR.value
        ctrl.clearStatus()
        assert ctrl.statusKind == UIStatusKind.READY.value
    finally:
        ctrl.shutdown()
        del engine

    import cryptoquanttrading.ui.bridge as ui_bridge

    seen_visibility: list[bool] = []
    captured_windows: list[object] = []
    orig_create = ui_bridge.create_qml_engine
    orig_process = ui_bridge.QCoreApplication.processEvents

    def _spy_create(**kwargs):
        eng, ctrl_obj = orig_create(**kwargs)
        captured_windows.append(eng.rootObjects()[0])
        return eng, ctrl_obj

    def _spy_process(*args, **kwargs):
        res = orig_process(*args, **kwargs)
        if captured_windows:
            seen_visibility.append(bool(captured_windows[-1].property("visible")))
        return res

    monkeypatch.setattr(ui_bridge, "create_qml_engine", _spy_create)
    monkeypatch.setattr(ui_bridge.QCoreApplication, "processEvents", _spy_process)

    monkeypatch.setenv("CQT_DATA_DIR", str(cfg.data_dir))
    monkeypatch.setenv("CQT_LOG_DIR", str(cfg.log_dir))
    assert launch_ui(cfg, smoke_test=True) == 0
    assert seen_visibility[-1] is False
    assert launch_ui(cfg, smoke_test=False) == 0
    assert seen_visibility[-1] is True
    assert cli_main(["ui", "--smoke"]) == 0
    assert seen_visibility[-1] is False
