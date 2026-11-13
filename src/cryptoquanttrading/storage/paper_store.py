"""SQLite persistence for ForwardPaperEngine checkpoints and deduplicated step audits (P7-D)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from cryptoquanttrading.core.paper.forward import ForwardPaperCheckpoint
from cryptoquanttrading.core.paper.wallet_runner import PaperStepAudit
from cryptoquanttrading.errors import StorageError


class PaperStore:
    """Durable restart-safe store in `paper_trading.sqlite3` separate from research/OHLCV catalogs."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "paper_trading.sqlite3"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with self._connect() as con:
                con.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS paper_checkpoints (
                        account_id TEXT PRIMARY KEY,
                        updated_at TEXT NOT NULL,
                        state_digest TEXT NOT NULL,
                        checkpoint_json TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS paper_step_audits (
                        account_id TEXT NOT NULL,
                        step_index INTEGER NOT NULL,
                        bar_open_time TEXT NOT NULL,
                        audit_json TEXT NOT NULL,
                        PRIMARY KEY (account_id, bar_open_time)
                    );
                    """
                )
        except sqlite3.Error as exc:
            raise StorageError("could not initialize paper trading SQLite store") from exc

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

    def has_checkpoint(self, account_id: str) -> bool:
        try:
            with self._connect() as con:
                row = con.execute(
                    "SELECT 1 FROM paper_checkpoints WHERE account_id = ?",
                    (account_id,),
                ).fetchone()
                return row is not None
        except sqlite3.Error as exc:
            raise StorageError("could not query paper checkpoint existence") from exc

    def save_checkpoint(
        self,
        checkpoint: ForwardPaperCheckpoint,
        *,
        saved_at: datetime | None = None,
    ) -> None:
        stamp = (saved_at or datetime.now(UTC)).isoformat()
        payload_json = json.dumps(
            checkpoint.as_dict(), sort_keys=True, ensure_ascii=False
        )
        try:
            with self._connect() as con:
                con.execute(
                    """
                    INSERT INTO paper_checkpoints (
                        account_id, updated_at, state_digest, checkpoint_json
                    ) VALUES (?, ?, ?, ?)
                    ON CONFLICT(account_id) DO UPDATE SET
                        updated_at = excluded.updated_at,
                        state_digest = excluded.state_digest,
                        checkpoint_json = excluded.checkpoint_json
                    """,
                    (
                        checkpoint.account_config.account_id,
                        stamp,
                        checkpoint.state_digest,
                        payload_json,
                    ),
                )
        except sqlite3.Error as exc:
            raise StorageError("could not persist paper checkpoint") from exc

    def load_checkpoint(self, account_id: str) -> ForwardPaperCheckpoint:
        try:
            with self._connect() as con:
                row = con.execute(
                    "SELECT state_digest, checkpoint_json FROM paper_checkpoints "
                    "WHERE account_id = ?",
                    (account_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            raise StorageError("could not read paper checkpoint") from exc
        if row is None:
            raise StorageError(f"paper checkpoint not found for account '{account_id}'")
        stored_digest, payload_str = row
        try:
            raw = json.loads(payload_str)
        except json.JSONDecodeError as exc:
            raise StorageError("corrupted paper checkpoint JSON") from exc
        if not isinstance(raw, dict):
            raise StorageError("invalid checkpoint payload structure")
        cp = ForwardPaperCheckpoint.from_dict(raw)
        if stored_digest != cp.state_digest:
            raise StorageError(
                f"stored paper checkpoint digest mismatch for '{account_id}': "
                f"{stored_digest} != {cp.state_digest}"
            )
        return cp

    def save_audits(self, account_id: str, audits: Sequence[PaperStepAudit]) -> int:
        inserted = 0
        try:
            with self._connect() as con:
                for audit in audits:
                    cur = con.execute(
                        """
                        INSERT OR IGNORE INTO paper_step_audits (
                            account_id, step_index, bar_open_time, audit_json
                        ) VALUES (?, ?, ?, ?)
                        """,
                        (
                            account_id,
                            audit.step_index,
                            audit.bar.open_time.isoformat(),
                            json.dumps(audit.as_dict(), sort_keys=True, ensure_ascii=False),
                        ),
                    )
                    inserted += cur.rowcount
            return inserted
        except sqlite3.Error as exc:
            raise StorageError("could not persist paper step audits") from exc

    def list_audits(self, account_id: str) -> list[dict[str, object]]:
        try:
            with self._connect() as con:
                rows = con.execute(
                    "SELECT audit_json FROM paper_step_audits WHERE account_id = ? "
                    "ORDER BY step_index ASC",
                    (account_id,),
                ).fetchall()
            return [json.loads(r[0]) for r in rows]
        except (sqlite3.Error, json.JSONDecodeError) as exc:
            raise StorageError("could not list paper step audits") from exc
