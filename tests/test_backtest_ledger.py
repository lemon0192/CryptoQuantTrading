"""Tests for P4-B spot Long/Flat wallet ledger and accounting reconciliation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.backtest import Fill, OrderSide, Position, SpotWalletLedger
from cryptoquanttrading.domain.models import Exchange, Market, MarketKind
from cryptoquanttrading.errors import SimulationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_T0 = datetime(2026, 1, 1, 0, tzinfo=UTC)


def test_ledger_accounting_identity_buy_partial_sell_and_exit() -> None:
    wallet = SpotWalletLedger(market=_BTC, initial_cash=Decimal("1000"), opened_at=_T0)

    # Buy 2 @ 100, fee = 2 -> cash = 798, qty = 2, cost_basis = 200
    f1 = Fill(
        fill_id="f1",
        order_id="o1",
        market=_BTC,
        side=OrderSide.BUY,
        signal_known_at=_T0 + timedelta(hours=1),
        bar_open_time=_T0 + timedelta(hours=1),
        executed_at=_T0 + timedelta(hours=1),
        reference_price=Decimal("100"),
        fill_price=Decimal("100"),
        quantity=Decimal("2"),
        notional=Decimal("200"),
        fee=Decimal("2"),
    )
    wallet.apply_fill(f1)
    assert wallet.cash == Decimal("798")
    assert wallet.position == Position(_BTC, Decimal("2"), Decimal("200"))
    wallet.verify_reconciliation(mark_price=Decimal("110"))
    pt1 = wallet.equity_point(_T0 + timedelta(hours=1), Decimal("110"))
    assert pt1.equity == Decimal("1018")  # 798 + 2*110

    # Partial sell 1 @ 120, fee = 1.2 -> realized = 20, cash = 798 + 118.8 = 916.8
    f2 = Fill(
        fill_id="f2",
        order_id="o2",
        market=_BTC,
        side=OrderSide.SELL,
        signal_known_at=_T0 + timedelta(hours=2),
        bar_open_time=_T0 + timedelta(hours=2),
        executed_at=_T0 + timedelta(hours=2),
        reference_price=Decimal("120"),
        fill_price=Decimal("120"),
        quantity=Decimal("1"),
        notional=Decimal("120"),
        fee=Decimal("1.2"),
    )
    wallet.apply_fill(f2)
    assert wallet.cash == Decimal("916.8")
    assert wallet.position.quantity == Decimal("1")
    assert wallet.position.cost_basis == Decimal("100")
    assert wallet.realized_pnl == Decimal("20")
    assert wallet.total_fees == Decimal("3.2")
    wallet.verify_reconciliation(mark_price=Decimal("125"))
    pt2 = wallet.equity_point(_T0 + timedelta(hours=2), Decimal("125"))
    assert pt2.equity == Decimal("1041.8")

    # Exit remaining 1 @ 90, fee = 0.9 -> realized = 20 - 10 = 10, cash = 916.8 + 89.1 = 1005.9
    f3 = Fill(
        fill_id="f3",
        order_id="o3",
        market=_BTC,
        side=OrderSide.SELL,
        signal_known_at=_T0 + timedelta(hours=3),
        bar_open_time=_T0 + timedelta(hours=3),
        executed_at=_T0 + timedelta(hours=3),
        reference_price=Decimal("90"),
        fill_price=Decimal("90"),
        quantity=Decimal("1"),
        notional=Decimal("90"),
        fee=Decimal("0.9"),
    )
    wallet.apply_fill(f3)
    assert wallet.cash == Decimal("1005.9")
    assert wallet.position.quantity == Decimal("0")
    assert wallet.position.cost_basis == Decimal("0")
    assert wallet.realized_pnl == Decimal("10")
    assert wallet.total_fees == Decimal("4.1")
    wallet.verify_reconciliation(mark_price=Decimal("90"))


def test_ledger_rejects_overdraft_short_sell_and_duplicate_orders() -> None:
    wallet = SpotWalletLedger(market=_BTC, initial_cash=Decimal("100"), opened_at=_T0)

    overspend = Fill(
        fill_id="f1",
        order_id="o1",
        market=_BTC,
        side=OrderSide.BUY,
        signal_known_at=_T0,
        bar_open_time=_T0,
        executed_at=_T0,
        reference_price=Decimal("100"),
        fill_price=Decimal("100"),
        quantity=Decimal("1"),
        notional=Decimal("100"),
        fee=Decimal("0.1"),
    )
    with pytest.raises(SimulationError, match="insufficient cash"):
        wallet.apply_fill(overspend)
    assert wallet.cash == Decimal("100")

    short_sell = Fill(
        fill_id="f2",
        order_id="o2",
        market=_BTC,
        side=OrderSide.SELL,
        signal_known_at=_T0,
        bar_open_time=_T0,
        executed_at=_T0,
        reference_price=Decimal("50"),
        fill_price=Decimal("50"),
        quantity=Decimal("0.5"),
        notional=Decimal("25"),
        fee=Decimal("0.1"),
    )
    with pytest.raises(SimulationError, match="insufficient position"):
        wallet.apply_fill(short_sell)

    valid_buy = Fill(
        fill_id="f3",
        order_id="o3",
        market=_BTC,
        side=OrderSide.BUY,
        signal_known_at=_T0,
        bar_open_time=_T0,
        executed_at=_T0,
        reference_price=Decimal("50"),
        fill_price=Decimal("50"),
        quantity=Decimal("1"),
        notional=Decimal("50"),
        fee=Decimal("1"),
    )
    wallet.apply_fill(valid_buy)

    dup_order = Fill(
        fill_id="f4",
        order_id="o3",
        market=_BTC,
        side=OrderSide.BUY,
        signal_known_at=_T0 + timedelta(hours=1),
        bar_open_time=_T0 + timedelta(hours=1),
        executed_at=_T0 + timedelta(hours=1),
        reference_price=Decimal("50"),
        fill_price=Decimal("50"),
        quantity=Decimal("0.1"),
        notional=Decimal("5"),
        fee=Decimal("0.1"),
    )
    with pytest.raises(SimulationError, match="duplicate order_id"):
        wallet.apply_fill(dup_order)
