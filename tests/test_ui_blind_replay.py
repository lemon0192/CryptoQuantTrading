"""Tests for P8-F BlindReplayViewModel, anti-leak bounds, and lock-before-reveal seal."""

from __future__ import annotations

from pathlib import Path

import pytest

from cryptoquanttrading.errors import SimulationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from cryptoquanttrading.ui import BlindReplayViewModel
from phase12_helpers import BASE, MARKET, TF, batch, candle


def _seed_snapshot(data_dir: Path, closes: list[str]) -> str:
    cat = SQLiteCatalog(data_dir)
    bars = [candle(idx, price=c) for idx, c in enumerate(closes)]
    cat.save_batch(MARKET, TF, batch(*bars))
    record, _ = create_snapshot(cat, MARKET, TF, BASE, BASE + TF.duration * len(closes))
    return str(record["id"])


def test_blind_replay_zero_future_axis_or_indicator_leak_on_future_spike(tmp_path: Path) -> None:
    dir_base = tmp_path / "base"
    dir_spike = tmp_path / "spike"
    snap_base = _seed_snapshot(dir_base, ["100", "102", "104", "103", "105", "106", "107", "108"])
    snap_spike = _seed_snapshot(dir_spike, ["100", "102", "104", "103", "99999", "88888", "77777", "66666"])

    vm_base = BlindReplayViewModel(dir_base)
    vm_spike = BlindReplayViewModel(dir_spike)
    st_base = vm_base.start_session(
        snapshot_id=snap_base,
        initial_revealed_bars=4,
        blind_mode=True,
        blind_label="MASKED-TOKEN-X",
    )
    st_spike = vm_spike.start_session(
        snapshot_id=snap_spike,
        initial_revealed_bars=4,
        blind_mode=True,
        blind_label="MASKED-TOKEN-X",
    )

    # Identical chart frame bounds, rendered bar count, SMA, and masked display despite 1000x future spike
    assert len(st_base.chart_frame.candles) == 4
    assert len(st_spike.chart_frame.candles) == 4
    assert st_base.chart_frame.min_price == st_spike.chart_frame.min_price
    assert st_base.chart_frame.max_price == st_spike.chart_frame.max_price
    assert st_base.chart_frame == st_spike.chart_frame
    assert st_base.sma_fast_text == st_spike.sma_fast_text
    assert st_base.sma_slow_text == st_spike.sma_slow_text
    assert st_base.masked_display == st_spike.masked_display
    assert st_base.masked_display["symbol"] == "MASKED-TOKEN-X"
    assert str(st_base.masked_display["as_of"]).startswith("2000-01-01")
    assert st_base.masked_display["remaining_steps"] == 4


def test_blind_replay_viewmodel_lock_before_reveal_and_post_reveal_seal(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    snap = _seed_snapshot(data_dir, ["100", "102", "104", "105", "112", "118", "124"])
    vm = BlindReplayViewModel(data_dir)
    st = vm.start_session(
        snapshot_id=snap,
        initial_revealed_bars=4,
        blind_mode=True,
        blind_label="BLIND-ASSET-01",
    )
    assert st.phase == "awaiting_prediction_lock"
    assert len(st.chart_frame.candles) == 4
    assert st.masked_display["symbol"] == "BLIND-ASSET-01"

    # Trying to reveal next bar BEFORE locking forecast is blocked safely
    with pytest.raises(SimulationError, match="must lock pre-outcome prediction"):
        vm.reveal_next_bar()

    # Lock prediction -> advancing reveals bar 5 and permanently seals fc-step4
    locked = vm.lock_prediction(
        forecast_id="fc-step4",
        up_prob_text="0.70",
        down_prob_text="0.20",
        flat_prob_text="0.10",
        invalidation="Drops below 102",
        rationale="Momentum continuation expected",
    )
    assert locked.phase == "locked_ready_to_reveal"

    revealed = vm.reveal_next_bar()
    assert len(revealed.chart_frame.candles) == 5
    assert revealed.phase == "awaiting_prediction_lock"
    assert len(revealed.predictions) == 1
    assert revealed.predictions[0]["sealed"] is True
    assert revealed.predictions[0]["revealed_outcome"]["realized_outcome"] == "up"
    assert revealed.scorecard["evaluated_count"] == 1

    with pytest.raises(SimulationError):
        vm.verify_sealed_immutable("fc-step4")
