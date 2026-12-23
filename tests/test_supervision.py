import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from paper_whip.config import Settings
from paper_whip.runtime import Runtime
from paper_whip.sqlite_db import connect as connect_db
from paper_whip.supervision import Supervision


def test_switch_persists_and_wall_clock_gaps_do_not_count(tmp_path):
    clock = datetime(2026, 12, 9, 23, 59, 58, tzinfo=ZoneInfo("Asia/Shanghai"))
    database = tmp_path / "runtime.sqlite3"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute("INSERT INTO preferences VALUES ('paused_date', '2026-12-09')")

    store = Supervision(database, "paper")
    assert not store.enabled
    assert store.set_enabled(True, clock)
    assert not store.set_enabled(True, clock + timedelta(seconds=1))
    heartbeat = clock + timedelta(seconds=5)
    store.checkpoint(heartbeat)
    midnight = clock + timedelta(seconds=2)
    assert store.enabled
    assert store.intervals(clock, midnight) == [(clock, midnight)]
    assert store.intervals(midnight, heartbeat) == [(midnight, heartbeat)]

    restarted = Supervision(database, "paper")
    assert restarted.enabled
    resume = heartbeat + timedelta(hours=1)
    restarted.resume(resume)
    assert restarted.intervals(clock, resume) == [(clock, heartbeat)]
    final = resume + timedelta(seconds=3)
    restarted.checkpoint(final)
    after_suspend = final + timedelta(minutes=25)
    assert restarted.checkpoint(after_suspend)
    stopped_at = after_suspend + timedelta(seconds=2)
    assert restarted.set_enabled(False, stopped_at)
    assert restarted.intervals(clock, stopped_at) == [
        (clock, heartbeat), (resume, final), (after_suspend, stopped_at),
    ]
    assert not Supervision(database, "paper").enabled


def test_graceful_restart_keeps_enabled_and_separates_document_intervals(tmp_path):
    clock = datetime(2026, 12, 10, 19, tzinfo=ZoneInfo("Asia/Shanghai"))
    database = tmp_path / "runtime.sqlite3"
    first = Supervision(database, "draft-one")
    first.set_enabled(True, clock)
    shutdown = clock + timedelta(seconds=5)
    first.finish(shutdown)
    assert first.enabled

    resume = shutdown + timedelta(minutes=3)
    second = Supervision(database, "draft-two")
    second.resume(resume)
    later = resume + timedelta(seconds=4)
    second.checkpoint(later)
    assert second.enabled
    assert second.intervals(clock, later) == [(resume, later)]
    assert first.intervals(clock, later) == [(clock, shutdown)]


def test_archive_worker_wakes_at_local_midnight(tmp_path):
    config = Settings(data_dir=tmp_path / "data", paper_dir=tmp_path)
    start = datetime(2026, 12, 9, 23, 59, 58, tzinfo=config.tz)
    midnight = start + timedelta(seconds=2)
    clock = [start]
    wait_times = []
    archives = []
    checks = []

    def due(now):
        checks.append(now)
        return [start.date()] if now.date() == midnight.date() else []

    def archive(day, *, now, **_):
        archives.append((day, now, runtime.supervision.intervals(start, midnight)))
        runtime._stop.set()

    def wait(delay):
        wait_times.append(delay)
        clock[0] += timedelta(seconds=delay)

    reports = SimpleNamespace(due=due, generate=archive)
    runtime = Runtime(config, None, None, reports, None)
    runtime._now = lambda: clock[0]
    runtime._report_wake = SimpleNamespace(clear=lambda: None, wait=wait)
    runtime.set_supervision(True, start)
    runtime._run_reports()

    assert wait_times == [2.0]
    assert checks == [start, midnight]
    assert archives == [(start.date(), midnight, [(start, midnight)])]
    assert runtime.status()["supervision_enabled"]


def test_sqlite_wal_mode_busy_timeout_and_concurrent_reads_writes(tmp_path):
    database = tmp_path / "runtime.sqlite3"
    store = Supervision(database, "paper")
    with closing(connect_db(database)) as connection:
        assert not connection.in_transaction
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] >= 30000

    start = datetime(2026, 12, 10, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    store.set_enabled(True, start)
    store.checkpoint(start + timedelta(seconds=1))

    def write_checkpoints():
        for step in range(2, 51):
            store.checkpoint(start + timedelta(seconds=step))

    def read_intervals():
        end = start + timedelta(minutes=5)
        for _ in range(50):
            assert store.intervals(start, end)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(write_checkpoints),
            pool.submit(read_intervals),
            pool.submit(read_intervals),
            pool.submit(read_intervals),
        ]
        for future in futures:
            future.result()
