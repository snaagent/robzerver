"""SQLite storage for metrics, events, and incidents."""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class MetricRecord:
    timestamp: float
    source: str  # "system", "ros2", "hardware"
    name: str  # "cpu_percent", "topic_hz:/scan", etc.
    value: float
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class EventRecord:
    timestamp: float
    source: str
    severity: str  # "info", "warning", "error", "critical"
    message: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class IncidentRecord:
    id: str
    timestamp: float
    trigger_rule: str
    severity: str
    description: str
    mcap_path: str | None = None
    resolved: bool = False


_SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    source TEXT NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    labels TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics(timestamp);
CREATE INDEX IF NOT EXISTS idx_metrics_name ON metrics(name);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    source TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    data TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_events_ts ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_severity ON events(severity);

CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    timestamp REAL NOT NULL,
    trigger_rule TEXT NOT NULL,
    severity TEXT NOT NULL,
    description TEXT NOT NULL,
    mcap_path TEXT,
    resolved INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_incidents_ts ON incidents(timestamp);

CREATE TABLE IF NOT EXISTS topic_stats (
    topic_name TEXT PRIMARY KEY,
    message_type TEXT,
    last_seen REAL,
    avg_frequency REAL,
    message_count INTEGER DEFAULT 0
);
"""

# Retention: keep last 24 hours of metrics by default
_DEFAULT_RETENTION_HOURS = 24


class Store:
    """SQLite-based storage for Robzerver data."""

    def __init__(self, db_path: str = "./robzerver_data/robzerver.db"):
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        self._write_batch: list[MetricRecord] = []
        self._batch_size = 100

    def open(self) -> None:
        self._conn = sqlite3.connect(str(self._db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._flush_metrics()
            self._conn.close()
            self._conn = None

    # --- Metrics ---

    def write_metric(self, record: MetricRecord) -> None:
        self._write_batch.append(record)
        if len(self._write_batch) >= self._batch_size:
            self._flush_metrics()

    def _flush_metrics(self) -> None:
        if not self._write_batch or not self._conn:
            return
        self._conn.executemany(
            "INSERT INTO metrics (timestamp, source, name, value, labels) VALUES (?, ?, ?, ?, ?)",
            [
                (r.timestamp, r.source, r.name, r.value, json.dumps(r.labels))
                for r in self._write_batch
            ],
        )
        self._conn.commit()
        self._write_batch.clear()

    def query_metrics(
        self,
        name: str | None = None,
        since: float | None = None,
        until: float | None = None,
        limit: int = 1000,
    ) -> list[dict]:
        if not self._conn:
            return []
        self._flush_metrics()

        conditions = []
        params: list = []
        if name:
            conditions.append("name = ?")
            params.append(name)
        if since:
            conditions.append("timestamp >= ?")
            params.append(since)
        if until:
            conditions.append("timestamp <= ?")
            params.append(until)

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self._conn.execute(
            f"SELECT * FROM metrics {where} ORDER BY timestamp DESC LIMIT ?",
            params + [limit],
        ).fetchall()
        return [dict(r) for r in rows]

    def get_latest_metrics(self) -> dict[str, dict]:
        """Get the latest value for each metric name."""
        if not self._conn:
            return {}
        self._flush_metrics()

        rows = self._conn.execute(
            """
            SELECT name, value, timestamp, source, labels
            FROM metrics m1
            WHERE timestamp = (
                SELECT MAX(timestamp) FROM metrics m2 WHERE m2.name = m1.name
            )
            """
        ).fetchall()
        return {row["name"]: dict(row) for row in rows}

    # --- Events ---

    def write_event(self, record: EventRecord) -> None:
        if not self._conn:
            return
        self._conn.execute(
            "INSERT INTO events (timestamp, source, severity, message, data) VALUES (?, ?, ?, ?, ?)",
            (record.timestamp, record.source, record.severity, record.message, json.dumps(record.data)),
        )
        self._conn.commit()

    def query_events(
        self,
        severity: str | None = None,
        since: float | None = None,
        limit: int = 100,
    ) -> list[dict]:
        if not self._conn:
            return []

        conditions = []
        params: list = []
        if severity:
            conditions.append("severity = ?")
            params.append(severity)
        if since:
            conditions.append("timestamp >= ?")
            params.append(since)

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self._conn.execute(
            f"SELECT * FROM events {where} ORDER BY timestamp DESC LIMIT ?",
            params + [limit],
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Incidents ---

    def write_incident(self, record: IncidentRecord) -> None:
        if not self._conn:
            return
        self._conn.execute(
            "INSERT OR REPLACE INTO incidents (id, timestamp, trigger_rule, severity, description, mcap_path, resolved) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (record.id, record.timestamp, record.trigger_rule, record.severity, record.description, record.mcap_path, int(record.resolved)),
        )
        self._conn.commit()

    def query_incidents(self, limit: int = 50) -> list[dict]:
        if not self._conn:
            return []
        rows = self._conn.execute(
            "SELECT * FROM incidents ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Topic Stats ---

    def update_topic_stats(
        self, topic_name: str, message_type: str, frequency: float
    ) -> None:
        if not self._conn:
            return
        now = time.time()
        self._conn.execute(
            """
            INSERT INTO topic_stats (topic_name, message_type, last_seen, avg_frequency, message_count)
            VALUES (?, ?, ?, ?, 1)
            ON CONFLICT(topic_name) DO UPDATE SET
                message_type = excluded.message_type,
                last_seen = excluded.last_seen,
                avg_frequency = excluded.avg_frequency,
                message_count = message_count + 1
            """,
            (topic_name, message_type, now, frequency),
        )
        self._conn.commit()

    def get_topic_stats(self) -> list[dict]:
        if not self._conn:
            return []
        rows = self._conn.execute(
            "SELECT * FROM topic_stats ORDER BY topic_name"
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Maintenance ---

    def prune_old_data(self, retention_hours: float = _DEFAULT_RETENTION_HOURS) -> int:
        """Delete data older than retention period. Returns rows deleted."""
        if not self._conn:
            return 0
        cutoff = time.time() - (retention_hours * 3600)
        c1 = self._conn.execute("DELETE FROM metrics WHERE timestamp < ?", (cutoff,))
        c2 = self._conn.execute("DELETE FROM events WHERE timestamp < ?", (cutoff,))
        self._conn.commit()
        return (c1.rowcount or 0) + (c2.rowcount or 0)
