"""Non-blocking backtest configuration, progress, and CLI parity ViewModel (P8-C)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cryptoquanttrading.core.analytics import (
    PerformanceReport,
    build_performance_report,
    run_cost_stress_report,
)
from cryptoquanttrading.core.backtest import BacktestResult, ExecutionRule, VirtualExecutionSession
from cryptoquanttrading.core.strategies import default_strategy_registry
from cryptoquanttrading.data.signals import parse_cli_parameters
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Candle,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import SimulationError, ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import load_snapshot_candles
from cryptoquanttrading.ui.workers import CancellationToken


def _parse_decimal(raw: str | Decimal, label: str) -> Decimal:
    if isinstance(raw, Decimal):
        val = raw
    else:
        try:
            val = Decimal(str(raw).strip())
        except InvalidOperation as exc:
            raise ValidationError(f"{label} must be a finite Decimal") from exc
    if not val.is_finite():
        raise ValidationError(f"{label} must be a finite Decimal")
    return val


@dataclass(frozen=True, slots=True)
class BacktestRunConfig:
    """Validated user parameters triggering a snapshot backtest worker."""

    snapshot_id: str
    strategy_id: str
    parameters_text: str = ""
    max_weight: Decimal = Decimal("1")
    initial_cash: Decimal = Decimal("10000")
    fee_bps: Decimal = Decimal("10")
    slippage_bps: Decimal = Decimal("5")
    availability_mode: AvailabilityMode = AvailabilityMode.THEORETICAL_RECONSTRUCTION
    include_stress: bool = False
    annual_risk_free_rate: Decimal = Decimal("0")

    @classmethod
    def from_strings(
        cls,
        *,
        snapshot_id: str,
        strategy_id: str,
        parameters_text: str = "",
        max_weight: str = "1",
        initial_cash: str = "10000",
        fee_bps: str = "10",
        slippage_bps: str = "5",
        availability_mode: str = AvailabilityMode.THEORETICAL_RECONSTRUCTION.value,
        include_stress: bool = False,
        annual_risk_free_rate: str = "0",
    ) -> BacktestRunConfig:
        if not snapshot_id.strip():
            raise ValidationError("snapshot_id must be non-empty")
        if not strategy_id.strip():
            raise ValidationError("strategy_id must be non-empty")
        return cls(
            snapshot_id=snapshot_id.strip(),
            strategy_id=strategy_id.strip(),
            parameters_text=parameters_text,
            max_weight=_parse_decimal(max_weight, "max_weight"),
            initial_cash=_parse_decimal(initial_cash, "initial_cash"),
            fee_bps=_parse_decimal(fee_bps, "fee_bps"),
            slippage_bps=_parse_decimal(slippage_bps, "slippage_bps"),
            availability_mode=AvailabilityMode(availability_mode),
            include_stress=bool(include_stress),
            annual_risk_free_rate=_parse_decimal(annual_risk_free_rate, "annual_risk_free_rate"),
        )


def parse_parameter_text(raw: str) -> dict[str, object]:
    """Parse newline/comma separated `k=v` strings using CLI parameter syntax."""
    if not raw.strip():
        return {}
    tokens = [
        item.strip()
        for part in raw.replace("\n", ",").split(",")
        if (item := part.strip())
    ]
    return parse_cli_parameters(tokens)


@dataclass(frozen=True, slots=True)
class BacktestRunOutput:
    """Self-contained result consumed by BacktestController and ChartsController."""

    run_id: str
    snapshot_id: str
    strategy_id: str
    candles: tuple[Candle, ...]
    backtest: BacktestResult
    report: PerformanceReport

    def summary_dict(self) -> dict[str, object]:
        rep = self.report
        return {
            "run_id": self.run_id,
            "snapshot_id": self.snapshot_id,
            "strategy_id": self.strategy_id,
            "symbol": self.backtest.market.symbol,
            "timeframe": self.backtest.timeframe.value,
            "initial_equity": str(rep.returns.initial_equity),
            "final_equity": str(rep.returns.final_equity),
            "cumulative_return": str(rep.returns.cumulative_return),
            "cumulative_return_pct": f"{(rep.returns.cumulative_return * Decimal('100')):.2f}%",
            "max_drawdown": str(rep.drawdown.max_drawdown),
            "max_drawdown_pct": f"{(rep.drawdown.max_drawdown * Decimal('100')):.2f}%",
            "sharpe_ratio": rep.ratios.sharpe_ratio.display,
            "sortino_ratio": rep.ratios.sortino_ratio.display,
            "win_rate": rep.trades.win_rate.display,
            "completed_trade_count": rep.trades.completed_trade_count,
            "total_fees": str(self.backtest.total_fees),
            "net_pnl": str(self.backtest.net_pnl),
            "candle_count": len(self.candles),
            "fill_count": len(self.backtest.fills),
        }

    def trades_rows(self) -> list[dict[str, object]]:
        return [t.as_dict() for t in self.backtest.completed_trades]


class BacktestViewModel:
    """Headless worker service running incremental verified backtests cleanly."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._seq = 0

    @staticmethod
    def list_strategies() -> list[dict[str, object]]:
        return [d.as_dict() for d in default_strategy_registry().list_descriptors()]

    def run_backtest(
        self,
        config: BacktestRunConfig,
        *,
        token: CancellationToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> BacktestRunOutput:
        """Verify snapshot SHA256 and execute incremental T+1 backtest with progress."""
        params = parse_parameter_text(config.parameters_text)
        registry = default_strategy_registry()
        strategy = registry.build(
            config.strategy_id,
            parameters=params,
            max_weight=config.max_weight,
            availability_mode=config.availability_mode,
        )
        catalog = SQLiteCatalog(self._data_dir)
        record, candles, observed_by_open = load_snapshot_candles(catalog, config.snapshot_id)
        if not candles:
            raise SimulationError("cannot run backtest on empty snapshot")

        snap_market = Market(
            Exchange(str(record["exchange"])),
            MarketKind(str(record["kind"])),
            str(record["symbol"]),
        )
        snap_timeframe = Timeframe(str(record["timeframe"]))
        rule = ExecutionRule(fee_bps=config.fee_bps, slippage_bps=config.slippage_bps)

        ordered = tuple(sorted(candles, key=lambda c: c.open_time))
        session = VirtualExecutionSession(
            strategy=strategy,
            market=snap_market,
            timeframe=snap_timeframe,
            initial_cash=config.initial_cash,
            opened_at=ordered[0].open_time,
            execution_rule=rule,
            availability_mode=config.availability_mode,
            snapshot_id=str(record["id"]),
            snapshot_sha256=str(record["parquet_sha256"]),
        )
        total = len(ordered)
        stride = max(1, total // 50)
        for idx, bar in enumerate(ordered, start=1):
            if token is not None:
                token.raise_if_cancelled()
            session.advance_one_bar(bar, observed_at=observed_by_open.get(bar.open_time))
            if progress_cb is not None and (idx % stride == 0 or idx == total):
                progress_cb(idx, total, f"{config.strategy_id}: bar {idx}/{total}")

        if token is not None:
            token.raise_if_cancelled()

        bt_result = session.build_result()
        base_report = build_performance_report(
            bt_result,
            annual_risk_free_rate=config.annual_risk_free_rate,
        )
        if config.include_stress:
            stress_report = run_cost_stress_report(
                ordered,
                strategy,
                snap_market,
                snap_timeframe,
                initial_cash=config.initial_cash,
                base_execution_rule=rule,
                availability_mode=config.availability_mode,
                observed_at_by_open_time=observed_by_open,
                snapshot_id=str(record["id"]),
                snapshot_sha256=str(record["parquet_sha256"]),
                annual_risk_free_rate=config.annual_risk_free_rate,
            )
            base_report = replace(base_report, stress_scenarios=stress_report.stress_scenarios)

        self._seq += 1
        run_id = f"run-{self._seq:04d}-{config.strategy_id}"
        return BacktestRunOutput(
            run_id=run_id,
            snapshot_id=config.snapshot_id,
            strategy_id=config.strategy_id,
            candles=ordered,
            backtest=bt_result,
            report=base_report,
        )
