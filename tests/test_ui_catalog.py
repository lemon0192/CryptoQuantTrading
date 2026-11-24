"""Tests for P8-B DataCatalogViewModel and CLI parity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cryptoquanttrading.errors import DataIntegrityError, ValidationError
from cryptoquanttrading.ui import DataCatalogViewModel
from phase12_helpers import BASE, TF, batch, candle
from test_cli import invoke


class _StubSource:
    """Deterministic offline read-only source returning complete or gapped candle batches."""

    def __init__(self, indices: tuple[int, ...]) -> None:
        self._indices = indices

    def fetch_batch(self, market, timeframe, start, stop):
        del market, timeframe, start, stop
        return batch(*(candle(i) for i in self._indices))


def test_catalog_viewmodel_matches_cli_quality_and_snapshot_outputs(tmp_path: Path) -> None:
    data_dir = tmp_path / "my_data"
    vm = DataCatalogViewModel(data_dir, source_factory=lambda: _StubSource((0, 1, 2)))
    start_iso = BASE.isoformat()
    end_iso = (BASE + TF.duration * 3).isoformat()

    progress_steps: list[int] = []
    collected = vm.collect_and_snapshot(
        symbol="btcusdt",
        timeframe="1h",
        start_iso=start_iso,
        end_iso=end_iso,
        progress_cb=lambda idx, _tot, _msg: progress_steps.append(idx),
    )
    assert progress_steps == [1]
    assert collected["inserted_candles"] == 3
    assert collected["quality"]["complete"] is True
    snap_id = str(collected["snapshot_id"])

    vm_quality = vm.inspect_quality(
        symbol="BTCUSDT",
        timeframe="1h",
        start_iso=start_iso,
        end_iso=end_iso,
    )
    cli_quality_res = invoke(
        [
            "quality",
            "--symbol",
            "BTCUSDT",
            "--timeframe",
            "1h",
            "--start",
            start_iso,
            "--end",
            end_iso,
            "--json",
        ],
        tmp_path,
    )
    assert cli_quality_res.returncode == 0
    assert vm_quality == json.loads(cli_quality_res.stdout)

    cli_snaps_res = invoke(["snapshots", "--json"], tmp_path)
    assert cli_snaps_res.returncode == 0
    cli_snaps = json.loads(cli_snaps_res.stdout)
    vm_snaps = vm.list_snapshots()
    assert len(vm_snaps) == 1
    assert vm_snaps[0]["snapshot_id"] == cli_snaps[0]["id"] == snap_id
    assert vm_snaps[0]["parquet_sha256"] == cli_snaps[0]["parquet_sha256"]

    vm_query = vm.query_snapshot(snap_id, limit=2)
    cli_query_res = invoke(["query-snapshot", snap_id, "--limit", "2", "--json"], tmp_path)
    assert cli_query_res.returncode == 0
    assert vm_query == json.loads(cli_query_res.stdout)


def test_catalog_viewmodel_enforces_range_validation_and_gap_policy(tmp_path: Path) -> None:
    vm = DataCatalogViewModel(tmp_path, source_factory=lambda: _StubSource((0, 2)))
    start_iso = BASE.isoformat()
    end_iso = (BASE + TF.duration * 3).isoformat()

    with pytest.raises(ValidationError, match="UTC"):
        vm.inspect_quality(
            symbol="BTCUSDT",
            timeframe="1h",
            start_iso="2025-01-01T00:00:00",
            end_iso=end_iso,
        )

    with pytest.raises(DataIntegrityError, match="missing"):
        vm.collect_and_snapshot(
            symbol="BTCUSDT",
            timeframe="1h",
            start_iso=start_iso,
            end_iso=end_iso,
            allow_gaps=False,
        )

    allowed = vm.collect_and_snapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        start_iso=start_iso,
        end_iso=end_iso,
        allow_gaps=True,
    )
    assert allowed["quality"]["missing_count"] == 1
    assert vm.list_snapshots()[0]["missing_count"] == 1
