from cryptoquanttrading.errors import (
    CQTError,
    ConfigError,
    DataIntegrityError,
    DataSourceError,
    SimulationError,
    StorageError,
    StrategyError,
    ValidationError,
)


def test_machine_readable_codes_are_distinct() -> None:
    classes = [ConfigError, ValidationError, DataSourceError, DataIntegrityError,
               StorageError, StrategyError, SimulationError]
    codes = [exception("test").as_dict()["code"] for exception in classes]
    assert len(set(codes)) == len(codes)
    assert all(issubclass(exception, CQTError) for exception in classes)
