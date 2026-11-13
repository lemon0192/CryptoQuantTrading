"""Pytest session guardrails for CI and storage dependency verification."""

from __future__ import annotations

import os

import pytest


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Fail the run when storage dependencies are required and any test was skipped."""
    if os.environ.get("CQT_REQUIRE_STORAGE_DEPS") != "1" or exitstatus != 0:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None and reporter.stats.get("skipped"):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(
    terminalreporter: object, exitstatus: int, config: pytest.Config
) -> None:
    """Emit a clear reason when strict dependency gating rejects skipped tests."""
    del exitstatus, config
    if os.environ.get("CQT_REQUIRE_STORAGE_DEPS") != "1":
        return
    stats = getattr(terminalreporter, "stats", {})
    if stats.get("skipped"):
        terminalreporter.write_sep(  # type: ignore[attr-defined]
            "=",
            "ERROR: skipped tests are forbidden when CQT_REQUIRE_STORAGE_DEPS=1",
            red=True,
        )
