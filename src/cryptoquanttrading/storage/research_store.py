"""SQLite append-only research experiment provenance store (P6-A)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from cryptoquanttrading.core.research.experiments import ExperimentRecord
from cryptoquanttrading.errors import StorageError


class ResearchStore:
    """Persistent append-only experiment provenance catalog separate from OHLCV catalog."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "research_ledger.sqlite3"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with self._connect() as con:
                con.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS experiments (
                        experiment_id TEXT PRIMARY KEY,
                        spec_hash TEXT NOT NULL,
                        result_digest TEXT NOT NULL,
                        experiment_name TEXT NOT NULL,
                        strategy_id TEXT NOT NULL,
                        strategy_version TEXT NOT NULL,
                        snapshot_id TEXT,
                        snapshot_sha256 TEXT,
                        model_version TEXT,
                        prompt_version TEXT,
                        seed INTEGER NOT NULL,
                        recorded_at TEXT NOT NULL,
                        spec_json TEXT NOT NULL,
                        report_json TEXT NOT NULL,
                        tags_json TEXT NOT NULL,
                        notes TEXT NOT NULL
                    );
                    """
                )
        except sqlite3.Error as exc:
            raise StorageError("could not initialize research SQLite store") from exc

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

    def save_experiment(self, record: ExperimentRecord, *, include_series: bool = False) -> bool:
        """Append immutable experiment record; reject conflicting non-deterministic overwrites.

        Returns True if newly inserted, False if identical deterministic experiment already exists.
        """
        spec_json = json.dumps(record.spec.as_dict(), sort_keys=True, ensure_ascii=False)
        report_json = json.dumps(
            record.report.as_dict(include_series=include_series),
            sort_keys=True,
            ensure_ascii=False,
        )
        tags_json = json.dumps(list(record.tags), ensure_ascii=False)
        try:
            with self._connect() as con:
                existing = con.execute(
                    "SELECT spec_hash, result_digest FROM experiments WHERE experiment_id = ?",
                    (record.experiment_id,),
                ).fetchone()
                if existing is not None:
                    ex_spec, ex_res = existing
                    if ex_spec != record.spec.spec_hash or ex_res != record.result_digest:
                        raise StorageError(
                            f"non-deterministic conflict for {record.experiment_id}: "
                            f"stored ({ex_spec}, {ex_res}) != new ({record.spec.spec_hash}, {record.result_digest})"
                        )
                    return False
                con.execute(
                    """
                    INSERT INTO experiments (
                        experiment_id, spec_hash, result_digest, experiment_name,
                        strategy_id, strategy_version, snapshot_id, snapshot_sha256,
                        model_version, prompt_version, seed, recorded_at,
                        spec_json, report_json, tags_json, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.experiment_id,
                        record.spec.spec_hash,
                        record.result_digest,
                        record.spec.experiment_name,
                        record.spec.strategy_id,
                        record.spec.strategy_version,
                        record.spec.snapshot_id,
                        record.spec.snapshot_sha256,
                        record.spec.model_version,
                        record.spec.prompt_version,
                        record.spec.seed,
                        record.recorded_at.isoformat(),
                        spec_json,
                        report_json,
                        tags_json,
                        record.notes,
                    ),
                )
                return True
        except sqlite3.Error as exc:
            raise StorageError("could not persist experiment record") from exc

    def get_experiment(self, experiment_id: str) -> dict[str, object]:
        try:
            with self._connect() as con:
                row = con.execute(
                    """
                    SELECT experiment_id, spec_hash, result_digest, experiment_name,
                           strategy_id, strategy_version, snapshot_id, snapshot_sha256,
                           model_version, prompt_version, seed, recorded_at,
                           spec_json, report_json, tags_json, notes
                    FROM experiments WHERE experiment_id = ?
                    """,
                    (experiment_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            raise StorageError("could not load experiment record") from exc
        if row is None:
            raise StorageError(f"experiment not found in store: {experiment_id}")
        return {
            "experiment_id": row[0],
            "spec_hash": row[1],
            "result_digest": row[2],
            "experiment_name": row[3],
            "strategy_id": row[4],
            "strategy_version": row[5],
            "snapshot_id": row[6],
            "snapshot_sha256": row[7],
            "model_version": row[8],
            "prompt_version": row[9],
            "seed": row[10],
            "recorded_at": datetime.fromisoformat(row[11]).isoformat(),
            "spec": json.loads(row[12]),
            "report": json.loads(row[13]),
            "tags": json.loads(row[14]),
            "notes": row[15],
        }

    def list_experiments(self, *, limit: int = 50) -> list[dict[str, object]]:
        try:
            with self._connect() as con:
                rows = con.execute(
                    """
                    SELECT experiment_id, experiment_name, strategy_id, strategy_version,
                           snapshot_id, model_version, prompt_version, seed, spec_hash,
                           result_digest, recorded_at
                    FROM experiments
                    ORDER BY rowid DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        except sqlite3.Error as exc:
            raise StorageError("could not list experiments") from exc
        return [
            {
                "experiment_id": r[0],
                "experiment_name": r[1],
                "strategy_id": r[2],
                "strategy_version": r[3],
                "snapshot_id": r[4],
                "model_version": r[5],
                "prompt_version": r[6],
                "seed": r[7],
                "spec_hash": r[8],
                "result_digest": r[9],
                "recorded_at": r[10],
            }
            for r in rows
        ]
