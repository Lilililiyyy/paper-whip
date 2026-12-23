"""Persist the supervision switch separately from observed online intervals."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from .sqlite_db import connect as connect_db


CHECKPOINT_SECONDS = 5
MAX_CHECKPOINT_GAP = CHECKPOINT_SECONDS * 3


@dataclass(frozen=True)
class _Interval:
    row_id: int
    started_at: float
    last_seen: float


class Supervision:
    def __init__(self, database: Path, document: str | None):
        self.database = database
        self.document = document
        self._lock = RLock()
        self._current: _Interval | None = None
        self._revision = 0
        with closing(connect_db(database, wal=True)) as connection, connection:
            connection.execute("CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS supervision_intervals (
                    id INTEGER PRIMARY KEY, document TEXT NOT NULL, started_at REAL NOT NULL,
                    last_seen REAL NOT NULL, ended_at REAL)"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS supervision_document_start ON supervision_intervals (document, started_at)"
            )
            self._enabled = self._read_enabled(connection)

    @staticmethod
    def _read_enabled(connection):
        row = connection.execute("SELECT value FROM preferences WHERE key = 'supervision_enabled'").fetchone()
        return row is not None and row[0] == "1"

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    @property
    def started_at(self) -> datetime | None:
        with self._lock:
            current = self._current
            return datetime.fromtimestamp(current.started_at, timezone.utc) if current else None

    def _open(self, connection, stamp: float):
        if self.document is None:
            return None
        result = connection.execute(
            "INSERT INTO supervision_intervals (document, started_at, last_seen) VALUES (?, ?, ?)",
            (self.document, stamp, stamp),
        )
        return _Interval(result.lastrowid, stamp, stamp)

    @staticmethod
    def _close(connection, current: _Interval, stamp: float):
        connection.execute(
            "UPDATE supervision_intervals SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
            (max(current.last_seen, stamp), current.row_id),
        )

    def resume(self, now: datetime) -> None:
        """Recover after acquiring the application service lease."""
        with self._lock:
            if self._current is not None:
                return
            with closing(connect_db(self.database)) as connection, connection:
                connection.execute("UPDATE supervision_intervals SET ended_at = last_seen WHERE ended_at IS NULL")
                enabled = self._read_enabled(connection)
                current = self._open(connection, now.timestamp()) if enabled else None
            self._enabled = enabled
            self._current = current
            self._revision += 1

    def set_enabled(self, enabled: bool, now: datetime) -> bool:
        with self._lock:
            if enabled == self._enabled:
                return False
            stamp = now.timestamp()
            current = self._current
            with closing(connect_db(self.database)) as connection, connection:
                connection.execute(
                    "INSERT OR REPLACE INTO preferences (key, value) VALUES ('supervision_enabled', ?)",
                    ("1" if enabled else "0",),
                )
                if enabled:
                    current = self._open(connection, stamp)
                elif current is not None:
                    self._close(connection, current, self._online_end(current, stamp))
                    current = None
            self._current = current
            self._enabled = enabled
            self._revision += 1
            return True

    @staticmethod
    def _online_end(current: _Interval, stamp: float) -> float:
        if stamp - current.last_seen > MAX_CHECKPOINT_GAP:
            return current.last_seen
        return stamp

    def checkpoint(self, now: datetime) -> bool:
        """Mark uptime, starting a fresh interval after a missing heartbeat."""
        with self._lock:
            current = self._current
            stamp = now.timestamp()
            if current is None or stamp <= current.last_seen:
                return False
            interrupted = stamp - current.last_seen > MAX_CHECKPOINT_GAP
            with closing(connect_db(self.database)) as connection, connection:
                if interrupted:
                    self._close(connection, current, current.last_seen)
                    current = self._open(connection, stamp)
                else:
                    connection.execute(
                        "UPDATE supervision_intervals SET last_seen = ? WHERE id = ? AND ended_at IS NULL",
                        (stamp, current.row_id),
                    )
                    current = _Interval(current.row_id, current.started_at, stamp)
            self._current = current
            if interrupted:
                self._revision += 1
            return interrupted

    def finish(self, now: datetime) -> None:
        """Close the running interval on exit, keeping the saved switch state."""
        with self._lock:
            current = self._current
            if current is None:
                return
            with closing(connect_db(self.database)) as connection, connection:
                self._close(connection, current, self._online_end(current, now.timestamp()))
            self._current = None
            self._revision += 1

    def intervals(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        """Return disjoint UTC supervision intervals clipped to [start, end)."""
        if self.document is None or start.timestamp() >= end.timestamp():
            return []
        first, last = start.timestamp(), end.timestamp()
        with closing(connect_db(self.database)) as connection:
            rows = connection.execute(
                """SELECT started_at, COALESCE(ended_at, last_seen) FROM supervision_intervals
                   WHERE document = ? AND started_at < ? AND COALESCE(ended_at, last_seen) > ?
                   ORDER BY started_at""", (self.document, last, first),
            ).fetchall()
        ranges: list[tuple[float, float]] = []
        for begin, finish in rows:
            begin, finish = max(first, begin), min(last, finish)
            if begin >= finish:
                continue
            if ranges and begin <= ranges[-1][1]:
                begin, prior = ranges.pop()
                finish = max(prior, finish)
            ranges.append((begin, finish))
        return [(datetime.fromtimestamp(begin, timezone.utc), datetime.fromtimestamp(finish, timezone.utc))
                for begin, finish in ranges]
