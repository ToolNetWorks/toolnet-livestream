from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    source_url TEXT NOT NULL DEFAULT '',
    source_platform TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    destinations TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at DESC);
"""


class SessionRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(SCHEMA)

    def create(
        self,
        session_id: str,
        source_url: str,
        source_platform: str,
        source_title: str,
        destinations: list[str],
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions (id, source_url, source_platform, source_title, destinations, state, started_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    source_url,
                    source_platform,
                    source_title[:300],
                    json.dumps(destinations, ensure_ascii=False),
                    "VALIDATING",
                    time.time(),
                ),
            )

    def update_state(self, session_id: str, state: str, error: str = "") -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE sessions SET state = ?, error = ? WHERE id = ?",
                (state, error[:500], session_id),
            )

    def finish(self, session_id: str, state: str, error: str = "") -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE sessions SET state = ?, error = ?, finished_at = ? WHERE id = ?",
                (state, error[:500], time.time(), session_id),
            )

    def get(self, session_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return self._row(row) if row else None

    def list_recent(self, limit: int = 20) -> list[dict]:
        safe_limit = max(1, min(100, int(limit)))
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        return [self._row(row) for row in rows]

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        data = dict(row)
        try:
            data["destinations"] = json.loads(data.get("destinations") or "[]")
        except json.JSONDecodeError:
            data["destinations"] = []
        return data
