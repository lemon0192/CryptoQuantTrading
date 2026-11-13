"""Golden and integration tests for P4-D backtest engine, open positions, and CLI."""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch, RawPage
from cryptoquanttrading.core.backtest import ExecutionRule, run_backtest
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy, SmaCrossStrategy
from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import DataIntegrityError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot
from phase12_helpers import BASE, MARKET, TF
from test_cli import invoke


def _ohlc_bars(specs: list[tuple[str, str]]) -> tuple[Candle, ...]:
    out: list[Candle] = []
    for idx, (op_s, cl_s) in enumerate(specs):
        op = Decimal(op_s)
        cl = Decimal(cl_s)
        out.append(
            Candle(
                market=MARKET,
                timeframe=TF,
                open_time=BASE + TF.duration * idx,
                open=op,
                high=max(op, cl) + Decimal("2"),
                low=min(op, cl) - Decimal("2"),
                close=cl,
                volume=Decimal("10"),
            )
        )
    return tuple(out)


def _save_snapshot(data_dir: Path, specs: list[tuple[str, str]]) -> tuple[SQLiteCatalog, str]:
    bars = _ohlc_bars(specs)
    start = bars[0].open_time
    end = bars[-1].close_time
    page = RawPage(
        start=start,
        end=end,
        observed_at=end + timedelta(seconds=5),
        request_url="https://example.invalid/kline",
        payload={"bars": specs},
    )
    catalog = SQLiteCatalog(data_dir)
    catalog.save_batch(MARKET, TF, KlineBatch(bars, (page,)))
    record, _ = create_snapshot(catalog, MARKET, TF, start, end)
    return catalog, str(record["id"])


def test_golden_sma_cross_backtest_matches_hand_calculation() -> None:
    # Golden sequence (fast=1, slow=2):
    # b0: O=100, C=100 -> warmup insufficient (<2) -> FLAT
    # b1: O=100, C=100 -> fast(1)=100, slow(2)=100 -> FLAT
    # b2: O=100, C=110 -> fast(1)=110 > slow(2)=105 -> BUY signal at b2 close!
    # b3: O=120, C=130 -> T+1 FILL BUY at b3 open (120 * 1.01 slip = 121.20)
    #     cash=1000, fee=100 bps (0.01) -> max_notional = 1000 / 1.01 = 990.099...
    #     raw_qty = 990.099... / 121.20 = 8.16913..., floor(step=1) -> 8
    #     notional = 8 * 121.20 = 969.60, fee = 9.6960 -> cash = 20.7040
    #     signal at b3 close stays LONG
    # b4: O=130, C=100 -> signal at b4 close flips FLAT (100 < 115)
    # b5: O=90,  C=80  -> T+1 FILL SELL 8 at b5 open (90 * 0.99 slip = 89.10)
    #     sell notional = 8 * 89.10 = 712.80, fee = 7.1280
    #     cash = 20.7040 + 712.80 - 7.1280 = 726.3760
    bars = _ohlc_bars([
        ("100", "100"),
        ("100", "100"),
        ("100", "110"),
        ("120", "130"),
        ("130", "100"),
        ("90", "80"),
    ])
    rule = ExecutionRule(
        fee_bps=Decimal("100"),
        slippage_bps=Decimal("100"),
        min_order_notional=Decimal("10"),
        min_qty=Decimal("1"),
        qty_step=Decimal("1"),
    )
    res = run_backtest(
        bars,
        SmaCrossStrategy(fast_period=1, slow_period=2),
        MARKET,
        TF,
        initial_cash=Decimal("1000"),
        execution_rule=rule,
    )

    assert len(res.fills) == 2
    assert res.fills[0].bar_open_time == bars[3].open_time
    assert res.fills[0].fill_price == Decimal("121.20")
    assert res.fills[0].quantity == Decimal("8")
    assert res.fills[0].fee == Decimal("9.6960")

    assert res.fills[1].bar_open_time == bars[5].open_time
    assert res.fills[1].fill_price == Decimal("89.10")
    assert res.fills[1].quantity == Decimal("8")
    assert res.fills[1].fee == Decimal("7.1280")

    assert res.final_cash == Decimal("726.3760")
    assert res.final_position.quantity == Decimal("0")
    assert res.final_equity == Decimal("726.3760")
    assert res.total_fees == Decimal("16.8240")
    assert res.open_position is None
    assert len(res.completed_trades) == 1
    assert res.completed_trades[0].net_pnl == Decimal("-273.6240")
    assert res.net_pnl == Decimal("-273.6240")
    assert len(res.equity_curve) == 6


def test_open_position_is_marked_to_market_without_fake_closing_trade() -> None:
    # Buy&Hold on 2 bars: signal LONG at b0 close -> filled on b1 open -> stays open at b1 close!
    bars = _ohlc_bars([("100", "105"), ("110", "120")])
    rule = ExecutionRule(
        fee_bps=Decimal("0"),
        slippage_bps=Decimal("0"),
        min_order_notional=Decimal("10"),
        min_qty=Decimal("1"),
        qty_step=Decimal("1"),
    )
    res = run_backtest(
        bars,
        BuyAndHoldStrategy(),
        MARKET,
        TF,
        initial_cash=Decimal("1100"),
        execution_rule=rule,
    )
    assert len(res.fills) == 1
    assert len(res.completed_trades) == 0  # Must NOT invent a fake exit trade!
    assert res.open_position is not None
    assert res.open_position.quantity == Decimal("10")
    assert res.open_position.mark_price == Decimal("120")
    assert res.final_equity == Decimal("1200")
    assert res.unrealized_pnl == Decimal("100")


def test_backtest_cli_roundtrip_and_tampered_snapshot_rejection(tmp_path: Path) -> None:
    data_dir = tmp_path / "my_data"
    catalog, snap_id = _save_snapshot(
        data_dir,
        [("100", "100"), ("100", "100"), ("100", "110"), ("120", "130"), ("130", "100"), ("90", "80")],
    )
    res = invoke(
        [
            "backtest",
            snap_id,
            "--strategy",
            "sma_cross",
            "--param",
            "fast_period=1",
            "--param",
            "slow_period=2",
            "--initial-cash",
            "1000",
            "--fee-bps",
            "100",
            "--slippage-bps",
            "100",
            "--min-qty",
            "1",
            "--qty-step",
            "1",
            "--json",
        ],
        tmp_path,
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    assert payload["snapshot_id"] == snap_id
    assert payload["final_equity"] == "726.3760"
    assert payload["fill_count"] == 2
    assert payload["completed_trade_count"] == 1

    parquet_path = data_dir / str(catalog.get_snapshot(snap_id)["relative_path"])
    parquet_path.write_bytes(b"corrupted")
    bad = invoke(["backtest", snap_id, "--strategy", "buy_and_hold", "--json"], tmp_path)
    assert bad.returncode == 2
    assert json.loads(bad.stderr)["code"] == DataIntegrityError.code
