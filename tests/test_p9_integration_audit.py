"""Tests for P9-A full-pipeline regression, golden parity, anti-lookahead, and AST audit."""

from __future__ import annotations

from pathlib import Path

from cryptoquanttrading.release.integrity_audit import (
    audit_codebase_invariants,
    run_end_to_end_pipeline_audit,
)


def test_p9a_codebase_ast_purity_and_live_order_prohibition() -> None:
    report = audit_codebase_invariants()
    assert report.checked_files >= 30
    assert report.findings == ()
    assert report.simulation_safety_verified is True
    assert report.passed is True


def test_p9a_end_to_end_pipeline_audit_reproducibility_and_parity(tmp_path: Path) -> None:
    first = run_end_to_end_pipeline_audit(tmp_path / "run_1", include_ui_vms=True)
    second = run_end_to_end_pipeline_audit(tmp_path / "run_2", include_ui_vms=True)

    assert first.lookahead_past_signals_identical is True
    assert first.strict_vs_theoretical_checked is True
    assert first.blind_replay_lock_verified is True
    assert first.paper_restart_dedup_verified is True
    assert first.ui_vm_parity_verified is True
    assert first.live_trading_enabled is False

    assert first.snapshot_id == second.snapshot_id
    assert first.backtest_final_equity == second.backtest_final_equity
    assert first.report_cumulative_return == second.report_cumulative_return
    assert first.experiment_digest == second.experiment_digest
