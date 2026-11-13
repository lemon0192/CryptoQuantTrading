"""Configuration is deterministic and rejects malformed environment settings."""

from pathlib import Path

import pytest

from cryptoquanttrading.config import AppConfig
from cryptoquanttrading.errors import ConfigError


def test_custom_paths_are_normalized(tmp_path: Path) -> None:
    data = tmp_path / "research"
    config = AppConfig.from_env({"CQT_DATA_DIR": str(data), "CQT_JSON_LOGS": "YES"})
    assert config.data_dir == data.resolve()
    assert config.log_dir == (data / "logs").resolve()
    assert config.json_logs is True
    assert config.log_level == "INFO"
    assert not data.exists(), "config parsing must not create directories"


def test_custom_log_dir_and_case_insensitive_level(tmp_path: Path) -> None:
    config = AppConfig.from_env(
        {"CQT_DATA_DIR": str(tmp_path / "data"), "CQT_LOG_DIR": str(tmp_path / "custom"),
         "CQT_LOG_LEVEL": "warning", "CQT_JSON_LOGS": "off"}
    )
    assert config.log_dir == (tmp_path / "custom").resolve()
    assert config.log_level == "WARNING"
    assert config.json_logs is False


@pytest.mark.parametrize("level", ["VERBOSE", "", "INFO;DELETE"])
def test_invalid_level(level: str) -> None:
    with pytest.raises(ConfigError, match="CQT_LOG_LEVEL"):
        AppConfig.from_env({"CQT_LOG_LEVEL": level})


@pytest.mark.parametrize("value", ["possibly", "", "TRUE yes", "2"])
def test_invalid_bool(value: str) -> None:
    with pytest.raises(ConfigError, match="CQT_JSON_LOGS"):
        AppConfig.from_env({"CQT_JSON_LOGS": value})


def test_blank_path_rejected() -> None:
    with pytest.raises(ConfigError, match="CQT_DATA_DIR"):
        AppConfig.from_env({"CQT_DATA_DIR": "   "})
