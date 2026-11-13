"""Reproducible CPU, memory, disk, and chart downsampling scale benchmark (P9-C)."""

from __future__ import annotations

import json
import os
import platform
import sys
import time
import tracemalloc
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.release.integrity_audit import (
    DeterministicBatchSource,
    build_deterministic_candles,
)
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import (
    create_snapshot,
    load_snapshot_candles,
    query_snapshot,
)
from cryptoquanttrading.ui.backtest_vm import BacktestRunConfig, BacktestViewModel
from cryptoquanttrading.ui.chart_viewport import frame_from_backtest_output


@dataclass(frozen=True, slots=True)
class BenchmarkStageResult:
    """Measured wall-clock time, throughput, and peak allocation for one stage."""

    stage: str
    items_processed: int
    elapsed_ms: float
    throughput_items_per_sec: float
    peak_traced_kib: float

    def as_dict(self) -> dict[str, object]:
        return {
            "stage": self.stage,
            "items_processed": self.items_processed,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "throughput_items_per_sec": round(self.throughput_items_per_sec, 2),
            "peak_traced_kib": round(self.peak_traced_kib, 2),
        }


@dataclass(frozen=True, slots=True)
class ScaleBenchmarkReport:
    """Full resource and latency baseline across storage, backtest, and UI viewport."""

    bar_count: int
    timeframe: str
    max_chart_bars: int
    rendered_candle_count: int
    rendered_equity_points: int
    total_elapsed_ms: float
    peak_memory_kib: float
    workspace_disk_bytes: int
    sqlite_disk_bytes: int
    parquet_disk_bytes: int
    bytes_per_bar: float
    stages: tuple[BenchmarkStageResult, ...]
    environment: dict[str, str]

    def as_dict(self) -> dict[str, object]:
        return {
            "bar_count": self.bar_count,
            "timeframe": self.timeframe,
            "max_chart_bars": self.max_chart_bars,
            "rendered_candle_count": self.rendered_candle_count,
            "rendered_equity_points": self.rendered_equity_points,
            "total_elapsed_ms": round(self.total_elapsed_ms, 3),
            "peak_memory_kib": round(self.peak_memory_kib, 2),
            "workspace_disk_bytes": self.workspace_disk_bytes,
            "sqlite_disk_bytes": self.sqlite_disk_bytes,
            "parquet_disk_bytes": self.parquet_disk_bytes,
            "bytes_per_bar": round(self.bytes_per_bar, 2),
            "stages": [stage.as_dict() for stage in self.stages],
            "environment": dict(self.environment),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), ensure_ascii=False, indent=indent)

    def to_markdown(self) -> str:
        lines = [
            f"# Scale Benchmark Baseline ({self.bar_count:,} bars / {self.timeframe})",
            "",
            f"- Python: `{self.environment.get('python_version', '')}`",
            f"- Platform: `{self.environment.get('platform', '')}`",
            f"- Total Elapsed: `{self.total_elapsed_ms:.2f} ms`",
            f"- Peak Traced RAM: `{self.peak_memory_kib / 1024:.2f} MiB`",
            (
                f"- Disk Footprint: `{self.workspace_disk_bytes:,} bytes` "
                f"(SQLite `{self.sqlite_disk_bytes:,}`, Parquet `{self.parquet_disk_bytes:,}`, "
                f"`{self.bytes_per_bar:.2f} bytes/bar`)"
            ),
            (
                f"- Chart Downsampling: `{self.bar_count:,}` bars -> "
                f"`{self.rendered_candle_count}` OHLC bars, "
                f"`{self.rendered_equity_points}` LTTB equity points "
                f"(cap `{self.max_chart_bars}`)"
            ),
            "",
            "| Stage | Items | Elapsed (ms) | Throughput (items/s) | Peak RAM (KiB) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for stage in self.stages:
            lines.append(
                f"| `{stage.stage}` | {stage.items_processed:,} | "
                f"{stage.elapsed_ms:.2f} | {stage.throughput_items_per_sec:,.2f} | "
                f"{stage.peak_traced_kib:,.2f} |"
            )
        lines.append("")
        return "\n".join(lines)

    def write_report_files(
        self,
        output_dir: Path,
        *,
        stem: str = "scale_benchmark",
    ) -> tuple[Path, Path]:
        target = Path(output_dir)
        target.mkdir(parents=True, exist_ok=True)
        json_path = target / f"{stem}.json"
        md_path = target / f"{stem}.md"
        json_path.write_text(self.to_json() + "\n", encoding="utf-8")
        md_path.write_text(self.to_markdown(), encoding="utf-8")
        return json_path, md_path


def _measure_stage[T](
    name: str,
    items: int,
    fn: Callable[[], T],
) -> tuple[BenchmarkStageResult, T]:
    tracemalloc.reset_peak()
    started = time.perf_counter()
    value = fn()
    elapsed_sec = max(time.perf_counter() - started, 1e-9)
    _, peak_bytes = tracemalloc.get_traced_memory()
    return (
        BenchmarkStageResult(
            stage=name,
            items_processed=items,
            elapsed_ms=elapsed_sec * 1000.0,
            throughput_items_per_sec=float(items) / elapsed_sec,
            peak_traced_kib=float(peak_bytes) / 1024.0,
        ),
        value,
    )


def _measure_disk_usage(root: Path) -> tuple[int, int, int]:
    total = 0
    sqlite_bytes = 0
    parquet_bytes = 0
    for item in root.rglob("*"):
        if not item.is_file():
            continue
        size = item.stat().st_size
        total += size
        name = item.name.lower()
        if ".sqlite" in name:
            sqlite_bytes += size
        elif name.endswith(".parquet"):
            parquet_bytes += size
    return total, sqlite_bytes, parquet_bytes


def run_scale_benchmark(
    data_dir: Path,
    *,
    bar_count: int = 10_000,
    timeframe: Timeframe = Timeframe.MINUTE_15,
    max_chart_bars: int = 480,
) -> ScaleBenchmarkReport:
    """Measure ingest, snapshot, DuckDB/Parquet read, backtest, and viewport scaling."""
    if bar_count < 100:
        raise ValidationError("bar_count must be at least 100")
    if max_chart_bars < 10:
        raise ValidationError("max_chart_bars must be at least 10")

    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    market = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = t0 + bar_count * timeframe.duration
    catalog = SQLiteCatalog(root)

    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()

    stages: list[BenchmarkStageResult] = []
    try:
        candle_stage, candles = _measure_stage(
            "synthetic_candles",
            bar_count,
            lambda: build_deterministic_candles(
                symbol="BTCUSDT",
                timeframe=timeframe,
                count=bar_count,
                start=t0,
            ),
        )
        stages.append(candle_stage)

        source = DeterministicBatchSource(candles)
        ingest_stage, _ = _measure_stage(
            "sqlite_ingest",
            bar_count,
            lambda: collect(source, catalog, market, timeframe, t0, end),
        )
        stages.append(ingest_stage)

        snap_stage, snap_pair = _measure_stage(
            "parquet_snapshot_build",
            bar_count,
            lambda: create_snapshot(catalog, market, timeframe, t0, end),
        )
        stages.append(snap_stage)
        snap_record, _ = snap_pair
        snap_id = str(snap_record["id"])

        duck_limit = min(bar_count, 1000)
        duck_stage, _ = _measure_stage(
            "duckdb_window_query",
            duck_limit,
            lambda: query_snapshot(catalog, snap_id, limit=duck_limit),
        )
        stages.append(duck_stage)

        parquet_stage, _ = _measure_stage(
            "parquet_full_load",
            bar_count,
            lambda: load_snapshot_candles(catalog, snap_id),
        )
        stages.append(parquet_stage)

        bt_vm = BacktestViewModel(root)
        bt_cfg = BacktestRunConfig.from_strings(
            snapshot_id=snap_id,
            strategy_id="sma_cross",
            parameters_text="fast_period=10, slow_period=30",
            initial_cash="10000",
            fee_bps="10",
            slippage_bps="5",
        )
        bt_stage, bt_out = _measure_stage(
            "backtest_and_report",
            bar_count,
            lambda: bt_vm.run_backtest(bt_cfg),
        )
        stages.append(bt_stage)

        chart_stage, frame = _measure_stage(
            "chart_downsample",
            bar_count,
            lambda: frame_from_backtest_output(bt_out, max_bars=max_chart_bars),
        )
        stages.append(chart_stage)
    finally:
        if not was_tracing:
            tracemalloc.stop()

    total_bytes, sqlite_bytes, parquet_bytes = _measure_disk_usage(root)
    total_ms = sum(stage.elapsed_ms for stage in stages)
    peak_kib = max(stage.peak_traced_kib for stage in stages)
    env = {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": str(os.cpu_count() or 1),
    }

    return ScaleBenchmarkReport(
        bar_count=bar_count,
        timeframe=timeframe.value,
        max_chart_bars=max_chart_bars,
        rendered_candle_count=len(frame.candles),
        rendered_equity_points=len(frame.equity_points),
        total_elapsed_ms=total_ms,
        peak_memory_kib=peak_kib,
        workspace_disk_bytes=total_bytes,
        sqlite_disk_bytes=sqlite_bytes,
        parquet_disk_bytes=parquet_bytes,
        bytes_per_bar=float(total_bytes) / float(bar_count),
        stages=tuple(stages),
        environment=env,
    )
