"""Application-specific logging; rotating file logs and UTC JSON formatting."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from cryptoquanttrading.config import AppConfig

LOGGER_NAME = "cryptoquanttrading"


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            message["exception"] = self.formatException(record.exc_info)
        return json.dumps(message, ensure_ascii=False, default=str)


def configure_logging(config: AppConfig, *, console: bool = True) -> logging.Logger:
    """Configure only our namespace; repeated calls do not accumulate handlers.

    This function creates the log directory intentionally. Do not pass API secrets
    or user-controlled authentication headers to log messages.
    """
    config.log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(config.log_level)
    logger.propagate = False

    for existing in list(logger.handlers):
        logger.removeHandler(existing)
        existing.close()

    formatter: logging.Formatter = (
        JsonLogFormatter()
        if config.json_logs
        else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    file_handler = RotatingFileHandler(
        config.log_dir / "cqt.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        logger.addHandler(stream)
    return logger
