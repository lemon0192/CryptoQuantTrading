"""Tests for P5-B Sharpe, Sortino, Calmar, annualization specs, and honest N/A reporting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cryptoquanttrading.core.analytics import (
    AnnualizationSpec,
    MetricStatus,
    analyze_risk_adjusted_ratios,
    compute_risk_adjusted_ratios,
    decimal_sqrt,
)
from cryptoquanttrading.core.backtest import ExecutionRule, run_backtest
from cryptoquanttrading.core.strategies import BuyAndHoldStrategy
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError

_BTC = Market(Exchange.BYBIT, MarketKind.SPOT, "BTCUSDT")
_BASE = datetime(2026, 1, 1, 0, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class _Pt:
    timestamp: datetime
    equity: Decimal


def test_annualization_spec_records_crypto_24x7_units_and_risk_free_rate() -> None:
    spec_1h = AnnualizationSpec(timeframe=Timeframe.HOUR_1, annual_risk_free_rate=Decimal("0"))
    assert spec_1h.periods_per_year == Decimal("8760")
    assert spec_1h.per_period_risk_free_rate == Decimal("0")

    spec_1d = AnnualizationSpec(timeframe=Timeframe.DAY_1, annual_risk_free_rate=Decimal("0.05"))
    assert spec_1d.periods_per_year == Decimal("365")
    assert Decimal("0") < spec_1d.per_period_risk_free_rate < Decimal("0.0002")

    with pytest.raises(ValidationError, match="greater than -1"):
        AnnualizationSpec(timeframe=Timeframe.DAY_1, annual_risk_free_rate=Decimal("-1"))


def test_sharpe_sortino_and_calmar_match_manual_calculation() -> None:
    # Exact returns r = [+0.04, -0.02, +0.04, -0.02] starting from 100.
    returns = [Decimal("0.04"), Decimal("-0.02"), Decimal("0.04"), Decimal("-0.02")]
    equities = [Decimal("100")]
    for r in returns:
        equities.append(equities[-1] * (Decimal("1") + r))

    pts = [_Pt(_BASE + timedelta(days=i), eq) for i, eq in enumerate(equities)]
    spec = AnnualizationSpec(timeframe=Timeframe.DAY_1, annual_risk_free_rate=Decimal("0"))
    ratios = compute_risk_adjusted_ratios(pts, spec=spec)

    # Hand calc:
    # mean = 0.01
    # sample std = sqrt(((0.03)^2 * 4) / 3) = sqrt(0.0012)
    # downside dev = sqrt((0 + (-0.02)^2 + 0 + (-0.02)^2) / 4) = sqrt(0.0002)
    expected_std = decimal_sqrt(Decimal("0.0012"))
    expected_downside = decimal_sqrt(Decimal("0.0002"))
    ann_factor = decimal_sqrt(Decimal("365"))
    expected_sharpe = ann_factor * Decimal("0.01") / expected_std
    expected_sortino = ann_factor * Decimal("0.01") / expected_downside

    assert ratios.period_return_count == 4
    assert ratios.mean_period_return.value == Decimal("0.01")
    assert ratios.period_volatility.value == expected_std
    assert ratios.downside_deviation.value == expected_downside
    assert abs((ratios.sharpe_ratio.value or Decimal("0")) - expected_sharpe) < Decimal("1e-16")
    assert abs((ratios.sortino_ratio.value or Decimal("0")) - expected_sortino) < Decimal("1e-16")
    assert ratios.calmar_ratio.status is MetricStatus.CALCULATED
    assert any("Low statistical sample size" in w for w in ratios.warnings)


def test_undefined_ratios_report_na_with_explicit_reasons() -> None:
    # 1. Constant flat equity -> volatility = 0, downside = 0, mdd = 0 -> ALL three ratios N/A
    flat = [_Pt(_BASE + timedelta(days=i), Decimal("10000")) for i in range(5)]
    spec = AnnualizationSpec(timeframe=Timeframe.DAY_1)
    flat_ratios = compute_risk_adjusted_ratios(flat, spec=spec)
    assert flat_ratios.sharpe_ratio.status is MetricStatus.NA
    assert "zero" in (flat_ratios.sharpe_ratio.reason or "")
    assert flat_ratios.sortino_ratio.status is MetricStatus.NA
    assert "zero" in (flat_ratios.sortino_ratio.reason or "")
    assert flat_ratios.calmar_ratio.status is MetricStatus.NA
    assert "zero" in (flat_ratios.calmar_ratio.reason or "")

    # 2. Monotonic positive returns -> Sharpe valid, Sortino N/A (no downside), Calmar N/A (zero MDD)
    rising = [
        _Pt(_BASE + timedelta(days=0), Decimal("100")),
        _Pt(_BASE + timedelta(days=1), Decimal("102")),
        _Pt(_BASE + timedelta(days=2), Decimal("106")),
        _Pt(_BASE + timedelta(days=3), Decimal("108")),
    ]
    rising_ratios = compute_risk_adjusted_ratios(rising, spec=spec)
    assert rising_ratios.sharpe_ratio.status is MetricStatus.CALCULATED
    assert rising_ratios.sortino_ratio.status is MetricStatus.NA
    assert "downside" in (rising_ratios.sortino_ratio.reason or "")
    assert rising_ratios.calmar_ratio.status is MetricStatus.NA
    assert "max drawdown" in (rising_ratios.calmar_ratio.reason or "")

    # 3. Single return observation (2 equity points) -> volatility/Sharpe/Sortino N/A
    short = [_Pt(_BASE, Decimal("100")), _Pt(_BASE + timedelta(days=1), Decimal("105"))]
    short_ratios = compute_risk_adjusted_ratios(short, spec=spec)
    assert short_ratios.sharpe_ratio.status is MetricStatus.NA
    assert "insufficient" in (short_ratios.sharpe_ratio.reason or "")
    assert short_ratios.sortino_ratio.status is MetricStatus.NA


def test_risk_free_rate_reduces_sharpe_and_integrates_with_backtest_result() -> None:
    candles = [
        Candle(
            market=_BTC,
            timeframe=Timeframe.DAY_1,
            open_time=_BASE + timedelta(days=i),
            open=Decimal(str(p)),
            high=Decimal(str(max(p, c) + 5)),
            low=Decimal(str(max(1, min(p, c) - 5))),
            close=Decimal(str(c)),
            volume=Decimal("10"),
        )
        for i, (p, c) in enumerate([
            (100, 100),
            (100, 110),
            (110, 99),
            (99, 115),
            (115, 120),
        ])
    ]
    bt = run_backtest(
        candles,
        BuyAndHoldStrategy(),
        _BTC,
        Timeframe.DAY_1,
        execution_rule=ExecutionRule(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
    )
    rf0 = analyze_risk_adjusted_ratios(bt, annual_risk_free_rate=Decimal("0"))
    rf5 = analyze_risk_adjusted_ratios(bt, annual_risk_free_rate=Decimal("0.05"))
    assert rf0.sharpe_ratio.is_available and rf5.sharpe_ratio.is_available
    assert (rf5.sharpe_ratio.value or Decimal("0")) < (rf0.sharpe_ratio.value or Decimal("0"))
