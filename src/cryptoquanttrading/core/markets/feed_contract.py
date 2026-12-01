"""Phase 12 unified data-collection contract: fetch -> normalize -> stamp available_at -> fallback.

Pure domain module (`core/`): zero network, DB, or UI imports.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol, runtime_checkable

from cryptoquanttrading.domain.instruments import MarketTheater


class DataSourceKind(StrEnum):
    MARKET_BARS = "market_bars"
    NEWS = "news"
    DISCLOSURE = "disclosure"
    MACRO_INDICATOR = "macro_indicator"


@dataclass(frozen=True, slots=True)
class NormalizedSourceRecord:
    """Common envelope guaranteeing UTC `available_at` on every collected observation."""

    record_id: str
    kind: DataSourceKind
    theater: MarketTheater
    symbol_or_topic: str
    source_name: str
    observed_at: datetime
    available_at: datetime
    payload: object

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None or self.available_at.tzinfo is None:
            raise ValueError("observed_at and available_at must be timezone-aware UTC datetimes")
        if self.available_at.astimezone(UTC) < self.observed_at.astimezone(UTC):
            raise ValueError("available_at cannot precede observed_at")


@dataclass(frozen=True, slots=True)
class UnifiedSourceResult:
    """Result returned by any Phase 12+ data source adapter (live, cached, or fallback)."""

    source_name: str
    kind: DataSourceKind
    theater: MarketTheater
    status: str  # ok | cached | fallback | error
    records: tuple[NormalizedSourceRecord, ...]
    fetched_at_utc: datetime
    warning: str = ""

    def as_status_dict(self) -> dict[str, object]:
        return {
            "name": self.source_name,
            "kind": self.kind.value,
            "theater": self.theater.value,
            "status": self.status,
            "item_count": len(self.records),
            "last_ok_at": self.fetched_at_utc.astimezone(UTC).strftime("%H:%M UTC"),
            "message": self.warning or f"{self.source_name} 정상 수신 ({len(self.records)}건)",
        }


@runtime_checkable
class UnifiedDataSource(Protocol):
    """Unified interface for all market-bar, news, disclosure, and macro adapters."""

    source_name: str
    kind: DataSourceKind
    theater: MarketTheater

    def collect(self, *, symbol: str = "", as_of: datetime | None = None) -> UnifiedSourceResult:
        """Fetch raw data, normalize items, stamp UTC `available_at`, and fall back safely."""


def run_unified_sources(
    sources: Sequence[UnifiedDataSource],
    *,
    symbol: str = "",
    as_of: datetime | None = None,
) -> tuple[UnifiedSourceResult, ...]:
    """Execute sources sequentially or via wrapper while isolating per-source exceptions."""
    now_utc = (
        as_of.astimezone(UTC)
        if as_of is not None and as_of.tzinfo
        else (as_of.replace(tzinfo=UTC) if as_of is not None else datetime.now(tz=UTC))
    )
    results: list[UnifiedSourceResult] = []
    for src in sources:
        try:
            results.append(src.collect(symbol=symbol, as_of=now_utc))
        except Exception as exc:
            results.append(
                UnifiedSourceResult(
                    source_name=getattr(src, "source_name", "unknown"),
                    kind=getattr(src, "kind", DataSourceKind.MACRO_INDICATOR),
                    theater=getattr(src, "theater", MarketTheater.MACRO),
                    status="error",
                    records=(),
                    fetched_at_utc=now_utc,
                    warning=f"소스 수집 실패 후 안전 격리: {type(exc).__name__}",
                )
            )
    return tuple(results)
