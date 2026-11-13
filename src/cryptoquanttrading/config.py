"""Validated, immutable environment configuration. No implicit filesystem writes."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from cryptoquanttrading.errors import ConfigError

_ALLOWED_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_TRUE_VALUES = frozenset({"true", "1", "yes", "on"})
_FALSE_VALUES = frozenset({"false", "0", "no", "off"})


def _default_data_dir(env: Mapping[str, str]) -> Path:
    if os.name == "nt":
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "CryptoQuantTrading"
    base = env.get("XDG_DATA_HOME")
    if base:
        return Path(base).expanduser() / "cryptoquanttrading"
    return Path.home() / ".local" / "share" / "cryptoquanttrading"


def _parse_boolean(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ConfigError("CQT_JSON_LOGS must be true/false, yes/no, on/off or 1/0")


def _path_setting(raw: str, key: str) -> Path:
    if not raw.strip():
        raise ConfigError(f"{key} cannot be blank")
    return Path(raw).expanduser().resolve(strict=False)


@dataclass(frozen=True, slots=True)
class AppConfig:
    data_dir: Path
    log_dir: Path
    log_level: str = "INFO"
    json_logs: bool = False

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AppConfig:
        env = os.environ if environ is None else environ
        data_dir = _path_setting(
            env.get("CQT_DATA_DIR", str(_default_data_dir(env))), "CQT_DATA_DIR"
        )
        log_dir = _path_setting(env.get("CQT_LOG_DIR", str(data_dir / "logs")), "CQT_LOG_DIR")
        level = env.get("CQT_LOG_LEVEL", "INFO").strip().upper()
        if level not in _ALLOWED_LEVELS:
            raise ConfigError(f"CQT_LOG_LEVEL must be one of: {', '.join(sorted(_ALLOWED_LEVELS))}")
        json_logs = _parse_boolean(env.get("CQT_JSON_LOGS", "false"))
        return cls(data_dir=data_dir, log_dir=log_dir, log_level=level, json_logs=json_logs)
