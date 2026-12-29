import unittest
from datetime import date

from qiaoqiao.core import CounterModel
from qiaoqiao.keys import PhysicalEvent
from qiaoqiao.monthly_review import build_review, clock_label, review_month, review_progress


MONTH = date(2026, 11, 1)  # Five Sundays and Mondays, four of each other weekday.


def daily(values, month=MONTH):
    return {(month.replace(day=i).isoformat(), "1e"): n for i, n in enumerate(values, 1)}


class MonthlyReviewTests(unittest.TestCase):
    def test_gate_and_rollovers(self):
        for n in (1, 2, 3, 4, 5):
            self.assertEqual(review_month(date(2027, 1, n)), date(2026, 12, 1))
        for n in (6, 15, 31):
            self.assertIsNone(review_month(date(2027, 1, n)))
        for first, length in ((date(2027, 3, 1), 28), (date(2028, 3, 1), 29),
                              (date(2027, 5, 1), 30), (date(2027, 1, 1), 31)):
            self.assertEqual(len(build_review(review_month(first), {}, {}).days), length)

    def test_review_progress_resets_after_open_window_and_fills_at_rollover(self):
        for today, expected in (
            (date(2026, 12, 5), 1.0),
            (date(2026, 12, 6), 0.0),
            (date(2026, 12, 19), 0.5),
            (date(2026, 12, 31), 25 / 26),
            (date(2027, 1, 1), 1.0),
            (date(2027, 2, 28), 22 / 23),
            (date(2028, 2, 29), 23 / 24),
            (date(2028, 4, 30), 24 / 25),
        ):
            with self.subTest(today=today):
                self.assertAlmostEqual(review_progress(today), expected)

    def test_empty_month_ignores_zero_rows_and_preserves_previous(self):
        report = build_review(MONTH, {("2026-11-30", "1e"): 0, ("2026-10-31", "1e"): 50}, {})
        self.assertEqual((report.total, report.previous, report.active, report.average), (0, 50, 0, 0))
        self.assertEqual((report.keys, report.days, report.slots), ({}, (0,) * 30, (0,) * 48))
        self.assertEqual((report.peak_day, report.headline, report.stories), (None, "", {}))

    def test_natural_month_filter_and_stable_ties(self):
        counts = {
            ("2026-11-30", "01"): 999, ("2026-12-01", "39"): 4, ("2026-12-31", "1e"): 4,
            ("2027-01-01", "01"): 999, ("2027-01-31", "7e"): 10, ("2027-01-01", "1c"): 10,
            ("2027-02-01", "1e"): 999, ("2027-01-31", "e0_1c"): 999,
        }
        report = build_review(date(2027, 1, 1), counts, {("2026-12-31", 0): 4, ("2027-02-01", 0): 999})
        self.assertEqual((report.total, report.previous, report.active), (2018, 8, 2))
        self.assertEqual(report.peak_day, date(2027, 1, 1))
        self.assertEqual(list(report.keys), ["01", "e0_1c", "1c", "7e"])
        self.assertEqual(sum(report.slots), 0)
        self.assertFalse(report.headline)
        self.assertEqual(report, build_review(report.month, dict(reversed(counts.items())), {}))

    def test_missing_days_are_zero_in_report_only_and_live_state_is_preserved(self):
        model = CounterModel()
        model.accept(PhysicalEvent(1, "39", True), MONTH, minute="23:59")
        report = build_review(MONTH, model.counts, model.intraday)
        self.assertEqual(report.days, (1,) + (0,) * 29)
        self.assertEqual(report.slots, (0,) * 47 + (1,))
        self.assertIsNone(model.trends(date(2026, 11, 5)).month_days[1].count)
        self.assertEqual(model.snapshot_dirty().daily, {("2026-11-01", "39"): 1})
        model.accept(PhysicalEvent(2, "39", True), MONTH)
        self.assertEqual(report.keys, {"39": 1})

    def test_weekdays_and_half_up_rounding_include_inactive_days(self):
        report = build_review(MONTH, daily([5, 38, 2]), {})
        self.assertEqual(report.weekdays, (8, 1, 0, 0, 0, 0, 1))
        self.assertEqual(report.average, 2)
        huge = 2**63 - 1
        self.assertEqual(build_review(MONTH, daily([huge] * 30), {}).average, huge)

    def test_daily_compares_averages_and_streak_stays_in_the_month(self):
        first = date(2026, 12, 1)
        report = build_review(first, daily([100] * 31, first), {})
        self.assertEqual(report.stories["daily"][0], "平稳演奏家")
        self.assertEqual(report.headline, "全勤演奏家")
        counts = daily([0] * 16 + [100] * 8 + [0] * 6)
        counts["2026-10-31", "01"] = 100
        report = build_review(MONTH, counts, {})
        self.assertEqual(report.stories["daily"][0], "渐入佳境")
        self.assertEqual(report.headline, "八天连奏")
        self.assertIn("17", report.stories["calendar"][1])
        self.assertIn("24", report.stories["calendar"][1])

    def test_small_rounded_means_do_not_create_misleading_trends(self):
        report = build_review(MONTH, daily([1] * 5), {})
        self.assertEqual(report.average, 0)
        self.assertFalse(report.stories["daily"][0])
        self.assertFalse(report.stories["weekday"][0])
        # The two halves average 0.87 and 1.13, both displayed as 1.
        report = build_review(MONTH, daily([1] * 13 + [0] * 2 + [1] * 14 + [3]), {})
        self.assertFalse(report.stories["daily"][0])

    def test_weekday_ties_and_distinct_peak(self):
        report = build_review(MONTH, daily([10] * 30), {})
        self.assertEqual(report.stories["weekday"][0], "")
        values = [11 if i % 7 == 6 else 10 for i in range(30)]
        report = build_review(MONTH, daily(values), {})
        self.assertEqual(report.stories["weekday"][0], "周六领奏")
        report = build_review(MONTH, daily([10, 0, 0, 0, 0, 0, 10] * 4), {})
        self.assertEqual(report.stories["weekday"][0], "周末狂想曲")

    def test_physical_keys_drive_independent_rank_and_heatmap_notes(self):
        counts = daily([3] * 5)
        counts.update({("2026-11-01", "39"): 50, ("2026-11-02", "12"): 20})
        report = build_review(MONTH, counts, {})
        self.assertEqual(report.stories["key"][0], "左侧双星")
        self.assertEqual(report.stories["rank"][0], "空格键独奏")
        counts["2026-11-01", "1c"] = 50
        self.assertEqual(build_review(MONTH, counts, {}).stories["rank"][0], "")
        counts["2026-11-01", "e0_1c"] = 100
        report = build_review(MONTH, counts, {})
        self.assertEqual(report.stories["key"][0], "数字魔法师")
        self.assertNotEqual(report.stories["rank"][0], "回车指挥官")

    def test_time_title_requires_complete_coverage_and_enough_days(self):
        counts = daily([10] * 5)
        slots = {(day, i): n for day, _ in counts for i, n in ((38, 2), (47, 1), (21, 7))}
        report = build_review(MONTH, counts, slots)
        self.assertEqual(report.headline, "夜间钢琴演奏家")
        self.assertIn("19:00 至 24:00", report.stories["slot"][1])
        self.assertIn("30.0%", report.stories["slot"][1])
        self.assertEqual(report.slots[38], 10)
        self.assertEqual(report.slots[47], 5)
        slots.pop(("2026-11-03", 21))
        report = build_review(MONTH, counts, slots)
        self.assertEqual(sum(report.slots), 43)
        self.assertEqual(report.stories["slot"][0], "")
        self.assertEqual(report.headline, "五天连奏")
        one_night = daily([100, 10, 10, 10, 10])
        slots = {(day, 47 if n == 100 else 21): n for (day, _), n in one_night.items()}
        self.assertFalse(build_review(MONTH, one_night, slots).stories["slot"][0])
        four_nights = daily([10] * 4)
        slots = {(day, 47): n for (day, _), n in four_nights.items()}
        self.assertFalse(build_review(MONTH, four_nights, slots).stories["slot"][0])

    def test_rounded_coverage_is_not_the_completeness_check(self):
        self.assertEqual((clock_label(0), clock_label(47), clock_label(48)), ("00:00", "23:30", "24:00"))
        counts = daily([100_000] * 5)
        slots = {(day, 47): n for (day, _), n in counts.items()}
        slots["2026-11-01", 47] -= 1
        report = build_review(MONTH, counts, slots)
        self.assertEqual(f"{sum(report.slots) / report.total:.1%}", "100.0%")
        self.assertFalse(report.stories["slot"][0])

    def test_narration_is_stable_for_same_month_and_varies_across_months(self):
        first = date(2026, 12, 1)
        report = build_review(MONTH, daily([10] * 8), {})
        later = build_review(first, daily([10] * 8, first), {})
        self.assertEqual(report, build_review(MONTH, daily([10] * 8), {}))
        self.assertEqual(report.headline, later.headline)
        self.assertNotEqual(report.stories["calendar"][1], later.stories["calendar"][1])
