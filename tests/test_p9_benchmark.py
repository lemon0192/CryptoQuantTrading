"""Tests for P9-C reproducible scale, RAM, disk, and chart downsampling benchmark."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cryptoquanttrading.domain.models import Timeframe
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.release import ScaleBenchmarkReport, run_scale_benchmark


def test_p9c_scale_benchmark_10k_bars_and_report_exports(tmp_path: Path) -> None:
    report = run_scale_benchmark(
        tmp_path / "bench_ws",
        bar_count=10_000,
        timeframe=Timeframe.MINUTE_15,
        max_chart_bars=480,
    )

    assert isinstance(report, ScaleBenchmarkReport)
    assert report.bar_count == 10_000
    assert report.timeframe == "15m"
    assert report.rendered_candle_count <= 480
    assert report.rendered_equity_points <= 480
    assert report.rendered_candle_count > 0
    assert report.rendered_equity_points > 0
    assert report.total_elapsed_ms > 0
    assert report.peak_memory_kib > 0
    assert report.workspace_disk_bytes > 0
    assert report.sqlite_disk_bytes > 0
    assert report.parquet_disk_bytes > 0
    assert report.bytes_per_bar > 0

    stage_names = [stage.stage for stage in report.stages]
    assert stage_names == [
        "synthetic_candles",
        "sqlite_ingest",
        "parquet_snapshot_build",
        "duckdb_window_query",
        "parquet_full_load",
        "backtest_and_report",
        "chart_downsample",
    ]
    for stage in report.stages:
        assert stage.elapsed_ms > 0
        assert stage.throughput_items_per_sec > 0
        assert stage.peak_traced_kib >= 0

    parsed = json.loads(report.to_json())
    assert parsed["bar_count"] == 10_000
    assert len(parsed["stages"]) == 7

    md = report.to_markdown()
    assert "Scale Benchmark Baseline" in md
    assert "chart_downsample" in md

    json_file, md_file = report.write_report_files(tmp_path / "artifacts")
    assert json_file.is_file()
    assert md_file.is_file()
    assert json.loads(json_file.read_text(encoding="utf-8"))["bar_count"] == 10_000


def test_p9c_benchmark_rejects_invalid_bounds(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        run_scale_benchmark(tmp_path / "bad_bars", bar_count=50)
    with pytest.raises(ValidationError):
        run_scale_benchmark(tmp_path / "bad_chart", bar_count=120, max_chart_bars=5)
