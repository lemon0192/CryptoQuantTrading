"""Minimal, reproducible command-line entry point for Phase 0."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path
from typing import Sequence

from cryptoquanttrading import __version__
from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import CQTError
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
        "phase": 0,
        "live_trading_enabled": False,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cqt", description="CryptoQuantTrading Phase 0 development tools"
    )
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("version", help="Print project version")
    doctor = actions.add_parser("doctor", help="Validate environment without modifying files")
    doctor.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    init = actions.add_parser("init", help="Create local data/log directories")
    init.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "version":
        print(__version__)
        return 0

    try:
        config = AppConfig.from_env()
        report = _doctor_report(config)
        if args.command == "init":
            Path(config.data_dir).mkdir(parents=True, exist_ok=True)
            logger = configure_logging(config, console=False)
            logger.info("Phase 0 local workspace initialized")
            report["initialized"] = True
    except (CQTError, OSError) as exc:
        error = exc.as_dict() if isinstance(exc, CQTError) else {
            "code": "FILESYSTEM_ERROR", "message": str(exc)
        }
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for key, value in report.items():
            print(f"{key}: {value}")
    return 0 if report["python_supported"] else 2
