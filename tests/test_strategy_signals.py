"""Tests for P3-D strategy registry, Snapshot -> Signal CLI, and anti-lookahead."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.core.strategies import (
    default_strategy_registry,
)
from cryptoquanttrading.data.signals import parse_cli_parameters, run_snapshot_signals
from cryptoquanttrading.domain.models import AvailabilityMode, Candle
from cryptoquanttrading.errors import DataIntegrityError, StrategyError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from phase12_helpers import BASE, MARKET, TF
from test_cli import invoke


def _build_candles(closes: list[str], *, start_offset_hours: int = 0) -> tuple[Candle, ...]:
    out: list[Candle] = []
    for idx, price_str in enumerate(closes):
        price = Decimal(price_str)
        opened = BASE + TF.duration * (start_offset_hours + idx)
        out.append(
            Candle(
                market=MARKET,
                timeframe=TF,
                open_time=opened,
                open=price,
                high=price + Decimal("2"),
                low=price - Decimal("2"),
                close=price,
                volume=Decimal("10"),
            )
        )
    return tuple(out)


def _save_snapshot(
    data_dir: Path,
    closes: list[str],
    *,
    observed_offset: timedelta = timedelta(seconds=5),
) -> tuple[SQLiteCatalog, str, datetime]:
    candles = _build_candles(closes)
    start = candles[0].open_time
    end = candles[-1].close_time
    page = RawPage(
        start=start,
        end=end,
        observed_at=end + observed_offset,
        request_url="https://example.invalid/kline",
        payload={"closes": closes},
    )
    catalog = SQLiteCatalog(data_dir)
    catalog.save_batch(MARKET, TF, KlineBatch(candles, (page,)))
    record, _ = create_snapshot(catalog, MARKET, TF, start, end)
    return catalog, str(record["id"]), end


def test_strategy_registry_lists_builds_and_rejects_unknown() -> None:
    registry = default_strategy_registry()
    ids = [desc.strategy_id for desc in registry.list_descriptors()]
    assert ids == [
        "buy_and_hold",
        "donchian_breakout",
        "rsi_mean_reversion",
        "sma_cross",
    ]

    strat = registry.build(
        "sma_cross",
        parameters={"fast_period": 2, "slow_period": 4},
        max_weight=Decimal("0.75"),
    )
    assert strat.config.strategy_id == "sma_cross"
    assert strat.config.strategy_version == "1.0.0"
    assert strat.config.max_weight == Decimal("0.75")

    with pytest.raises(StrategyError, match="unknown strategy"):
        registry.build("nonexistent_alpha")
    with pytest.raises(StrategyError, match="unsupported parameters"):
        registry.build("buy_and_hold", parameters={"magic": 42})


def test_future_candle_mutation_preserves_prefix_signals_for_all_strategies(
    tmp_path: Path,
) -> None:
    prefix = ["100", "95", "90", "92", "105", "110"]
    future_bull = ["150", "200", "250", "300"]
    future_crash = ["40", "20", "10", "5"]

    cat_a, snap_a, _ = _save_snapshot(tmp_path / "a", prefix + future_bull)
    cat_b, snap_b, _ = _save_snapshot(tmp_path / "b", prefix + future_crash)

    configs = [
        ("buy_and_hold", {}),
        ("sma_cross", {"fast_period": 2, "slow_period": 3}),
        ("donchian_breakout", {"entry_period": 2, "exit_period": 2}),
        ("rsi_mean_reversion", {"period": 2, "oversold": Decimal("30"), "overbought": Decimal("70")}),
    ]
    for strategy_id, params in configs:
        rep_a = run_snapshot_signals(cat_a, snap_a, strategy_id, parameters=params)
        rep_b = run_snapshot_signals(cat_b, snap_b, strategy_id, parameters=params)
        assert rep_a.config_hash == rep_b.config_hash
        assert rep_a.signals[: len(prefix)] == rep_b.signals[: len(prefix)]


def test_run_snapshot_signals_strict_observed_and_tamper_detection(tmp_path: Path) -> None:
    catalog, snap_id, _ = _save_snapshot(tmp_path, ["100", "105", "110"])
    strict_rep = run_snapshot_signals(
        catalog,
        snap_id,
        "buy_and_hold",
        availability_mode=AvailabilityMode.STRICT_OBSERVED,
    )
    # Single raw page covers [t0, t3) observed at t3 + 5s, so all bars share one observation checkpoint.
    assert len(strict_rep.signals) == 1
    assert strict_rep.signals[0].target_weight == Decimal("1")

    parquet_path = Path(tmp_path) / str(catalog.get_snapshot(snap_id)["relative_path"])
    parquet_path.write_bytes(b"corrupted-bytes")
    with pytest.raises(DataIntegrityError, match="SHA256 mismatch"):
        run_snapshot_signals(catalog, snap_id, "buy_and_hold")


def test_parse_cli_parameters_and_cli_roundtrip(tmp_path: Path) -> None:
    assert parse_cli_parameters(["fast_period=2", "oversold=25.5", "flag=true", "gap_policy=allow_gaps"]) == {
        "fast_period": 2,
        "oversold": Decimal("25.5"),
        "flag": True,
        "gap_policy": "allow_gaps",
    }
    with pytest.raises(ValidationError, match="key=value"):
        parse_cli_parameters(["bad_param"])

    list_res = invoke(["strategies", "--json"], tmp_path)
    assert list_res.returncode == 0
    listed = json.loads(list_res.stdout)
    assert [row["strategy_id"] for row in listed] == [
        "buy_and_hold",
        "donchian_breakout",
        "rsi_mean_reversion",
        "sma_cross",
    ]

    data_dir = tmp_path / "my_data"
    _, snap_id, _ = _save_snapshot(data_dir, ["100", "100", "100", "110", "100", "90"])

    sig_res = invoke(
        [
            "signal",
            snap_id,
            "--strategy",
            "sma_cross",
            "--param",
            "fast_period=2",
            "--param",
            "slow_period=3",
            "--max-weight",
            "0.5",
            "--json",
        ],
        tmp_path,
    )
    assert sig_res.returncode == 0, sig_res.stderr
    payload = json.loads(sig_res.stdout)
    assert payload["strategy_id"] == "sma_cross"
    assert payload["strategy_version"] == "1.0.0"
    assert payload["snapshot_id"] == snap_id
    assert len(payload["config_hash"]) == 64
    assert payload["signal_count"] == 6
    assert [s["side"] for s in payload["signals"]] == [
        "flat",
        "flat",
        "flat",
        "long",
        "long",
        "flat",
    ]
    assert payload["signals"][3]["target_weight"] == "0.5"

    bad_res = invoke(["signal", snap_id, "--strategy", "unknown"], tmp_path)
    assert bad_res.returncode == 2
    assert json.loads(bad_res.stderr)["code"] == "STRATEGY_ERROR"
