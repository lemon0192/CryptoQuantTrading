"""Local-only records for reports, scenario minutes, and manually entered holdings."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


class Phase16Store:
    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "situation_extensions.sqlite3"
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS scheduled_reports (
                    slot TEXT PRIMARY KEY, planned_at TEXT NOT NULL, state TEXT NOT NULL,
                    attempted_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_report_time ON scheduled_reports(planned_at);
                CREATE TABLE IF NOT EXISTS scheduled_report_analysis (
                    slot TEXT PRIMARY KEY REFERENCES scheduled_reports(slot), payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS scenario_exercises (
                    seq INTEGER PRIMARY KEY, exercise_id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS scenario_debates (
                    exercise_id TEXT PRIMARY KEY REFERENCES scenario_exercises(exercise_id), payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS holding_positions (
                    symbol TEXT PRIMARY KEY, quantity TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS holding_prices (
                    symbol TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_ai_usage (
                    day TEXT PRIMARY KEY, calls INTEGER NOT NULL
                );
            """)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys = ON")
                yield db
        finally:
            db.close()

    def reports_since(self, since: datetime, limit: int = 60) -> list[dict]:
        with self._db() as db:
            rows = db.execute("""
                SELECT r.payload, a.payload AS analysis FROM scheduled_reports r LEFT JOIN scheduled_report_analysis a USING(slot)
                WHERE r.planned_at >= ? ORDER BY r.planned_at DESC, r.slot LIMIT ?
            """, (since.isoformat(), limit))
            return [{**json.loads(row[0]), "analysis": json.loads(row[1]) if row[1] else None} for row in rows]

    def report(self, slot: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT payload FROM scheduled_reports WHERE slot=?", (slot,)).fetchone()
            return json.loads(row[0]) if row else None

    def report_analysis(self, slot: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT payload FROM scheduled_report_analysis WHERE slot=?", (slot,)).fetchone()
            return json.loads(row[0]) if row else None

    def save_report_analysis(self, slot: str, report_created_at: str, payload: dict) -> None:
        with self._db() as db:
            db.execute("""INSERT INTO scheduled_report_analysis
                SELECT ?, ? FROM scheduled_reports WHERE slot=? AND json_extract(payload, '$.created_at')=?
                ON CONFLICT(slot) DO UPDATE SET payload=excluded.payload
                WHERE json_extract(scheduled_report_analysis.payload, '$.mode') <> 'baze_ai' OR ?='baze_ai'
            """, (slot, self._json(payload), slot, report_created_at, payload["mode"]))

    def report_attempts(self, since: datetime) -> dict[str, tuple[str, datetime]]:
        with self._db() as db:
            return {row[0]: (row[1], datetime.fromisoformat(row[2])) for row in db.execute(
                "SELECT slot, state, attempted_at FROM scheduled_reports WHERE planned_at >= ?", (since.isoformat(),),
            )}

    def save_report(self, payload: dict) -> None:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            slot, attempted = payload["id"], payload["created_at"]
            prior = db.execute("SELECT * FROM scheduled_reports WHERE slot=?", (slot,)).fetchone()
            if prior is None:
                db.execute("INSERT INTO scheduled_reports VALUES (?, ?, ?, ?, ?)",
                           (slot, payload["scheduled_at"], payload["status"], attempted, self._json(payload)))
                return
            if prior["state"] == "ready" or prior["attempted_at"] > attempted:
                return
            previous = json.loads(prior["payload"])
            before = {row["symbol"]: row for row in previous["observations"]}

            def quality(row: dict) -> int:
                return 2 if row["change_pct"] is not None else int(row["close"] is not None)

            merged = [max((before.get(row["symbol"], row), row), key=quality) for row in payload["observations"]]
            if sum(map(quality, merged)) <= sum(map(quality, before.values())):
                db.execute("UPDATE scheduled_reports SET attempted_at=? WHERE slot=?", (attempted, slot))
                return
            payload = {**payload, "observations": merged,
                       "status": "ready" if all(quality(row) == 2 for row in merged) else "partial"}
            if previous.get("headlines"):
                payload["headlines"] = previous["headlines"]
            db.execute("UPDATE scheduled_reports SET state=?, attempted_at=?, payload=? WHERE slot=?",
                       (payload["status"], attempted, self._json(payload), slot))
            db.execute("DELETE FROM scheduled_report_analysis WHERE slot=?", (slot,))

    @staticmethod
    def _json(payload: dict) -> str:
        return json.dumps(payload, ensure_ascii=False, allow_nan=False)

    def save_exercise(self, payload: dict) -> None:
        with self._db() as db:
            db.execute("INSERT INTO scenario_exercises (exercise_id, payload) VALUES (?, ?)", (payload["id"], self._json(payload)))

    def save_debate(self, exercise_id: str, payload: dict) -> None:
        with self._db() as db:
            db.execute("""INSERT INTO scenario_debates VALUES (?, ?)
                ON CONFLICT(exercise_id) DO UPDATE SET payload=excluded.payload
                WHERE json_extract(scenario_debates.payload, '$.mode') <> 'baze_ai' OR ?='baze_ai'
            """, (exercise_id, self._json(payload), payload["mode"]))

    def exercises(self, limit: int = 20, exercise_id: str | None = None) -> list[dict]:
        with self._db() as db:
            rows = db.execute("""
                SELECT e.payload, d.payload AS debate FROM scenario_exercises e
                LEFT JOIN scenario_debates d ON e.exercise_id = d.exercise_id
                WHERE (? IS NULL OR e.exercise_id = ?) ORDER BY e.seq DESC LIMIT ?
            """, (exercise_id, exercise_id, limit))
            return [{**json.loads(row[0]), "debate": json.loads(row[1]) if row[1] else None} for row in rows]

    def positions(self) -> list[tuple[str, str, dict | None]]:
        with self._db() as db:
            return [(row[0], row[1], json.loads(row[2]) if row[2] else None) for row in db.execute("""
                SELECT h.symbol, h.quantity, p.payload FROM holding_positions h
                LEFT JOIN holding_prices p ON h.symbol = p.symbol ORDER BY h.symbol
            """)]

    def set_position(self, symbol: str, quantity: str) -> None:
        with self._db() as db:
            db.execute("INSERT INTO holding_positions VALUES (?, ?) ON CONFLICT(symbol) DO UPDATE SET quantity=excluded.quantity",
                       (symbol, quantity))

    def remove_position(self, symbol: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM holding_positions WHERE symbol = ?", (symbol,))
            db.execute("DELETE FROM holding_prices WHERE symbol = ?", (symbol,))

    def save_price(self, symbol: str, quote: dict) -> None:
        with self._db() as db:
            db.execute("""
                INSERT INTO holding_prices SELECT ?, ? WHERE EXISTS (SELECT 1 FROM holding_positions WHERE symbol = ?)
                ON CONFLICT(symbol) DO UPDATE SET payload=excluded.payload
            """, (symbol, self._json(quote), symbol))

    def ai_usage(self, day: str, limit: int | None) -> int | None:
        """Read usage, or reserve a call atomically. None means the limit was reached."""
        with self._db() as db:
            if limit is not None and db.execute("""
                INSERT INTO daily_ai_usage SELECT ?, 1 WHERE ? > 0
                ON CONFLICT(day) DO UPDATE SET calls=daily_ai_usage.calls + 1 WHERE daily_ai_usage.calls < ?
            """, (day, limit, limit)).rowcount != 1:
                return None
            row = db.execute("SELECT calls FROM daily_ai_usage WHERE day=?", (day,)).fetchone()
            return int(row[0]) if row else 0
