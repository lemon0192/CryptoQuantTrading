"""Immutable Parquet snapshots and read-only DuckDB inspection."""

from __future__ import annotations

import hashlib
import os
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from cryptoquanttrading.data.quality import QualityReport, inspect_candles, validate_range
from cryptoquanttrading.domain.models import Candle, Exchange, Market, MarketKind, Timeframe
from cryptoquanttrading.errors import DataIntegrityError, StorageError
from cryptoquanttrading.storage.catalog import (
    SQLiteCatalog,
    _canonical_json,
    _from_ms,
    _timestamp_ms,
)

_PARQUET_SCHEMA_VERSION = 1
_SHA256_CHUNK_SIZE = 1024 * 1024
_MAX_SNAPSHOT_PARQUET_BYTES = 512 * 1024 * 1024


def _streaming_sha256(
    path: Path,
    *,
    chunk_size: int = _SHA256_CHUNK_SIZE,
    max_bytes: int | None = _MAX_SNAPSHOT_PARQUET_BYTES,
) -> str:
    """Compute SHA256 over a file in bounded chunks without loading it all into RAM."""
    hasher = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                raise DataIntegrityError(
                    f"snapshot Parquet file exceeds maximum allowed size ({max_bytes} bytes)"
                )
            hasher.update(chunk)
    return hasher.hexdigest()


def _dependencies():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise StorageError('Parquet snapshots require pyarrow: pip install -e "."') from exc
    return pa, pq


def _verified_path(catalog: SQLiteCatalog, record: dict[str, Any]) -> Path:
    # Do not accept caller-supplied SQL/path. Paths originate only from catalog.
    relative = Path(str(record["relative_path"]))
    target = (catalog.data_dir / relative).resolve()
    base = catalog.snapshot_dir.resolve()
    if not target.is_relative_to(base) or target.suffix != ".parquet":
        raise DataIntegrityError("unsafe snapshot path stored in catalog")
    if not target.is_file():
        raise StorageError("snapshot parquet file is missing")
    digest = _streaming_sha256(target)
    if digest != record["parquet_sha256"]:
        raise DataIntegrityError("snapshot Parquet SHA256 mismatch")
    return target


def snapshot_identity(
    market: Market,
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    rows: list[dict[str, Any]],
) -> str:
    payload = {
        "schema": _PARQUET_SCHEMA_VERSION,
        "exchange": market.exchange.value,
        "kind": market.kind.value,
        "symbol": market.symbol,
        "timeframe": timeframe.value,
        "start_ms": _timestamp_ms(start),
        "end_ms": _timestamp_ms(end),
        "rows": rows,
    }
    return "snap_" + hashlib.sha256(_canonical_json(payload)).hexdigest()[:32]


def _row_dicts(candles) -> list[dict[str, Any]]:
    return [
        {
            "open_ms": _timestamp_ms(c.open_time),
            "open": str(c.open),
            "high": str(c.high),
            "low": str(c.low),
            "close": str(c.close),
            "volume": str(c.volume),
            "available_ms": _timestamp_ms(c.known_at),
        }
        for c in candles
    ]


def create_snapshot(
    catalog: SQLiteCatalog,
    market: Market,
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    *,
    allow_gaps: bool = False,
) -> tuple[dict[str, Any], QualityReport]:
    """Freeze a data range into Parquet without modifying any older snapshot.

    All decimals are stored as strings, with no precision loss or float casting.
    Missing bars are never forward-filled. `allow_gaps` is explicit and recorded.
    """
    validate_range(start, end, timeframe)
    candles = catalog.get_candles(market, timeframe, start, end)
    quality = inspect_candles(market, timeframe, start, end, candles)
    if not quality.complete and not allow_gaps:
        raise DataIntegrityError(
            f"dataset has {quality.missing_count} missing bars; use 'quality' or --allow-gaps"
        )
    rows = _row_dicts(candles)
    snapshot_id = snapshot_identity(market, timeframe, start, end, rows)
    try:
        existing = catalog.get_snapshot(snapshot_id)
    except StorageError as exc:
        if str(exc) != "snapshot not found":
            raise
    else:
        _verified_path(catalog, existing)
        return existing, quality

    pa, pq = _dependencies()
    schema = pa.schema([
        pa.field("open_ms", pa.int64(), nullable=False),
        pa.field("open", pa.string(), nullable=False),
        pa.field("high", pa.string(), nullable=False),
        pa.field("low", pa.string(), nullable=False),
        pa.field("close", pa.string(), nullable=False),
        pa.field("volume", pa.string(), nullable=False),
        pa.field("available_ms", pa.int64(), nullable=False),
    ], metadata={b"cqt_schema": b"1", b"decimal_encoding": b"utf8-exact"})
    table = pa.Table.from_pylist(rows, schema=schema)
    relative = f"snapshots/{snapshot_id}.parquet"
    path = catalog.data_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        # Recover a Parquet file written just before a SQLite registration crash,
        # but do not register arbitrary/corrupt orphan bytes under a valid ID.
        try:
            if pq.read_table(path).to_pylist() != rows:
                raise DataIntegrityError("unregistered snapshot file conflicts with source candles")
        except DataIntegrityError:
            raise
        except Exception as exc:
            raise DataIntegrityError("unregistered snapshot Parquet file is unreadable") from exc
    else:
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=path.parent, prefix=".snapshot-", suffix=".parquet", delete=False
            ) as f:
                temp_name = f.name
            pq.write_table(table, temp_name, compression="zstd")
            if path.exists():
                raise DataIntegrityError("snapshot path was concurrently created")
            os.replace(temp_name, path)
        except DataIntegrityError:
            raise
        except Exception as exc:
            raise StorageError("failed to write Parquet snapshot") from exc
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
    digest = _streaming_sha256(path)
    record = {
        "id": snapshot_id,
        "exchange": market.exchange.value,
        "kind": market.kind.value,
        "symbol": market.symbol,
        "timeframe": timeframe.value,
        "start_ms": _timestamp_ms(start),
        "end_ms": _timestamp_ms(end),
        "row_count": len(rows),
        "missing_count": quality.missing_count,
        "relative_path": relative,
        "parquet_sha256": digest,
        "created_at": datetime.now(UTC).isoformat(),
    }
    catalog.register_snapshot(record)
    return record, quality


def query_snapshot(catalog: SQLiteCatalog, snapshot_id: str, *, limit: int = 20):
    """Load verified snapshot with DuckDB; no arbitrary SQL from caller."""
    if not 1 <= limit <= 1000:
        raise StorageError("query limit must be between 1 and 1000")
    record = catalog.get_snapshot(snapshot_id)
    path = _verified_path(catalog, record)
    try:
        import duckdb
    except ImportError as exc:
        raise StorageError('snapshot queries require duckdb: pip install -e "."') from exc
    try:
        with duckdb.connect(database=":memory:") as conn:
            result = conn.execute(
                """SELECT open_ms,open,high,low,close,volume,available_ms
                   FROM read_parquet(?) ORDER BY open_ms LIMIT ?""",
                [str(path), limit],
            )
            columns = [col[0] for col in result.description]
            return {
                "snapshot": record,
                "rows": [dict(zip(columns, row, strict=True)) for row in result.fetchall()],
            }
    except Exception as exc:
        raise StorageError("failed to query snapshot with DuckDB") from exc


def load_snapshot_candles(
    catalog: SQLiteCatalog, snapshot_id: str
) -> tuple[dict[str, Any], tuple[Candle, ...], dict[datetime, datetime]]:
    """Verify Parquet SHA256 and reconstruct immutable Candles and observed_at provenance."""
    record = catalog.get_snapshot(snapshot_id)
    path = _verified_path(catalog, record)
    _, pq = _dependencies()
    try:
        rows = pq.read_table(path).to_pylist()
    except Exception as exc:
        raise StorageError("failed to read Parquet snapshot") from exc

    market = Market(
        Exchange(str(record["exchange"])),
        MarketKind(str(record["kind"])),
        str(record["symbol"]),
    )
    timeframe = Timeframe(str(record["timeframe"]))
    rows_sorted = sorted(rows, key=lambda r: int(r["open_ms"]))

    try:
        candles = tuple(
            Candle(
                market=market,
                timeframe=timeframe,
                open_time=_from_ms(int(row["open_ms"])),
                open=Decimal(str(row["open"])),
                high=Decimal(str(row["high"])),
                low=Decimal(str(row["low"])),
                close=Decimal(str(row["close"])),
                volume=Decimal(str(row["volume"])),
                available_at=_from_ms(int(row["available_ms"])),
            )
            for row in rows_sorted
        )
    except Exception as exc:
        raise DataIntegrityError("snapshot Parquet rows failed domain validation") from exc

    start = _from_ms(int(record["start_ms"]))
    end = _from_ms(int(record["end_ms"]))
    raw_pages = catalog.list_raw_pages(market, timeframe, start, end)
    observed_by_open: dict[datetime, datetime] = {}
    if raw_pages and candles:
        intervals = sorted(
            (int(page["start_ms"]), int(page["end_ms"]), int(page["observed_ms"]))
            for page in raw_pages
        )
        p_idx = 0
        total_pages = len(intervals)
        active: list[tuple[int, int]] = []
        # Candles from snapshot parquet are ascending; if not, preserve correctness via sorted iteration.
        ordered_candles = (
            candles
            if all(candles[i].open_time <= candles[i + 1].open_time for i in range(len(candles) - 1))
            else sorted(candles, key=lambda c: c.open_time)
        )
        for candle in ordered_candles:
            open_ms = _timestamp_ms(candle.open_time)
            close_ms = _timestamp_ms(candle.close_time)
            while p_idx < total_pages and intervals[p_idx][0] <= open_ms:
                _, end_ms, obs_ms = intervals[p_idx]
                if end_ms > open_ms:
                    active.append((end_ms, obs_ms))
                p_idx += 1
            if active:
                active = [(end_ms, obs_ms) for end_ms, obs_ms in active if end_ms > open_ms]
                min_obs = min((obs_ms for _, obs_ms in active if obs_ms >= close_ms), default=None)
                if min_obs is not None:
                    observed_by_open[candle.open_time] = _from_ms(min_obs)

    return record, candles, observed_by_open
