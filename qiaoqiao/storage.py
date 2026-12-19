"""Transactional absolute totals, written serially outside the UI thread."""

import json
import sqlite3
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from .achievements import Album, Earned, RULES_VERSION
from .core import CountBatch, Counts, CounterModel, IntradayCounts
from .backup import select_counts, validate_unlocks, write_backup


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3):
                raise RuntimeError("数据库版本高于当前程序版本，请使用较新版本的敲敲。")
            connection.execute("PRAGMA journal_mode=WAL")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS daily_counts (
                        day TEXT NOT NULL,
                        key_id TEXT NOT NULL,
                        count INTEGER NOT NULL CHECK(count >= 0),
                        PRIMARY KEY (day, key_id)
                    ) WITHOUT ROWID
                """)
                connection.execute("""CREATE TABLE IF NOT EXISTS intraday_counts (
                    day TEXT NOT NULL, slot INTEGER NOT NULL CHECK(slot BETWEEN 0 AND 47),
                    count INTEGER NOT NULL CHECK(count >= 0), PRIMARY KEY (day, slot)
                ) WITHOUT ROWID""")
                connection.execute("""CREATE TABLE IF NOT EXISTS achievement_unlocks (
                    achievement_id TEXT PRIMARY KEY NOT NULL, earned_day TEXT NOT NULL, earned_minute TEXT
                ) WITHOUT ROWID""")
                connection.execute("""CREATE TABLE IF NOT EXISTS achievement_progress (
                    id INTEGER PRIMARY KEY CHECK(id=1), rules_version INTEGER NOT NULL, payload TEXT NOT NULL
                )""")
                row = connection.execute("SELECT rules_version FROM achievement_progress WHERE id=1").fetchone()
                if row and row[0] > RULES_VERSION:
                    raise RuntimeError("成就规则版本过高，请使用较新版本的敲敲。")
                if version < 2 or not row or row[0] != RULES_VERSION:
                    self._write_album(connection, self._rebuilt_snapshot(connection))
                connection.execute("PRAGMA user_version=3")

    @staticmethod
    def _unlocks(connection) -> list[dict]:
        rows = connection.execute("SELECT achievement_id, earned_day, earned_minute FROM achievement_unlocks")
        unlocks = [dict(zip(("achievement_id", "earned_day", "earned_minute"), row)) for row in rows]
        validate_unlocks(unlocks)
        return unlocks

    def _rebuilt_snapshot(self, connection) -> dict:
        album = Album.rebuild(self._counts(connection))
        for row in self._unlocks(connection):
            album.merge({row["achievement_id"]: Earned(row["earned_day"], row["earned_minute"])})
        return album.snapshot()

    @staticmethod
    def _write_album(connection, snapshot: dict) -> None:
        connection.executemany("""INSERT INTO achievement_unlocks VALUES
            (:achievement_id, :earned_day, :earned_minute)
            ON CONFLICT(achievement_id) DO UPDATE SET earned_day=excluded.earned_day,
            earned_minute=excluded.earned_minute""", snapshot["unlocks"])
        connection.execute("""INSERT INTO achievement_progress VALUES(1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET rules_version=excluded.rules_version, payload=excluded.payload""",
                           (snapshot["rules_version"], json.dumps(snapshot["progress"], separators=(",", ":"))))

    @staticmethod
    def _counts(connection) -> Counts:
        return {(day, key): count for day, key, count in connection.execute("SELECT day,key_id,count FROM daily_counts")}

    def load(self) -> Counts:
        with closing(sqlite3.connect(self.path, timeout=1)) as connection:
            return self._counts(connection)

    def load_model(self) -> CounterModel:
        with closing(sqlite3.connect(self.path, timeout=1)) as connection:
            connection.execute("BEGIN")
            counts = self._counts(connection)
            version, payload = connection.execute(
                "SELECT rules_version,payload FROM achievement_progress WHERE id=1").fetchone()
            album = Album.from_snapshot({"rules_version": version, "unlocks": self._unlocks(connection),
                                         "progress": json.loads(payload)})
            album.align(date.today().isoformat(), counts)
            slots = {(day, slot): n for day, slot, n in connection.execute("SELECT day,slot,count FROM intraday_counts")}
            return CounterModel(counts, album, slots)

    @staticmethod
    def _write_intraday(connection, intraday: IntradayCounts) -> None:
        connection.executemany("""
            INSERT INTO intraday_counts(day, slot, count) VALUES (?, ?, ?)
            ON CONFLICT(day, slot) DO UPDATE SET count=excluded.count
        """, ((day, slot, n) for (day, slot), n in intraday.items()))

    def save(self, totals: Counts, snapshot: dict | None = None, intraday: IntradayCounts | None = None) -> None:
        if not totals and not intraday and snapshot is None:
            return
        with closing(sqlite3.connect(self.path, timeout=1)) as connection:
            with connection:
                connection.executemany("""
                    INSERT INTO daily_counts(day, key_id, count) VALUES (?, ?, ?)
                    ON CONFLICT(day, key_id) DO UPDATE SET count=excluded.count
                """, ((day, key_id, count) for (day, key_id), count in totals.items()))
                if intraday:
                    self._write_intraday(connection, intraday)
                self._write_album(connection, snapshot if snapshot is not None else self._rebuilt_snapshot(connection))

    def replace_range(self, start: date | None, end: date | None, totals: Counts, snapshot: dict | None = None,
                      intraday: IntradayCounts | None = None) -> None:
        if start is None or end is None:
            if start != end or totals or intraday:
                raise ValueError("无统计范围时不能覆盖记录。")
        else:
            lower, upper = start.isoformat(), end.isoformat()
            if lower > upper or any(not lower <= day <= upper for rows in (totals, intraday or {}) for day, _ in rows):
                raise ValueError("导入记录必须位于所选日期范围内。")
        with closing(sqlite3.connect(self.path, timeout=1)) as connection:
            with connection:
                if start is not None:
                    connection.execute("DELETE FROM daily_counts WHERE day BETWEEN ? AND ?", (lower, upper))
                    connection.execute("DELETE FROM intraday_counts WHERE day BETWEEN ? AND ?", (lower, upper))
                connection.executemany(
                    "INSERT INTO daily_counts(day, key_id, count) VALUES (?, ?, ?)",
                    ((day, key, count) for (day, key), count in totals.items()),
                )
                if intraday:
                    self._write_intraday(connection, intraday)
                self._write_album(connection, snapshot if snapshot is not None else self._rebuilt_snapshot(connection))


class Persistence:
    def __init__(self, model: CounterModel, database: Database):
        self.model = model
        self.database = database
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="daily-counts")
        self.future: Future | None = None
        self.snapshot = CountBatch()
        self.last_saved: datetime | None = None
        self.error: str | None = None
        self._last_attempt = 0.0
        self.import_future: Future | None = None
        self._import_pending = CountBatch()
        self._import_counts = CountBatch()

    def _collect(self, wait=False):
        if self.future is None or (not wait and not self.future.done()):
            return
        try:
            self.future.result()
        except Exception as error:
            self.model.retry(self.snapshot)
            self.error = str(error)
        else:
            self.last_saved = datetime.now()
            self.error = None
        finally:
            self.future = None
            self.snapshot = CountBatch()

    def _submit(self):
        if self.future is not None or not self.model.dirty:
            return
        snapshot = self.model.snapshot_dirty()
        try:
            self.future = self.executor.submit(
                self.database.save, snapshot.daily, self.model.album.snapshot(), snapshot.intraday,
            )
        except Exception:
            self.model.retry(snapshot)
            raise
        self.snapshot = snapshot
        self._last_attempt = time.monotonic()

    def tick(self):
        if self.import_future is not None:
            return
        self._collect()
        if time.monotonic() - self._last_attempt >= 1:
            self._submit()

    def flush(self) -> bool:
        # Even exit must reconcile a committed import before saving the model.
        self.finish_import(wait=True)
        self._collect(wait=True)
        self._submit()
        self._collect(wait=True)
        return not self.model.dirty and self.error is None

    def begin_import(self, start: date | None, end: date | None, totals: Counts, backup_path: Path,
                     incoming: dict | None = None, intraday: IntradayCounts | None = None) -> None:
        """The caller pauses counting until finish_import completes on the GUI thread."""
        if self.import_future is not None:
            raise RuntimeError("已有导入正在执行。")
        replacement = self.model.restored_counts(start, end, CountBatch(totals, intraday or {})) if start else (
            CountBatch(dict(self.model.counts), dict(self.model.intraday))
        )
        pending = self.model.pending_counts(self.snapshot)
        before = select_counts(self.model.counts, start, end) if start else {}
        before_slots = select_counts(self.model.intraday, start, end) if start else {}
        local = self.model.album.snapshot()
        local_unlocks = self.model.album.unlocks.copy()
        previous = self.future

        def restore():
            if previous is not None:
                try:
                    previous.result()
                except Exception:
                    # Its latest absolute values are included in pending below.
                    pass
            if pending.daily:
                self.database.save(pending.daily, local, pending.intraday)
            if start is not None:
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                write_backup(backup_path, before, start, end, intraday=before_slots)
            imported = Album.from_snapshot(incoming) if incoming is not None else None
            if imported is not None and replacement.daily == totals:
                album = imported
                album.align(date.today().isoformat(), replacement.daily)
            else:
                album = Album.rebuild(replacement.daily)
                if imported is not None:
                    album.merge(imported.unlocks)
            album.merge(local_unlocks)
            self.database.replace_range(start, end, totals, album.snapshot(), intraday)
            return album

        future = self.executor.submit(restore)
        self.import_future = future
        self._import_pending = pending
        self._import_counts = replacement
        # Ownership of the old save and its retry moves to the import job.
        self.future = None
        self.snapshot = CountBatch()

    def finish_import(self, wait: bool = False) -> bool:
        if self.import_future is None or (not wait and not self.import_future.done()):
            return False
        try:
            album = self.import_future.result()
        except Exception:
            self.model.retry(self._import_pending)
            raise
        else:
            self.model.apply_restored_counts(self._import_counts)
            self.model.album = album
            self.last_saved = datetime.now()
            self.error = None
            return True
        finally:
            self.import_future = None
            self._import_pending = CountBatch()
            self._import_counts = CountBatch()

    def close(self):
        self.executor.shutdown(wait=True)
