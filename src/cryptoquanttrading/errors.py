"""Stable application exception categories; no secret-bearing error payloads."""

from __future__ import annotations


class CQTError(Exception):
    """Base typed error. `code` is safe for machine-readable callers."""

    code = "CQT_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


class ConfigError(CQTError):
    code = "CONFIG_ERROR"


class ValidationError(CQTError):
    code = "VALIDATION_ERROR"


class DataSourceError(CQTError):
    code = "DATA_SOURCE_ERROR"


class DataIntegrityError(CQTError):
    code = "DATA_INTEGRITY_ERROR"


class StorageError(CQTError):
    code = "STORAGE_ERROR"


class StrategyError(CQTError):
    code = "STRATEGY_ERROR"


class SimulationError(CQTError):
    code = "SIMULATION_ERROR"
