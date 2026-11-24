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
        "phase": 10,
        "pyarrow_available": importlib.util.find_spec("pyarrow") is not None,
        "duckdb_available": importlib.util.find_spec("duckdb") is not None,
        "web_ui_available": (
            importlib.util.find_spec("fastapi") is not None
            and importlib.util.find_spec("uvicorn") is not None
        ),
        "web_static_built": (Path(__file__).resolve().parent / "web" / "static" / "index.html").is_file(),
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
    parser = argparse.ArgumentParser(prog="cqt", description="CryptoQuantTrading Phase 0-9")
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
    ui_cmd = actions.add_parser("ui", help="Launch local-only FastAPI + React web research UI")
    ui_cmd.add_argument(
        "--smoke",
        action="store_true",
        help="Start local web server, verify health/app endpoints, and exit cleanly",
    )
    ui_cmd.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Local 127.0.0.1 port to bind (default: 8765)",
    )
    ui_cmd.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the default browser",
    )

    vr = actions.add_parser(
        "verify-recovery",
        help="Clean orphan temp files and audit SQLite/Parquet/Paper crash recovery integrity",
    )
    vr.add_argument("--no-clean-orphans", action="store_true")
    vr.add_argument("--json", action="store_true")

    mig = actions.add_parser("migrate", help="Backup and idempotently migrate local workspace")
    mig.add_argument("--no-backup", action="store_true")
    mig.add_argument("--json", action="store_true")

    exp = actions.add_parser("offline-export", help="Export verified portable offline zip bundle")
    exp.add_argument("bundle_path")
    exp.add_argument("--no-paper", action="store_true")
    exp.add_argument("--no-research", action="store_true")
    exp.add_argument("--no-settings", action="store_true")
    exp.add_argument("--json", action="store_true")

    imp = actions.add_parser("offline-import", help="Verify and import offline zip bundle")
    imp.add_argument("bundle_path")
    imp.add_argument("--overwrite", action="store_true")
    imp.add_argument("--json", action="store_true")

    bench = actions.add_parser("benchmark", help="Run reproducible scale/RAM/disk benchmark")
    bench.add_argument("--bars", type=int, default=10_000)
    bench.add_argument("--timeframe", default="15m", choices=[t.value for t in Timeframe])
    bench.add_argument("--max-chart-bars", type=int, default=480)
    bench.add_argument("--out-dir", type=Path)
    bench.add_argument("--json", action="store_true")

    sample = actions.add_parser(
        "sample-workspace",
        help="Seed deterministic offline sample workspace for quick verification",
    )
    sample.add_argument("--symbol", default="BTCUSDT")
    sample.add_argument("--timeframe", default="1h", choices=[t.value for t in Timeframe])
    sample.add_argument("--bars", type=int, default=120)
    sample.add_argument("--json", action="store_true")

    man = actions.add_parser(
        "release-manifest",
        help="Generate or verify SHA256 release artifact manifest",
    )
    man.add_argument("--out-file", type=Path)
    man.add_argument("--verify", type=Path)
    man.add_argument("--json", action="store_true")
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
                from cryptoquanttrading.web.server import launch_web_ui
            except ImportError as exc:
                raise ConfigError(
                    "Web UI dependencies not installed. Run `pip install -e .[web]`."
                ) from exc
            return launch_web_ui(
                config,
                port=int(args.port),
                open_browser=not bool(args.no_browser),
                smoke_test=bool(args.smoke),
            )

        if args.command == "verify-recovery":
            from cryptoquanttrading.release.recovery import recover_and_verify_workspace

            rec_report = recover_and_verify_workspace(
                config.data_dir, clean_orphans=not args.no_clean_orphans
            )
            _format(rec_report.as_dict(), args.json)
            return 0 if rec_report.passed else 3

        if args.command == "migrate":
            from cryptoquanttrading.release.migration import migrate_workspace

            mig_report = migrate_workspace(config.data_dir, create_backup=not args.no_backup)
            _format(mig_report.as_dict(), args.json)
            return 0

        if args.command == "offline-export":
            from cryptoquanttrading.release.migration import export_offline_bundle

            exp_report = export_offline_bundle(
                config.data_dir,
                Path(args.bundle_path),
                include_paper=not args.no_paper,
                include_research=not args.no_research,
                include_settings=not args.no_settings,
            )
            _format(exp_report.as_dict(), args.json)
            return 0

        if args.command == "offline-import":
            from cryptoquanttrading.release.migration import import_offline_bundle

            imp_report = import_offline_bundle(
                Path(args.bundle_path),
                config.data_dir,
                overwrite=bool(args.overwrite),
            )
            _format(imp_report.as_dict(), args.json)
            return 0

        if args.command == "benchmark":
            import tempfile

            from cryptoquanttrading.release.benchmark import run_scale_benchmark

            with tempfile.TemporaryDirectory() as bench_tmp:
                bench_report = run_scale_benchmark(
                    Path(bench_tmp),
                    bar_count=args.bars,
                    timeframe=Timeframe(args.timeframe),
                    max_chart_bars=args.max_chart_bars,
                )
            bench_payload = bench_report.as_dict()
            if args.out_dir is not None:
                json_p, md_p = bench_report.write_report_files(args.out_dir)
                bench_payload["written_files"] = {"json": str(json_p), "markdown": str(md_p)}
            _format(bench_payload, args.json)
            return 0

        if args.command == "sample-workspace":
            from cryptoquanttrading.release.manifest import seed_sample_workspace

            sample_info = seed_sample_workspace(
                config.data_dir,
                symbol=args.symbol,
                timeframe=Timeframe(args.timeframe),
                bar_count=args.bars,
            )
            _format(sample_info, args.json)
            return 0

        if args.command == "release-manifest":
            from cryptoquanttrading.release.manifest import (
                generate_release_manifest,
                verify_release_manifest,
            )

            if args.verify is not None:
                ver_rep = verify_release_manifest(args.verify)
                _format(ver_rep.as_dict(), args.json)
                return 0 if ver_rep.verified else 3
            manifest = generate_release_manifest(output_path=args.out_file)
            _format(manifest.as_dict(), args.json)
            return 0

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


if __name__ == "__main__":
    raise SystemExit(main())
