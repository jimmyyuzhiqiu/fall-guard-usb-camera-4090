from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Storage:
    """Small thread-safe SQLite store with WAL enabled."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False, timeout=30.0)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=NORMAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._connection.execute("PRAGMA busy_timeout=5000")
        self._migrate()

    @property
    def journal_mode(self) -> str:
        with self._lock:
            row = self._connection.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def _migrate(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY,
            camera_id TEXT NOT NULL,
            camera_name TEXT NOT NULL,
            started_at TEXT NOT NULL,
            alerted_at TEXT NOT NULL,
            resolved_at TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            feedback TEXT,
            feedback_note TEXT NOT NULL DEFAULT '',
            resolution_note TEXT NOT NULL DEFAULT '',
            max_score REAL NOT NULL,
            snapshot_path TEXT,
            roi_snapshot_path TEXT,
            clip_path TEXT,
            clip_status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_events_alerted_at ON events(alerted_at DESC);
        CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);

        CREATE TABLE IF NOT EXISTS event_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            timestamp TEXT NOT NULL,
            score REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_event_scores_event ON event_scores(event_id, timestamp);

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT REFERENCES events(id) ON DELETE SET NULL,
            channel TEXT NOT NULL,
            status TEXT NOT NULL,
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
        with self._lock, self._connection:
            self._connection.executescript(schema)

    def create_event(
        self,
        *,
        camera_id: str,
        camera_name: str,
        started_at: str,
        alerted_at: str,
        max_score: float,
        snapshot_path: str | None = None,
        roi_snapshot_path: str | None = None,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        event_id = event_id or uuid.uuid4().hex
        now = utc_now()
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO events (
                    id, camera_id, camera_name, started_at, alerted_at,
                    max_score, snapshot_path, roi_snapshot_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    camera_id,
                    camera_name,
                    started_at,
                    alerted_at,
                    float(max_score),
                    snapshot_path,
                    roi_snapshot_path,
                    now,
                    now,
                ),
            )
        event = self.get_event(event_id)
        assert event is not None
        return event

    def add_scores(self, event_id: str, scores: Iterable[tuple[str, float]]) -> None:
        rows = [(event_id, timestamp, float(score)) for timestamp, score in scores]
        if not rows:
            return
        with self._lock, self._connection:
            self._connection.executemany(
                "INSERT INTO event_scores(event_id, timestamp, score) VALUES (?, ?, ?)",
                rows,
            )

    def list_events(self, *, limit: int = 100, offset: int = 0, status: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM events"
        params: list[Any] = []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY alerted_at DESC LIMIT ? OFFSET ?"
        params.extend([max(1, min(int(limit), 500)), max(0, int(offset))])
        with self._lock:
            rows = self._connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def event_count(self, status: str | None = None) -> int:
        query = "SELECT COUNT(*) FROM events"
        params: tuple[Any, ...] = ()
        if status:
            query += " WHERE status = ?"
            params = (status,)
        with self._lock:
            row = self._connection.execute(query, params).fetchone()
        return int(row[0])

    def events_before(self, cutoff_iso: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM events WHERE alerted_at < ? ORDER BY alerted_at",
                (cutoff_iso,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_events(self, event_ids: Iterable[str]) -> int:
        ids = list(dict.fromkeys(str(event_id) for event_id in event_ids))
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        with self._lock, self._connection:
            cursor = self._connection.execute(f"DELETE FROM events WHERE id IN ({placeholders})", ids)
        return int(cursor.rowcount)

    def get_event(self, event_id: str, *, include_related: bool = False) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if row is None:
                return None
            event = dict(row)
            if include_related:
                event["scores"] = [
                    {"timestamp": score["timestamp"], "score": score["score"]}
                    for score in self._connection.execute(
                        "SELECT timestamp, score FROM event_scores WHERE event_id = ? ORDER BY timestamp",
                        (event_id,),
                    ).fetchall()
                ]
                event["notifications"] = [
                    dict(notification)
                    for notification in self._connection.execute(
                        "SELECT channel, status, error, created_at FROM notifications WHERE event_id = ? ORDER BY id",
                        (event_id,),
                    ).fetchall()
                ]
        return event

    def set_feedback(self, event_id: str, label: str, note: str = "") -> dict[str, Any] | None:
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "UPDATE events SET feedback = ?, feedback_note = ?, updated_at = ? WHERE id = ?",
                (label, note, utc_now(), event_id),
            )
        return self.get_event(event_id, include_related=True) if cursor.rowcount else None

    def resolve_event(self, event_id: str, note: str = "") -> dict[str, Any] | None:
        now = utc_now()
        with self._lock, self._connection:
            cursor = self._connection.execute(
                """
                UPDATE events
                SET status = 'resolved', resolved_at = ?, resolution_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, note, now, event_id),
            )
        return self.get_event(event_id, include_related=True) if cursor.rowcount else None

    def set_clip(self, event_id: str, path: str | None, status: str) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE events SET clip_path = ?, clip_status = ?, updated_at = ? WHERE id = ?",
                (path, status, utc_now(), event_id),
            )

    def add_notification(self, channel: str, status: str, *, event_id: str | None = None, error: str = "") -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO notifications(event_id, channel, status, error, created_at) VALUES (?, ?, ?, ?, ?)",
                (event_id, channel, status, error, utc_now()),
            )

    def save_settings(self, values: dict[str, Any]) -> None:
        now = utc_now()
        with self._lock, self._connection:
            self._connection.executemany(
                """
                INSERT INTO settings(key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                [(key, json.dumps(value), now) for key, value in values.items()],
            )

    def load_settings(self) -> dict[str, Any]:
        with self._lock:
            rows = self._connection.execute("SELECT key, value_json FROM settings").fetchall()
        return {row["key"]: json.loads(row["value_json"]) for row in rows}
