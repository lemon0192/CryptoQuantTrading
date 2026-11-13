import json
import logging
from pathlib import Path

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.logging_config import LOGGER_NAME, configure_logging


def test_json_logging_and_repeat_setup(tmp_path: Path) -> None:
    config = AppConfig(data_dir=tmp_path, log_dir=tmp_path / "logs", json_logs=True)
    logger = configure_logging(config, console=False)
    logger.info("phase zero ready")
    assert len(logger.handlers) == 1
    assert logger.propagate is False
    entry = json.loads((config.log_dir / "cqt.log").read_text(encoding="utf-8").splitlines()[0])
    assert entry["message"] == "phase zero ready"
    assert entry["time"].endswith("+00:00")
    assert entry["logger"] == LOGGER_NAME
    assert entry["level"] == "INFO"

    logger = configure_logging(config, console=False)
    assert len(logger.handlers) == 1
    logger.info("configured again")
    lines = (config.log_dir / "cqt.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def test_logs_stay_within_project_namespace(tmp_path: Path) -> None:
    root = logging.getLogger()
    before = list(root.handlers)
    config = AppConfig(data_dir=tmp_path, log_dir=tmp_path / "logs")
    logger = configure_logging(config, console=False)
    assert list(root.handlers) == before
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
