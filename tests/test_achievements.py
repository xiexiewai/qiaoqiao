import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from qiaoqiao.achievements import ARROWS, LETTERS, Album, Earned
from qiaoqiao.backup import read_backup, write_backup
from qiaoqiao.core import CounterModel
from qiaoqiao.keys import PhysicalEvent
from qiaoqiao.storage import Database, Persistence


class RuleTests(unittest.TestCase):
    day = date(2026, 3, 1)

    def test_new_keyboard_awards_cross_on_last_physical_press(self):
        digits = {f"{code:02x}": 200 for code in range(2, 11)}
        for badge, baseline, last in (
            ("new_line", {"1c": 2500, "e0_1c": 2499}, "e0_1c"),
            ("corner_shop", {**digits, "0b": 100, "52": 99, "e0_52": 700}, "52"),
            ("neighbors", {"2a": 1001, "36": 499, "e0_2a": 100}, "36"),
        ):
            with self.subTest(badge=badge):
                model = CounterModel({("2026-01-01", k): n for k, n in baseline.items()})
                self.assertNotIn(badge, model.album.unlocks)
                model.accept(PhysicalEvent(1, last, True), self.day, minute="08:35")
                self.assertEqual(model.album.unlocks[badge], Earned("2026-03-01", "08:35"))
                self.assertEqual(Album.rebuild(model.counts).unlocks[badge], Earned("2026-03-01"))

    def test_weekdays_need_eight_distinct_dates_each(self):
        start = date(2026, 1, 5)
        days = [(start + timedelta(days=i)).isoformat() for i in range(56)]
        counts = {(day, key): 999 for day in days[:-1] for key in ("1e", "1f")}
        counts[days[-1], "1e"] = 0
        model = CounterModel(counts)
        self.assertNotIn("seven_colors", model.album.unlocks)
        # Skip a whole week; the missing eighth Sunday can be filled later.
        last = date.fromisoformat(days[-1]) + timedelta(days=7)
        model.accept(PhysicalEvent(1, "1e", True), last, minute="20:11")
        model.accept(PhysicalEvent(2, "1e", True), last, minute="20:12")
        self.assertEqual(model.album.calendar.weekdays, [8] * 7)
        self.assertEqual(model.album.unlocks["seven_colors"], Earned(last.isoformat(), "20:11"))
        self.assertEqual(Album.rebuild(model.counts).unlocks["seven_colors"], Earned(last.isoformat()))

    def test_six_distinct_month_crossings_include_leap_day_and_new_year(self):
        ends = ["2024-02-29", "2024-04-30", "2024-06-30", "2024-08-31", "2024-10-31", "2024-12-31"]
        counts = {(day, "1e"): 1 for day in ends}
        for day in ends[:-1]:
            counts[(date.fromisoformat(day) + timedelta(days=1)).isoformat(), "1e"] = 1
        counts["2024-02-28", "1e"] = 50
        counts["2024-07-31", "1e"] = 0
        counts["2024-08-01", "1e"] = 20
        model = CounterModel(counts)
        self.assertEqual(model.album.calendar.month_pairs, 5)
        self.assertNotIn("postmarks", model.album.unlocks)
        model.accept(PhysicalEvent(1, "1e", True), date(2025, 1, 1), minute="00:01")
        self.assertEqual(model.album.unlocks["postmarks"], Earned("2025-01-01", "00:01"))
        self.assertEqual(Album.rebuild(model.counts).unlocks["postmarks"], Earned("2025-01-01"))
        # A clock adjustment can supply a missing month end after its next month's first.
        model.accept(PhysicalEvent(2, "1e", True), date(2024, 7, 31))
        self.assertEqual(model.album.calendar.month_pairs, 7)

    def test_seasons_span_years_and_do_not_split_winter(self):
        dates = ["2023-12-31", "2024-02-29", "2025-03-01", "2025-05-31", "2025-08-31"]
        model = CounterModel({(day, "1e"): 1 for day in dates})
        self.assertNotIn("four_seasons", model.album.unlocks)
        model.accept(PhysicalEvent(1, "1e", True), date(2026, 9, 1), minute="09:09")
        self.assertEqual(model.album.unlocks["four_seasons"], Earned("2026-09-01", "09:09"))
        self.assertEqual(Album.rebuild(model.counts).unlocks["four_seasons"], Earned("2026-09-01"))

    def test_simultaneous_thresholds_and_physical_repeat(self):
        counts = {(self.day.isoformat(), f"{i:02x}"): 9000 for i in range(10)}
        counts[(self.day.isoformat(), "e0_64")] = 9999
        model = CounterModel(counts)
        down = PhysicalEvent(1, "e0_64", True)
        model.accept(down, self.day, minute="07:42")
        self.assertFalse(model.accept(down, self.day, minute="07:43"))
        for key in ("old_friend", "echoes"):
            self.assertEqual(model.album.unlocks[key], Earned(self.day.isoformat(), "07:42"))
        self.assertEqual(model.album.total, 100_000)

    def test_inactive_days_and_date_only_evidence(self):
        counts = {((self.day - timedelta(days=2*i)).isoformat(), "1e"): 1 for i in range(1, 30)}
        counts[((self.day - timedelta(days=1)).isoformat(), "1e")] = 0
        model = CounterModel(counts)
        self.assertEqual(model.album.unlocks, {"first_press": Earned(min(counts)[0])})
        model.accept(PhysicalEvent(2, "1e", True), self.day, minute="00:01")
        self.assertEqual(model.album.unlocks["thirty_days"], Earned(self.day.isoformat(), "00:01"))
        self.assertEqual(Album.rebuild(model.counts).unlocks["thirty_days"], Earned(self.day.isoformat()))

    def test_midnight_pause_and_return_to_observed_day(self):
        model = CounterModel()
        for key in ARROWS - {"e0_48"}:
            model.accept(PhysicalEvent(1, key, True), self.day)
        tomorrow = self.day + timedelta(days=1)
        self.assertFalse(model.accept(PhysicalEvent(1, "e0_50", True), tomorrow))
        self.assertFalse(model.accept(PhysicalEvent(1, "e0_48", True), self.day, counting=False))
        model.release_all()
        model.accept(PhysicalEvent(1, "48", True), self.day)
        model.accept(PhysicalEvent(2, "e0_48", True), tomorrow)
        self.assertNotIn("four_letters", model.album.unlocks)
        model.accept(PhysicalEvent(1, "e0_48", True), self.day, minute="23:10")
        self.assertEqual(model.album.unlocks["four_letters"], Earned(self.day.isoformat(), "23:10"))

    def test_merge_prefers_earliest_day_then_minute_precision(self):
        album = Album()
        for earned in (Earned("2026-01-02", "08:00"), Earned("2026-01-01"),
                       Earned("2026-01-01", "15:04"), Earned("2026-01-01", "12:03"), Earned("2026-01-01")):
            album.merge({"first_press": earned})
        self.assertEqual(album.unlocks["first_press"], Earned("2026-01-01", "12:03"))


class AlbumStorageTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.db = Database(self.root / "a.sqlite3")
        self.today = date.today()

    def v1(self):
        rows = [("2024-01-01", "1e", 0), ("2024-01-02", "1e", 8000), ("2024-01-04", "1e", 2000)]
        with closing(sqlite3.connect(self.db.path)) as conn, conn:
            conn.execute("CREATE TABLE daily_counts(day TEXT,key_id TEXT,count INTEGER,PRIMARY KEY(day,key_id))")
            conn.executemany("INSERT INTO daily_counts VALUES(?,?,?)", rows)
            conn.execute("PRAGMA user_version=1")
        return {(day, key): n for day, key, n in rows}

    def test_migration_is_atomic_and_reopen_keeps_original_dates(self):
        original = self.v1()
        with patch.object(self.db, "_write_album", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.db.initialize()
        with closing(sqlite3.connect(self.db.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'achievement_%'")
                             .fetchone()[0], 0)
        for _ in range(2):
            self.db.initialize()
            model = self.db.load_model()
            self.assertEqual(model.counts, original)
            self.assertEqual(model.album.unlocks, {"first_press": Earned("2024-01-02"),
                                                  "old_friend": Earned("2024-01-04")})
        with closing(sqlite3.connect(self.db.path)) as conn, conn:
            conn.execute("DELETE FROM achievement_progress")
        self.db.initialize()
        self.assertEqual(self.db.load_model().album, model.album)

    def transfer(self, backup, db):
        model = db.load_model()
        io = Persistence(model, db)
        try:
            io.begin_import(backup.start, backup.end, backup.counts, self.root / "before.json", backup.achievements)
            self.assertTrue(io.finish_import(wait=True))
        finally:
            io.close()
        return model

    def test_empty_device_resumes_progress_after_restart_and_preserves_exact_minutes(self):
        self.db.initialize()
        model = self.db.load_model()
        for key in sorted((LETTERS - {"10"}) | (ARROWS - {"e0_48"})):
            model.accept(PhysicalEvent(1, key, True), self.today, minute="08:42")
        self.assertEqual(len(model.album.letters), 25)
        file = write_backup(self.root / "full.json", model.counts, None, None, model.album.snapshot())
        device_b = Database(self.root / "b.sqlite3")
        device_b.initialize()
        with patch.object(Album, "rebuild", side_effect=AssertionError("fast restore replayed history")):
            self.transfer(read_backup(file), device_b)
            restored = device_b.load_model()
        self.assertEqual(restored.album, model.album)
        self.assertEqual(restored.album.unlocks["first_press"].minute, "08:42")
        for key in ("10", "e0_48"):
            restored.accept(PhysicalEvent(1, key, True), self.today, minute="12:13")
        self.assertEqual(set(restored.album.unlocks), {"first_press", "alphabet", "four_letters"})

    def test_six_stamp_database_and_full_backup_upgrade_preserve_earned_minutes(self):
        self.db.initialize()
        counts = {("2024-01-10", "1c"): 4600, ("2024-04-01", "e0_1c"): 401}
        old = Album.rebuild(counts).snapshot()
        old["rules_version"] = 1
        old["progress"].pop("calendar")
        old["unlocks"] = [{"achievement_id": "first_press", "earned_day": "2024-01-10", "earned_minute": "08:42"},
                          {"achievement_id": "alphabet", "earned_day": "2023-11-10", "earned_minute": None}]
        self.db.save(counts, old)
        file = write_backup(self.root / "old.json", counts, None, None, old)
        upgraded = read_backup(file)
        self.db.initialize()
        model = self.db.load_model()
        self.assertEqual(model.album.unlocks, {"new_line": Earned("2024-04-01"),
                                               "first_press": Earned("2024-01-10", "08:42"),
                                               "alphabet": Earned("2023-11-10")})
        target = Database(self.root / "old-target.sqlite3")
        target.initialize()
        self.assertEqual(self.transfer(upgraded, target).album, model.album)
        with patch.object(Album, "rebuild", side_effect=AssertionError("migration repeated")):
            self.db.initialize()

    def test_full_backup_continues_second_sheet_progress_without_replay(self):
        counts = {((date(2024, 1, 1) + timedelta(days=i)).isoformat(), "1c"): 1 for i in range(55)}
        counts["2024-01-01", "1c"] = 4945
        album = Album.rebuild(counts)
        path = write_backup(self.root / "full.json", counts, None, None, album.snapshot())
        self.db.initialize()
        with patch.object(Album, "rebuild", side_effect=AssertionError("replayed current backup")):
            self.transfer(read_backup(path), self.db)
            restored = self.db.load_model()
        restored.accept(PhysicalEvent(1, "e0_1c", True), date(2024, 2, 25), minute="09:17")
        for key in ("new_line", "seven_colors"):
            self.assertEqual(restored.album.unlocks[key], Earned("2024-02-25", "09:17"))

    def test_v2_merge_idempotent_and_null_range_preserves_local_counts(self):
        self.db.initialize()
        self.db.save({("2024-01-01", "1e"): 9999})
        counts = {("2024-02-01", "1e"): 1}
        album = Album.rebuild(counts)
        album.merge({"alphabet": Earned("2023-12-01", "08:30")})
        file = self.root / "full.json"
        write_backup(file, counts, None, None, album.snapshot())
        for _ in range(2):
            result = self.transfer(read_backup(file), self.db)
            self.assertEqual(result.album.total, 10_000)
            self.assertEqual(result.album.unlocks["old_friend"], Earned("2024-02-01"))
            self.assertEqual(result.album.unlocks["first_press"], Earned("2024-01-01"))
            self.assertEqual(result.album.unlocks["alphabet"], Earned("2023-12-01", "08:30"))
        empty = Album.rebuild({})
        empty.merge({"echoes": Earned("2024-01-01")})
        write_backup(file, {}, None, None, empty.snapshot())
        before = (self.root / "before.json").read_bytes()
        result = self.transfer(read_backup(file), self.db)
        self.assertEqual(result.album.total, 10_000)
        self.assertIn("echoes", result.album.unlocks)
        self.assertEqual((self.root / "before.json").read_bytes(), before)

    def test_sql_failure_after_count_write_keeps_all_three_states_retryable(self):
        self.db.initialize()
        model = self.db.load_model()
        io = Persistence(model, self.db)
        self.addCleanup(io.close)
        model.accept(PhysicalEvent(1, "1e", True), self.today, minute="09:57")
        with closing(sqlite3.connect(self.db.path)) as conn:
            conn.execute("""CREATE TRIGGER fail_progress BEFORE UPDATE ON achievement_progress
                         BEGIN SELECT RAISE(ABORT, 'progress failure'); END""")
        self.assertFalse(io.flush())
        stored = self.db.load_model()
        self.assertFalse(stored.counts)
        self.assertFalse(stored.album.unlocks)
        with closing(sqlite3.connect(self.db.path)) as conn:
            conn.execute("DROP TRIGGER fail_progress")
        self.assertTrue(io.flush())
        self.assertEqual(self.db.load_model().album.unlocks["first_press"].minute, "09:57")
