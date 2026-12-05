"""Local observations, immutable archives and owner-authored theme versions."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class ThemeStore:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "theme_desk.sqlite3"
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS theme_cache (
                    kind TEXT NOT NULL, key TEXT NOT NULL, updated TEXT NOT NULL, value TEXT NOT NULL,
                    PRIMARY KEY (kind,key)
                );
                CREATE TABLE IF NOT EXISTS theme_custom_versions (
                    id TEXT NOT NULL, version INTEGER NOT NULL, at TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY (id,version)
                );
                CREATE TABLE IF NOT EXISTS theme_notes (
                    id TEXT PRIMARY KEY, theme_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS theme_observations (
                    at TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
            """)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=8)
        try:
            with db:
                yield db
        finally:
            db.close()

    def all_cache(self, kind: str) -> dict:
        with self.connection() as db:
            return {key: json.loads(val) for key, val in db.execute(
                "SELECT key,value FROM theme_cache WHERE kind=?", (kind,),
            )}

    def cache(self, kind: str, key: str) -> tuple[str, dict] | None:
        with self.connection() as db:
            row = db.execute("SELECT updated,value FROM theme_cache WHERE kind=? AND key=?", (kind, key)).fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def put(self, kind: str, key: str, at: str, value: dict) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO theme_cache VALUES(?,?,?,?) ON CONFLICT(kind,key) DO UPDATE SET "
                       "updated=excluded.updated,value=excluded.value WHERE excluded.updated >= theme_cache.updated",
                       (kind, key, at, json.dumps(value, ensure_ascii=False, separators=(",", ":"))))

    def customs(self) -> list[dict]:
        with self.connection() as db:
            return [json.loads(row[0]) for row in db.execute("""
                SELECT c.payload FROM theme_custom_versions c JOIN (
                    SELECT id, MAX(version) version FROM theme_custom_versions GROUP BY id
                ) USING(id,version) ORDER BY c.at DESC
            """)]

    def save_custom(self, key: str, at: str, value: dict) -> dict:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM theme_custom_versions WHERE id=?", (key,)).fetchone()[0]
            value = {**value, "id": key, "version": version, "at": at}
            db.execute("INSERT INTO theme_custom_versions VALUES(?,?,?,?)", (key, version, at, json.dumps(value, ensure_ascii=False)))
        return value

    def save_note(self, theme: str, value: dict) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO theme_notes VALUES(?,?,?)", (value["id"], theme, json.dumps(value, ensure_ascii=False)))

    def notes(self, theme: str) -> list[dict]:
        with self.connection() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT payload FROM theme_notes WHERE theme_id=? ORDER BY rowid DESC LIMIT 100", (theme,),
            )]

    def observe(self, at: str, value: dict) -> None:
        with self.connection() as db:
            db.execute("INSERT OR IGNORE INTO theme_observations VALUES(?,?)", (at, json.dumps(value, ensure_ascii=False)))

    def archives(self) -> list[str]:
        with self.connection() as db:
            return [row[0] for row in db.execute("SELECT at FROM theme_observations ORDER BY at DESC LIMIT 30")]

    def archive(self, at: str) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT payload FROM theme_observations WHERE at=?", (at,)).fetchone()
        return json.loads(row[0]) if row else None
