import unittest
from datetime import date

from qiaoqiao.core import CounterModel, MilestoneTracker, date_range, move_date
from qiaoqiao.keys import KEYS, PhysicalEvent, normalize


class CountingTests(unittest.TestCase):
    def setUp(self):
        self.model = CounterModel()
        self.day = date(2026, 10, 30)

    def press(self, device=1, key="1e", down=True, day=None):
        return self.model.accept(PhysicalEvent(device, key, down), day or self.day)

    def test_hold_only_counts_once_and_release_rearms(self):
        self.press()
        for _ in range(100):
            self.press()
        self.press(down=False)
        self.press()
        self.assertEqual(self.model.totals("day", self.day)["1e"], 2)

    def test_devices_do_not_share_pressed_state(self):
        self.press(1)
        self.press(2)
        self.press(1)
        self.assertEqual(self.model.totals("day", self.day)["1e"], 2)

    def test_chord_counts_each_physical_key(self):
        self.press(key="1d")
        self.press(key="2e")
        self.assertEqual(sum(self.model.totals("day", self.day).values()), 2)

    def test_cross_midnight_hold_is_not_recounted(self):
        tomorrow = date(2026, 10, 31)
        self.press()
        self.press(day=tomorrow)
        self.assertEqual(sum(self.model.totals("day", tomorrow).values()), 0)
        self.press(down=False, day=tomorrow)
        self.press(day=tomorrow)
        self.assertEqual(self.model.totals("day", tomorrow)["1e"], 1)

    def test_device_removal_clears_only_that_device(self):
        self.press(1)
        self.press(2)
        self.model.release_device(1)
        self.press(1)
        self.press(2)
        self.assertEqual(self.model.totals("all", self.day)["1e"], 3)

    def test_recovery_clears_stuck_states(self):
        self.press()
        self.model.release_all()
        self.press()
        self.assertEqual(self.model.totals("all", self.day)["1e"], 2)

    def test_failed_snapshot_retry_uses_latest_values(self):
        self.press()
        old = self.model.snapshot_dirty()
        self.press(down=False)
        self.press()
        self.model.retry(old)
        self.assertEqual(self.model.snapshot_dirty().daily[(self.day.isoformat(), "1e")], 2)

    def test_slots_share_press_filter_and_local_day_boundaries(self):
        down = PhysicalEvent(1, "1e", True)
        other = PhysicalEvent(2, "1e", True)
        tomorrow = date(2026, 10, 31)
        self.model.accept(down, self.day, minute="09:29")
        self.assertFalse(self.model.accept(down, self.day, minute="09:30"))
        self.model.accept(other, self.day, minute="09:30")
        self.model.release_all()
        self.model.accept(down, self.day, minute="23:59")
        self.assertFalse(self.model.accept(down, tomorrow, minute="00:00"))
        self.model.accept(other, tomorrow, minute="00:00")
        self.model.accept(PhysicalEvent(3, "1e", True), tomorrow, counting=False, minute="00:30")
        slots = self.model.day_slots(self.day)
        self.assertEqual(len(slots), 48)
        self.assertEqual([i for i, n in enumerate(slots) if n], [18, 19, 47])
        self.assertEqual(sum(slots), sum(self.model.totals("day", self.day).values()))
        self.assertEqual(self.model.day_slots(tomorrow), (1,) + (0,) * 47)

    def test_aggregation_contains_saved_history_and_live_counts(self):
        model = CounterModel({("2026-10-29", "1e"): 3, ("2026-09-30", "1e"): 10})
        model.accept(PhysicalEvent(1, "1e", True), self.day)
        self.assertEqual(model.totals("day", self.day)["1e"], 1)
        self.assertEqual(model.totals("week", self.day)["1e"], 4)
        self.assertEqual(model.totals("month", self.day)["1e"], 4)
        self.assertEqual(model.totals("all", self.day)["1e"], 14)


class MilestoneTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 11, 2)

    def test_threshold_is_consumed_only_once(self):
        tracker = MilestoneTracker(self.day, 998)
        tracker.record_press()
        self.assertIsNone(tracker.take_pending())
        tracker.record_press()
        self.assertEqual(tracker.take_pending(), 1000)
        self.assertIsNone(tracker.take_pending())
        tracker.record_press()
        self.assertIsNone(tracker.pending)

    def test_existing_counts_start_at_next_absolute_thousand(self):
        tracker = MilestoneTracker(self.day, 4320)
        self.assertIsNone(tracker.pending)
        for _ in range(679):
            tracker.record_press()
        self.assertIsNone(tracker.pending)
        tracker.record_press()
        self.assertEqual(tracker.take_pending(), 5000)

    def test_backlog_keeps_only_highest_threshold(self):
        tracker = MilestoneTracker(self.day, 999)
        for _ in range(2002):
            tracker.record_press()
        self.assertEqual(tracker.total, 3001)
        self.assertEqual(tracker.take_pending(), 3000)
        self.assertIsNone(tracker.take_pending())

    def test_toggling_discards_pending_and_disabled_thresholds(self):
        tracker = MilestoneTracker(self.day, 999)
        tracker.record_press()
        tracker.set_enabled(False)
        self.assertIsNone(tracker.pending)
        for _ in range(1000):
            tracker.record_press()
        tracker.set_enabled(True)
        self.assertIsNone(tracker.pending)
        for _ in range(1000):
            tracker.record_press()
        self.assertEqual(tracker.take_pending(), 3000)

    def test_reset_drops_previous_day_pending_and_preserves_toggle(self):
        tracker = MilestoneTracker(self.day, 999)
        tracker.record_press()
        tracker.reset(date(2026, 11, 3), 999)
        self.assertIsNone(tracker.pending)
        tracker.record_press()
        self.assertEqual(tracker.take_pending(), 1000)
        tracker.set_enabled(False)
        tracker.reset(date(2026, 11, 4), 0)
        self.assertFalse(tracker.enabled)
        self.assertEqual(tracker.handled, 0)

    def test_saved_checkpoint_can_be_ahead_of_database(self):
        tracker = MilestoneTracker(self.day, 999, handled=1000)
        tracker.record_press()
        self.assertIsNone(tracker.pending)
        for _ in range(1000):
            tracker.record_press()
        self.assertEqual(tracker.take_pending(), 2000)

    def test_reenabling_preserves_checkpoint_ahead_of_total(self):
        tracker = MilestoneTracker(self.day, 999, handled=2000)
        tracker.set_enabled(False)
        tracker.set_enabled(True)
        for _ in range(1001):
            tracker.record_press()
        self.assertIsNone(tracker.pending)
        self.assertEqual(tracker.handled, 2000)


class KeyMappingTests(unittest.TestCase):
    def test_104_unique_physical_positions(self):
        self.assertEqual(len(KEYS), 104)
        self.assertEqual(len({key.key_id for key in KEYS}), 104)

    def test_left_right_and_numpad_are_distinct(self):
        for code, vk in ((0x1D, 0x11), (0x38, 0x12), (0x1C, 0x0D), (0x48, 0x26)):
            self.assertNotEqual(normalize(1, code, 0, vk).key_id, normalize(1, code, 2, vk).key_id)

    def test_num_lock_does_not_change_numpad_key_identity(self):
        self.assertEqual(normalize(1, 0x47, 0, 0x67).key_id, normalize(1, 0x47, 0, 0x24).key_id)
        self.assertEqual(normalize(1, 0x45, 2, 0x90).key_id, "45")

    def test_fake_prefixes_and_overrun_ignored(self):
        for code, flags, vk in ((0x2A, 2, 0x10), (0x36, 2, 0x10), (0x1D, 4, 0x11),
                                (0xFF, 0, 0xFF), (0, 0, 0), (0x30, 0, 0xFF)):
            self.assertIsNone(normalize(1, code, flags, vk))

    def test_print_screen_alt_variant_is_same_key(self):
        self.assertEqual(normalize(1, 0x54, 0, 0x2C).key_id, "e0_37")

    def test_pause_without_release_can_be_pressed_again(self):
        model = CounterModel()
        for _ in range(2):
            model.accept(normalize(1, 0x45, 4, 0x13), date(2026, 10, 30))
        self.assertEqual(model.totals("all", date.today())["e1_45"], 2)
        self.assertFalse(model.pressed)

    def test_unknown_scan_code_preserved(self):
        self.assertEqual(normalize(9, 0x64, 2, 0x7C).key_id, "e0_64")


class CalendarTests(unittest.TestCase):
    def test_week_crosses_year(self):
        self.assertEqual(date_range("week", date(2027, 1, 1)), (date(2026, 12, 28), date(2027, 1, 3)))

    def test_month_leap_day(self):
        self.assertEqual(date_range("month", date(2028, 2, 12)), (date(2028, 2, 1), date(2028, 2, 29)))

    def test_month_navigation_clamps_day(self):
        self.assertEqual(move_date(date(2026, 1, 31), "month", 1), date(2026, 2, 28))
        self.assertEqual(move_date(date(2026, 12, 31), "month", 1), date(2027, 1, 31))


class TrendTests(unittest.TestCase):
    def test_shared_totals_include_unsaved_counts_and_exclude_future_rows(self):
        model = CounterModel({
            ("2026-10-28", "1e"): 9,
            ("2026-11-01", "1e"): 15,
            ("2026-11-02", "1e"): 4,
            ("2026-11-02", "47"): 7,
            ("2026-11-03", "e0_64"): 3,
            ("2026-11-04", "1e"): 9999,
        })
        today = date(2026, 11, 3)
        model.accept(PhysicalEvent(1, "47", True), today)
        snapshot = model.trends(today)
        self.assertEqual((snapshot.today_total, snapshot.week_total, snapshot.month_total), (4, 15, 30))
        self.assertEqual(snapshot.top_keys, (("47", 8), ("1e", 4), ("e0_64", 3)))
        self.assertEqual(snapshot.peak.day, date(2026, 11, 1))
        self.assertEqual(snapshot.peak.count, 15)
        self.assertEqual(snapshot.recent_days[0].day, date(2026, 10, 28))
        self.assertIsNone(snapshot.month_days[3].count)
        self.assertEqual(model.dirty, {("2026-11-03", "47")})

    def test_missing_history_is_unknown_but_today_is_zero_so_far(self):
        snapshot = CounterModel().trends(date(2026, 11, 3))
        self.assertEqual([day.count for day in snapshot.recent_days], [None] * 6 + [0])
        self.assertEqual([day.count for day in snapshot.month_days[:4]], [None, None, 0, None])
        self.assertFalse(snapshot.top_keys)
        self.assertIsNone(snapshot.peak)
        self.assertEqual(snapshot.month_total, 0)

    def test_explicit_zero_record_is_distinct_from_missing_day(self):
        snapshot = CounterModel({("2026-11-01", "1e"): 0}).trends(date(2026, 11, 3))
        self.assertEqual(snapshot.month_days[0].count, 0)
        self.assertIsNone(snapshot.month_days[1].count)
        self.assertIsNone(snapshot.peak)

    def test_year_boundary_week_includes_december_but_month_does_not(self):
        snapshot = CounterModel({
            ("2026-12-27", "1e"): 30,
            ("2026-12-28", "1e"): 7,
            ("2026-12-31", "1e"): 8,
            ("2027-01-01", "30"): 4,
        }).trends(date(2027, 1, 1))
        self.assertEqual(snapshot.week_start, date(2026, 12, 28))
        self.assertEqual(snapshot.week_total, 19)
        self.assertEqual(snapshot.month_total, 4)
        self.assertEqual(snapshot.recent_days[0].day, date(2026, 12, 26))
        self.assertEqual(len(snapshot.month_days), 31)

    def test_leap_month_and_rollover_without_new_events(self):
        model = CounterModel({("2028-02-29", "1e"): 12})
        february = model.trends(date(2028, 2, 29))
        march = model.trends(date(2028, 3, 1))
        self.assertEqual(len(february.month_days), 29)
        self.assertEqual(march.today_total, 0)
        self.assertEqual(march.month_total, 0)
        self.assertEqual(march.week_total, 12)
        self.assertEqual(march.recent_days[-2].count, 12)

    def test_top_ten_ties_use_physical_id_and_peak_uses_first_date(self):
        counts = {("2026-11-02", f"{index:02x}"): 10 for index in range(20, 0, -1)}
        counts[("2026-11-03", "1e")] = 200
        snapshot = CounterModel(counts).trends(date(2026, 11, 3))
        self.assertEqual(snapshot.top_keys[0], ("1e", 200))
        self.assertEqual([key for key, _ in snapshot.top_keys[1:]], [f"{i:02x}" for i in range(1, 10)])
        self.assertEqual(snapshot.week_total, 400)
        self.assertEqual(snapshot.peak.day, date(2026, 11, 2))

    def test_monday_starts_new_ranking_and_large_totals_remain_exact(self):
        count = 9_223_372_036_854_775_807
        snapshot = CounterModel({
            ("2026-11-01", "1e"): count,
            ("2026-11-02", "1d"): count,
            ("2026-11-02", "e0_1d"): count,
        }).trends(date(2026, 11, 2))
        self.assertEqual(snapshot.week_total, 2 * count)
        self.assertEqual(snapshot.month_total, 3 * count)
        self.assertEqual(snapshot.top_keys, (("1d", count), ("e0_1d", count)))


if __name__ == "__main__":
    unittest.main()
