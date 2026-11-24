"""Data collection, quality inspection, and DuckDB snapshot ViewModel (P8-B)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from cryptoquanttrading.adapters.exchanges.bybit import BybitKlineSource, KlineBatch, RawPage
from cryptoquanttrading.data.ingest import collect
from cryptoquanttrading.data.quality import inspect_candles, validate_range
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.storage.catalog import SQLiteCatalog
from cryptoquanttrading.storage.snapshots import create_snapshot, query_snapshot
from cryptoquanttrading.ui.workers import CancellationToken


def parse_utc_timestamp(value: str, label: str = "timestamp") -> datetime:
    """Parse strict timezone-aware ISO-8601 UTC timestamp matching CLI semantics."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} must be a non-empty ISO UTC timestamp")
    normalized = value.strip()
    if normalized.endswith(("Z", "z")):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(f"invalid {label} ISO timestamp: {value!r}") from exc
    if dt.tzinfo is None:
        raise ValidationError(f"{label} must include UTC timezone offset or 'Z'")
    return dt


def parse_market_range(
    symbol: str,
    timeframe_str: str,
    start_iso: str,
    end_iso: str,
) -> tuple[Market, Timeframe, datetime, datetime]:
    """Validate market, timeframe, and UTC range identically to CLI commands."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        raise ValidationError("symbol must be non-empty")
    try:
        timeframe = Timeframe(timeframe_str.strip())
    except ValueError as exc:
        raise ValidationError(f"unsupported timeframe: {timeframe_str!r}") from exc
    start = parse_utc_timestamp(start_iso, "start")
    end = parse_utc_timestamp(end_iso, "end")
    validate_range(start, end, timeframe)
    return Market(Exchange.BYBIT, MarketKind.SPOT, clean_sym), timeframe, start, end


@dataclass(frozen=True, slots=True)
class SnapshotSummaryRow:
    """Tabular metadata row displayed in the Data Catalog workspace."""

    snapshot_id: str
    symbol: str
    timeframe: str
    row_count: int
    missing_count: int
    parquet_sha256: str
    created_at: str
    start_ms: int
    end_ms: int

    @property
    def short_hash(self) -> str:
        return self.parquet_sha256[:12]

    def as_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.snapshot_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "row_count": self.row_count,
            "missing_count": self.missing_count,
            "parquet_sha256": self.parquet_sha256,
            "short_hash": self.short_hash,
            "created_at": self.created_at,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
        }


SourceFactory = Callable[[], BybitKlineSource]

SAMPLE_SYMBOL = "SAMPLEUSDT"
SAMPLE_BAR_COUNT = 480
SAMPLE_START = datetime(2025, 1, 1, tzinfo=UTC)


def build_sample_candles(market: Market, timeframe: Timeframe, count: int) -> list[Candle]:
    """Deterministic trend + cycle price path (pure integer math, reproducible hash)."""
    out: list[Candle] = []
    prev_close = Decimal("100.00")
    for i in range(count):
        # Piecewise waves: rising, falling, ranging segments so every strategy trades.
        phase = i % 96
        wave = phase if phase < 48 else 96 - phase
        trend = Decimal(i // 96 % 2 * 2 - 1) * Decimal("0.05") * Decimal(i % 96)
        close = (Decimal("100") + Decimal(wave) * Decimal("0.6") + trend).quantize(Decimal("0.01"))
        open_ = prev_close
        high = max(open_, close) + Decimal("0.35")
        low = min(open_, close) - Decimal("0.35")
        volume = Decimal(10 + (i * 7) % 23)
        out.append(
            Candle(market, timeframe, SAMPLE_START + timeframe.duration * i, open_, high, low, close, volume)
        )
        prev_close = close
    return out


class DataCatalogViewModel:
    """Headless Application Service coordinator invoking exact CLI ingest/quality/snapshot APIs."""

    def __init__(
        self,
        data_dir: Path,
        *,
        source_factory: SourceFactory | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._source_factory: SourceFactory = (
            source_factory if source_factory is not None else BybitKlineSource
        )

    def _catalog(self) -> SQLiteCatalog:
        return SQLiteCatalog(self._data_dir)

    def list_snapshots(self) -> list[dict[str, object]]:
        """Return immutable snapshots stored in SQLiteCatalog."""
        if not (self._data_dir / "catalog.sqlite3").exists():
            return []
        rows = self._catalog().list_snapshots()
        return [
            SnapshotSummaryRow(
                snapshot_id=str(row["id"]),
                symbol=str(row["symbol"]),
                timeframe=str(row["timeframe"]),
                row_count=int(row["row_count"]),
                missing_count=int(row["missing_count"]),
                parquet_sha256=str(row["parquet_sha256"]),
                created_at=str(row["created_at"]),
                start_ms=int(row["start_ms"]),
                end_ms=int(row["end_ms"]),
            ).as_dict()
            for row in rows
        ]

    def inspect_quality(
        self,
        *,
        symbol: str,
        timeframe: str,
        start_iso: str,
        end_iso: str,
    ) -> dict[str, object]:
        """Run exact CLI-equivalent range quality inspection on local catalog."""
        market, tf, start, end = parse_market_range(symbol, timeframe, start_iso, end_iso)
        catalog = self._catalog()
        candles = catalog.get_candles(market, tf, start, end)
        report = inspect_candles(market, tf, start, end, candles)
        return report.as_dict()

    def collect_and_snapshot(
        self,
        *,
        symbol: str,
        timeframe: str,
        start_iso: str,
        end_iso: str,
        create_frozen_snapshot: bool = True,
        allow_gaps: bool = False,
        token: CancellationToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, object]:
        """Collect read-only OHLCV windows and optionally freeze an immutable Parquet snapshot."""
        market, tf, start, end = parse_market_range(symbol, timeframe, start_iso, end_iso)
        catalog = self._catalog()
        source = self._source_factory()

        def _on_window(idx: int, total: int) -> None:
            if progress_cb is not None:
                progress_cb(idx, total, f"Fetched window {idx}/{total}")
            if token is not None:
                token.raise_if_cancelled()

        result = collect(
            source,
            catalog,
            market,
            tf,
            start,
            end,
            on_window=_on_window,
        )
        payload: dict[str, Any] = result.as_dict()
        if create_frozen_snapshot:
            if token is not None:
                token.raise_if_cancelled()
            snap_record, _quality = create_snapshot(
                catalog,
                market,
                tf,
                start,
                end,
                allow_gaps=allow_gaps,
            )
            payload["snapshot_id"] = snap_record["id"]
            payload["parquet_sha256"] = snap_record["parquet_sha256"]
        return payload

    def create_sample_snapshot(self, *, bars: int = SAMPLE_BAR_COUNT) -> dict[str, object]:
        """Create a deterministic offline sample snapshot (no network) for first-run onboarding.

        Uses the dedicated ``SAMPLEUSDT`` symbol so real exchange data is never overwritten.
        Re-running is idempotent: identical candles produce an identical Parquet hash.
        """
        count = max(60, min(5000, int(bars)))
        market = Market(Exchange.BYBIT, MarketKind.SPOT, SAMPLE_SYMBOL)
        tf = Timeframe.HOUR_1
        candles = build_sample_candles(market, tf, count)
        start = candles[0].open_time
        end = candles[-1].open_time + tf.duration
        page = RawPage(
            start,
            end,
            end,
            "offline://sample-data/deterministic",
            {"retCode": 0, "result": {"category": "spot", "symbol": SAMPLE_SYMBOL, "list": []}},
        )
        catalog = self._catalog()
        inserted = catalog.save_batch(market, tf, KlineBatch(tuple(candles), (page,)))
        snap_record, quality = create_snapshot(catalog, market, tf, start, end)
        return {
            "snapshot_id": str(snap_record["id"]),
            "parquet_sha256": str(snap_record["parquet_sha256"]),
            "inserted_candles": int(inserted),
            "row_count": count,
            "quality": quality.as_dict() if hasattr(quality, "as_dict") else dict(quality),
        }

    def query_snapshot(self, snapshot_id: str, *, limit: int = 20) -> dict[str, object]:
        """Verify Parquet SHA256 and inspect snapshot rows via read-only DuckDB."""
        if not isinstance(snapshot_id, str) or not snapshot_id.strip():
            raise ValidationError("snapshot_id must be non-empty")
        return query_snapshot(self._catalog(), snapshot_id.strip(), limit=int(limit))
