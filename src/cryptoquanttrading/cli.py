"""Read-only quantitative research CLI: configuration, OHLCV collection, snapshots."""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from cryptoquanttrading import __version__
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.domain.models import (
    AvailabilityMode,
    Exchange,
    Market,
    MarketKind,
    Timeframe,
)
from cryptoquanttrading.errors import ConfigError, CQTError, ValidationError
from cryptoquanttrading.logging_config import configure_logging


def _doctor_report(config: AppConfig) -> dict[str, object]:
    return {
        "application": "CryptoQuantTrading",
        "version": __version__,
        "python": platform.python_version(),
        "python_supported": sys.version_info >= (3, 12),
        "data_dir": str(config.data_dir),
        "log_dir": str(config.log_dir),
        "log_level": config.log_level,
        "json_logs": config.json_logs,
        "phase": 8,
        "pyarrow_available": importlib.util.find_spec("pyarrow") is not None,
        "duckdb_available": importlib.util.find_spec("duckdb") is not None,
        "pyside6_available": importlib.util.find_spec("PySide6") is not None,
        "live_trading_enabled": False,
    }


def _parse_utc(raw: str) -> datetime:
    """Date-only means UTC midnight; explicit datetime must include UTC TZ."""
    try:
        if len(raw) == 10:
            return datetime.combine(date.fromisoformat(raw), datetime.min.time(), tzinfo=UTC)
        result = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD or ISO-8601 UTC timestamp") from exc
    if result.tzinfo is None or result.utcoffset().total_seconds() != 0:
        raise argparse.ArgumentTypeError("timestamps must explicitly use UTC: +00:00 or Z")
    return result


def _range_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--symbol", required=True, help="Uppercase symbol, e.g. BTCUSDT")
    parser.add_argument("--timeframe", required=True, choices=[t.value for t in Timeframe])
    parser.add_argument("--start", required=True, type=_parse_utc, help="UTC inclusive")
    parser.add_argument("--end", required=True, type=_parse_utc, help="UTC exclusive")
    parser.add_argument("--json", action="store_true", help="Machine-readable output")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cqt", description="CryptoQuantTrading Phase 0-7")
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("version", help="Print project version")
    doctor = actions.add_parser("doctor", help="Validate environment without creating files")
    doctor.add_argument("--json", action="store_true")
    init = actions.add_parser("init", help="Create local data/log directories")
    init.add_argument("--json", action="store_true")
    collect_parser = actions.add_parser("collect", help="Download historical closed Bybit spot OHLCV")
    _range_options(collect_parser)
    collect_parser.add_argument("--allow-gaps", action="store_true", help="Explicitly allow incomplete snapshot")
    collect_parser.add_argument("--no-snapshot", action="store_true", help="Stage candles without Parquet materialization")
    quality = actions.add_parser("quality", help="Audit staged candle completeness")
    _range_options(quality)
    snaps = actions.add_parser("snapshots", help="List immutable snapshot metadata")
    snaps.add_argument("--json", action="store_true")
    query = actions.add_parser("query-snapshot", help="Verify snapshot SHA256 and read with DuckDB")
    query.add_argument("snapshot_id")
    query.add_argument("--limit", type=int, default=20)
    query.add_argument("--json", action="store_true")
    strategies = actions.add_parser("strategies", help="List registered pure strategies")
    strategies.add_argument("--json", action="store_true")
    sig = actions.add_parser("signal", help="Generate point-in-time strategy signals from a snapshot")
    sig.add_argument("snapshot_id")
    sig.add_argument("--strategy", required=True, help="Registered strategy ID")
    sig.add_argument("--param", action="append", default=[], help="Strategy parameter key=value")
    sig.add_argument("--max-weight", default="1", help="Max long spot exposure in (0, 1]")
    sig.add_argument(
        "--availability-mode",
        choices=[m.value for m in AvailabilityMode],
        default=AvailabilityMode.THEORETICAL_RECONSTRUCTION.value,
    )
    sig.add_argument("--as-of", type=_parse_utc, default=None, help="Single UTC evaluation timestamp")
    sig.add_argument("--json", action="store_true")
    bt = actions.add_parser("backtest", help="Run causal T+1 backtest on a verified snapshot")
    bt.add_argument("snapshot_id")
    bt.add_argument("--strategy", required=True, help="Registered strategy ID")
    bt.add_argument("--param", action="append", default=[], help="Strategy parameter key=value")
    bt.add_argument("--max-weight", default="1", help="Max long spot exposure in (0, 1]")
    bt.add_argument("--initial-cash", default="10000", help="Starting quote cash (USDT)")
    bt.add_argument("--fee-bps", default="10", help="Fee per side in bps")
    bt.add_argument("--slippage-bps", default="5", help="Adverse slippage per side in bps")
    bt.add_argument("--min-notional", default="10", help="Minimum order notional")
    bt.add_argument("--min-qty", default="0.000001", help="Minimum order quantity")
    bt.add_argument("--qty-step", default="0.000001", help="Lot step precision")
    bt.add_argument(
        "--availability-mode",
        choices=[m.value for m in AvailabilityMode],
        default=AvailabilityMode.THEORETICAL_RECONSTRUCTION.value,
    )
    bt.add_argument("--json", action="store_true")
    rep = actions.add_parser("report", help="Generate Phase 5 performance/risk/stress reports from a snapshot")
    rep.add_argument("snapshot_id")
    rep.add_argument("--strategy", required=True, help="Registered strategy ID")
    rep.add_argument("--param", action="append", default=[], help="Strategy parameter key=value")
    rep.add_argument("--max-weight", default="1", help="Max long spot exposure in (0, 1]")
    rep.add_argument("--initial-cash", default="10000", help="Starting quote cash (USDT)")
    rep.add_argument("--fee-bps", default="10", help="Fee per side in bps")
    rep.add_argument("--slippage-bps", default="5", help="Adverse slippage per side in bps")
    rep.add_argument("--min-notional", default="10", help="Minimum order notional")
    rep.add_argument("--min-qty", default="0.000001", help="Minimum order quantity")
    rep.add_argument("--qty-step", default="0.000001", help="Lot step precision")
    rep.add_argument("--risk-free-rate", default="0", help="Annual risk-free rate (decimal, e.g. 0.03)")
    rep.add_argument("--stress", action="store_true", help="Run fee/slippage stress scenario grid")
    rep.add_argument("--out-dir", type=Path, default=None, help="Directory to export JSON and CSV files")
    rep.add_argument(
        "--availability-mode",
        choices=[m.value for m in AvailabilityMode],
        default=AvailabilityMode.THEORETICAL_RECONSTRUCTION.value,
    )
    rep.add_argument("--json", action="store_true")
    ui_cmd = actions.add_parser("ui", help="Launch PySide6/QML desktop research UI")
    ui_cmd.add_argument(
        "--smoke",
        action="store_true",
        help="Verify QML load and exit cleanly without interactive loop",
    )
    return parser


def _market(args: argparse.Namespace) -> tuple[Market, Timeframe]:
    return Market(Exchange.BYBIT, MarketKind.SPOT, args.symbol), Timeframe(args.timeframe)


def _format(payload: dict[str, object] | list[dict[str, object]], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif isinstance(payload, list):
        for row in payload:
            print(" ".join(f"{k}={v}" for k, v in row.items()))
    else:
        for key, value in payload.items():
            print(f"{key}: {value}")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "version":
        print(__version__)
        return 0
    try:
        config = AppConfig.from_env()
        if args.command in ("doctor", "init"):
            report = _doctor_report(config)
            if args.command == "init":
                Path(config.data_dir).mkdir(parents=True, exist_ok=True)
                logger = configure_logging(config, console=False)
                logger.info("Local research workspace initialized")
                report["initialized"] = True
            _format(report, args.json)
            return 0 if report["python_supported"] else 2

        if args.command == "ui":
            try:
                from cryptoquanttrading.ui.bridge import launch_ui
            except ImportError as exc:
                raise ConfigError(
                    "UI extra not installed. Run `pip install -e .[ui]` to install PySide6-Essentials."
                ) from exc
            return launch_ui(config, smoke_test=bool(args.smoke))

        from cryptoquanttrading.storage.catalog import SQLiteCatalog

        catalog = SQLiteCatalog(config.data_dir)
        if args.command == "snapshots":
            _format(catalog.list_snapshots(), args.json)
            return 0
        if args.command == "strategies":
            from cryptoquanttrading.core.strategies import default_strategy_registry

            descriptors = [d.as_dict() for d in default_strategy_registry().list_descriptors()]
            _format(descriptors, args.json)
            return 0
        if args.command == "query-snapshot":
            from cryptoquanttrading.storage.snapshots import query_snapshot

            _format(query_snapshot(catalog, args.snapshot_id, limit=args.limit), args.json)
            return 0
        if args.command == "signal":
            from cryptoquanttrading.data.signals import parse_cli_parameters, run_snapshot_signals

            try:
                max_weight = Decimal(str(args.max_weight))
            except InvalidOperation as exc:
                raise ValidationError("max-weight must be a finite Decimal") from exc
            report = run_snapshot_signals(
                catalog,
                args.snapshot_id,
                args.strategy,
                parameters=parse_cli_parameters(args.param),
                max_weight=max_weight,
                availability_mode=AvailabilityMode(args.availability_mode),
                as_of=args.as_of,
            )
            _format(report.as_dict(), args.json)
            return 0
        if args.command in ("backtest", "report"):
            from cryptoquanttrading.core.backtest import ExecutionRule
            from cryptoquanttrading.data.signals import parse_cli_parameters

            def _dec(raw: str, label: str) -> Decimal:
                try:
                    return Decimal(str(raw))
                except InvalidOperation as exc:
                    raise ValidationError(f"{label} must be a finite Decimal") from exc

            rule = ExecutionRule(
                fee_bps=_dec(args.fee_bps, "fee-bps"),
                slippage_bps=_dec(args.slippage_bps, "slippage-bps"),
                min_order_notional=_dec(args.min_notional, "min-notional"),
                min_qty=_dec(args.min_qty, "min-qty"),
                qty_step=_dec(args.qty_step, "qty-step"),
            )
            params = parse_cli_parameters(args.param)
            max_weight = _dec(args.max_weight, "max-weight")
            initial_cash = _dec(args.initial_cash, "initial-cash")
            avail_mode = AvailabilityMode(args.availability_mode)

            if args.command == "backtest":
                from cryptoquanttrading.data.backtest import run_snapshot_backtest

                bt_result = run_snapshot_backtest(
                    catalog,
                    args.snapshot_id,
                    args.strategy,
                    parameters=params,
                    max_weight=max_weight,
                    initial_cash=initial_cash,
                    execution_rule=rule,
                    availability_mode=avail_mode,
                )
                _format(bt_result.as_dict(), args.json)
                return 0

            from cryptoquanttrading.data.analytics import (
                export_report_files,
                run_snapshot_report,
            )

            perf_report = run_snapshot_report(
                catalog,
                args.snapshot_id,
                args.strategy,
                parameters=params,
                max_weight=max_weight,
                initial_cash=initial_cash,
                execution_rule=rule,
                availability_mode=avail_mode,
                annual_risk_free_rate=_dec(args.risk_free_rate, "risk-free-rate"),
                include_stress=args.stress,
            )
            payload = perf_report.as_dict(include_series=args.out_dir is None)
            if args.out_dir is not None:
                written = export_report_files(perf_report, args.out_dir)
                payload["exported_files"] = {k: str(v) for k, v in written.items()}
            _format(payload, args.json)
            return 0
        market, timeframe = _market(args)
        from cryptoquanttrading.data.quality import inspect_candles, validate_range

        validate_range(args.start, args.end, timeframe)
        if args.command == "quality":
            quality = inspect_candles(
                market, timeframe, args.start, args.end,
                catalog.get_candles(market, timeframe, args.start, args.end),
            )
            _format(quality.as_dict(), args.json)
            return 0 if quality.complete else 3
        if args.command == "collect":
            from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource
            from cryptoquanttrading.data.ingest import collect
            from cryptoquanttrading.storage.snapshots import create_snapshot

            result = collect(BybitKlineSource(), catalog, market, timeframe, args.start, args.end)
            payload = result.as_dict()
            if not args.no_snapshot:
                snapshot, _ = create_snapshot(
                    catalog, market, timeframe, args.start, args.end,
                    allow_gaps=args.allow_gaps,
                )
                payload["snapshot_id"] = snapshot["id"]
            _format(payload, args.json)
            return 0
        raise ValidationError("unsupported command")
    except (CQTError, OSError) as exc:
        error = exc.as_dict() if isinstance(exc, CQTError) else {
            "code": "FILESYSTEM_ERROR", "message": str(exc)
        }
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 2
