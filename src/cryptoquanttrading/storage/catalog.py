"""SQLite catalog, canonical candle staging, and provenance metadata.

No external dependencies: importing data never requires Parquet or DuckDB.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from cryptoquanttrading.domain.models import Candle, Market, Timeframe
from cryptoquanttrading.errors import DataIntegrityError, StorageError

if TYPE_CHECKING:
    from cryptoquanttrading.adapters.exchanges.bybit import KlineBatch

SCHEMA_VERSION = 1
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _timestamp_ms(t: datetime) -> int:
    return (t - _EPOCH) // timedelta(milliseconds=1)


def _from_ms(value: int) -> datetime:
    return _EPOCH + timedelta(milliseconds=value)


def _canonical_json(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _atomic_write(target: Path, raw: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".stage-", delete=False) as fh:
            temp_name = fh.name
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp_name, target)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


class SQLiteCatalog:
    """Indexed, idempotent candle staging + raw response file catalog.

    Designed for one writer. WAL plus short SQLite transactions are used; CLI
    remains single-process in phases 1-2.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "catalog.sqlite3"
        self.raw_dir = self.data_dir / "raw" / "bybit"
        self.snapshot_dir = self.data_dir / "snapshots"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with self._connect() as con:
                con.executescript("""
                CREATE TABLE IF NOT EXISTS schema_meta (version INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS candles (
                    exchange TEXT NOT NULL, kind TEXT NOT NULL, symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL, open_ms INTEGER NOT NULL,
                    open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL,
                    close TEXT NOT NULL, volume TEXT NOT NULL, available_ms INTEGER,
                    PRIMARY KEY(exchange, kind, symbol, timeframe, open_ms)
                );
                CREATE TABLE IF NOT EXISTS raw_pages (
                    id TEXT PRIMARY KEY, exchange TEXT NOT NULL, kind TEXT NOT NULL,
                    symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
                    start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
                    observed_ms INTEGER NOT NULL, relative_path TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    id TEXT PRIMARY KEY, exchange TEXT NOT NULL, kind TEXT NOT NULL,
                    symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
                    start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
                    row_count INTEGER NOT NULL, missing_count INTEGER NOT NULL,
                    relative_path TEXT NOT NULL, parquet_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_raw_pages_lookup
                    ON raw_pages(exchange, kind, symbol, timeframe, start_ms, end_ms);
                """)
                rows = con.execute("SELECT version FROM schema_meta").fetchall()
                if not rows:
                    con.execute("INSERT INTO schema_meta VALUES (?)", (SCHEMA_VERSION,))
                elif len(rows) != 1 or rows[0][0] != SCHEMA_VERSION:
                    raise StorageError("unsupported catalog schema version")
        except sqlite3.Error as exc:
            raise StorageError("could not initialize SQLite catalog") from exc

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=30)
        try:
            con.execute("PRAGMA busy_timeout=30000")
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=FULL")
            with con:
                yield con
        finally:
            con.close()

    @staticmethod
    def _rows(candles: tuple[Candle, ...]) -> list[tuple[object, ...]]:
        return [(
            c.market.exchange.value, c.market.kind.value, c.market.symbol,
            c.timeframe.value, _timestamp_ms(c.open_time), str(c.open), str(c.high),
            str(c.low), str(c.close), str(c.volume),
            _timestamp_ms(c.available_at) if c.available_at is not None else None,
        ) for c in candles]

    def save_batch(self, market: Market, timeframe: Timeframe, batch: KlineBatch) -> int:
        """Reject conflicting duplicates and register each raw API envelope.

        Raw files are content-addressed, saved before the transaction. In a crash,
        unreferenced immutable raw files can remain, but catalog rows stay atomic.
        """
        rows = self._rows(batch.candles)
        for candle in batch.candles:
            if candle.market != market or candle.timeframe != timeframe:
                raise DataIntegrityError("batch market/timeframe mismatch")
        raw_entries: list[tuple[object, ...]] = []
        for page in batch.pages:
            envelope = {
                "source": "bybit-v5-public-kline",
                "request_url": page.request_url,
                "requested_start": page.start.isoformat(),
                "requested_end": page.end.isoformat(),
                "observed_at": page.observed_at.isoformat(),
                "payload": page.payload,
            }
            raw = _canonical_json(envelope)
            digest = hashlib.sha256(raw).hexdigest()
            relative = f"raw/bybit/{digest}.json"
            target = self.data_dir / relative
            if not target.exists():
                _atomic_write(target, raw)
            elif hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise DataIntegrityError("existing raw file failed SHA256 validation")
            raw_entries.append((
                digest, market.exchange.value, market.kind.value, market.symbol,
                timeframe.value, _timestamp_ms(page.start), _timestamp_ms(page.end),
                _timestamp_ms(page.observed_at), relative, digest,
            ))
        try:
            with self._connect() as con:
                inserted = 0
                if rows:
                    open_times = [int(r[4]) for r in rows]
                    existing_rows = con.execute(
                        """
                        SELECT open_ms, open, high, low, close, volume, available_ms
                        FROM candles
                        WHERE exchange=? AND kind=? AND symbol=? AND timeframe=?
                          AND open_ms>=? AND open_ms<=?
                        """,
                        (
                            market.exchange.value,
                            market.kind.value,
                            market.symbol,
                            timeframe.value,
                            min(open_times),
                            max(open_times),
                        ),
                    ).fetchall()
                    existing_map: dict[int, tuple[object, ...]] = {
                        int(ex[0]): (
                            Decimal(ex[1]),
                            Decimal(ex[2]),
                            Decimal(ex[3]),
                            Decimal(ex[4]),
                            Decimal(ex[5]),
                            ex[6],
                        )
                        for ex in existing_rows
                    }
                    to_insert: list[tuple[object, ...]] = []
                    for row in rows:
                        open_ms = int(row[4])
                        new_vals = (
                            Decimal(row[5]),
                            Decimal(row[6]),
                            Decimal(row[7]),
                            Decimal(row[8]),
                            Decimal(row[9]),
                            row[10],
                        )
                        existing = existing_map.get(open_ms)
                        if existing is not None:
                            if existing != new_vals:
                                raise DataIntegrityError("conflicting revision of existing OHLCV candle")
                            continue
                        existing_map[open_ms] = new_vals
                        to_insert.append(row)
                    if to_insert:
                        con.executemany(
                            "INSERT INTO candles VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            to_insert,
                        )
                        inserted = len(to_insert)
                con.executemany("INSERT OR IGNORE INTO raw_pages VALUES (?,?,?,?,?,?,?,?,?,?)", raw_entries)
            return inserted
        except sqlite3.Error as exc:
            raise StorageError("failed to persist candle batch") from exc

    def count(self, market: Market, timeframe: Timeframe, start: datetime, end: datetime) -> int:
        try:
            with self._connect() as con:
                row = con.execute("""
                    SELECT count(*) FROM candles WHERE exchange=? AND kind=? AND symbol=?
                      AND timeframe=? AND open_ms>=? AND open_ms<?
                """, (market.exchange.value, market.kind.value, market.symbol,
                      timeframe.value, _timestamp_ms(start), _timestamp_ms(end))).fetchone()
                return int(row[0])
        except sqlite3.Error as exc:
            raise StorageError("failed to count candles") from exc

    def get_candles(
        self, market: Market, timeframe: Timeframe, start: datetime, end: datetime
    ) -> tuple[Candle, ...]:
        try:
            with self._connect() as con:
                rows = con.execute("""
                    SELECT open_ms,open,high,low,close,volume,available_ms FROM candles
                    WHERE exchange=? AND kind=? AND symbol=? AND timeframe=?
                      AND open_ms>=? AND open_ms<? ORDER BY open_ms
                """, (market.exchange.value, market.kind.value, market.symbol,
                      timeframe.value, _timestamp_ms(start), _timestamp_ms(end))).fetchall()
        except sqlite3.Error as exc:
            raise StorageError("failed to load candles") from exc
        try:
            return tuple(Candle(
                market=market, timeframe=timeframe, open_time=_from_ms(row[0]),
                open=Decimal(row[1]), high=Decimal(row[2]), low=Decimal(row[3]),
                close=Decimal(row[4]), volume=Decimal(row[5]),
                available_at=_from_ms(row[6]) if row[6] is not None else None,
            ) for row in rows)
        except (ValueError, ArithmeticError) as exc:
            raise DataIntegrityError("invalid persisted candle") from exc

    def register_snapshot(self, record: dict[str, object]) -> None:
        try:
            with self._connect() as con:
                previous = con.execute("SELECT parquet_sha256 FROM snapshots WHERE id=?", (
                    record["id"],
                )).fetchone()
                if previous is not None:
                    if previous[0] != record["parquet_sha256"]:
                        raise DataIntegrityError("snapshot identity collides with different parquet")
                    return
                con.execute("""INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (
                    record["id"], record["exchange"], record["kind"], record["symbol"],
                    record["timeframe"], record["start_ms"], record["end_ms"],
                    record["row_count"], record["missing_count"], record["relative_path"],
                    record["parquet_sha256"], record["created_at"],
                ))
        except sqlite3.Error as exc:
            raise StorageError("failed to register snapshot") from exc

    def get_snapshot(self, snapshot_id: str) -> dict[str, object]:
        try:
            with self._connect() as con:
                con.row_factory = sqlite3.Row
                row = con.execute("SELECT * FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
                if row is None:
                    raise StorageError("snapshot not found")
                return dict(row)
        except sqlite3.Error as exc:
            raise StorageError("failed to find snapshot") from exc

    def list_snapshots(self) -> list[dict[str, object]]:
        try:
            with self._connect() as con:
                con.row_factory = sqlite3.Row
                return [dict(row) for row in con.execute(
                    "SELECT * FROM snapshots ORDER BY created_at DESC, id"
                ).fetchall()]
        except sqlite3.Error as exc:
            raise StorageError("failed to list snapshots") from exc

    def list_raw_pages(
        self, market: Market, timeframe: Timeframe, start: datetime, end: datetime
    ) -> list[dict[str, object]]:
        """Return raw API provenance envelopes overlapping [start, end)."""
        start_ms = _timestamp_ms(start)
        end_ms = _timestamp_ms(end)
        try:
            with self._connect() as con:
                con.row_factory = sqlite3.Row
                rows = con.execute(
                    """
                    SELECT id, exchange, kind, symbol, timeframe,
                           start_ms, end_ms, observed_ms, relative_path, payload_sha256
                    FROM raw_pages
                    WHERE exchange=? AND kind=? AND symbol=? AND timeframe=?
                      AND end_ms > ? AND start_ms < ?
                    ORDER BY observed_ms, start_ms, id
                    """,
                    (
                        market.exchange.value,
                        market.kind.value,
                        market.symbol,
                        timeframe.value,
                        start_ms,
                        end_ms,
                    ),
                ).fetchall()
                return [dict(row) for row in rows]
        except sqlite3.Error as exc:
            raise StorageError("failed to list raw pages") from exc
