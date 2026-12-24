import base64
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from qiaoqiao.layouts import DEFAULT_LAYOUT, LAYOUTS, LAYOUT_BY_ID
from qiaoqiao.monthly_report import render_report, write_report
from qiaoqiao.monthly_review import build_review
from qiaoqiao.theme import HEAT_STOPS


MONTH = date(2026, 11, 1)
NOW = datetime(2026, 12, 3, 8, 30)


class ReportPage(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.images = []
        self.hits = {}
        self.shapes = {}
        self.active = None
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag in {"img", "link", "image", "script"} and ("src" in attr or "href" in attr):
            self.images.append(attr.get("src") or attr.get("href"))
        if "data-id" in attr:
            self.active = (attr["class"].split()[1], attr["data-id"])
            if self.active in self.hits:
                raise AssertionError(f"duplicate control {self.active}")
            self.hits[self.active] = attr
        if self.active and attr.get("class") == "lit" and tag == "path":
            self.shapes[self.active] = attr["fill"]

    def handle_endtag(self, tag):
        if tag in ("g", "button"):
            self.active = None


class MonthlyReportTests(unittest.TestCase):
    def setUp(self):
        self.counts = {("2026-11-01", k): n for k, n in (
            ("e0_1c", 500), ("39", 200), ("1c", 120), ("1e", 90), ("e0_1d", 80), ("1d", 10),
        )}
        self.slots = {("2026-11-01", 0): 123, ("2026-11-01", 47): 877}
        self.review = build_review(MONTH, self.counts, self.slots)

    def test_generated_file_is_standalone_and_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "我的报告.HTML"
            with ThreadPoolExecutor(max_workers=1) as worker:
                worker.submit(write_report, path, MONTH, self.counts, self.slots, DEFAULT_LAYOUT, NOW).result()
            self.assertEqual(list(path.parent.iterdir()), [path])
            document = path.read_text("utf-8")
            self.assertEqual(document, render_report(self.review, DEFAULT_LAYOUT, NOW))
        self.assertIn("2026.11.01 – 11.30", document)
        self.assertIn("2026-12-03 08:30", document)
        self.assertNotIn("演示数据", document)
        self.assertNotIn("http:", document)
        self.assertNotIn("https:", document)
        self.assertNotIn(str(Path(__file__).resolve().parent.parent), document)
        page = ReportPage(document)
        self.assertGreaterEqual(len(page.images), 4)
        for uri in page.images:
            header, contents = uri.split(",", 1)
            self.assertEqual(header, "data:image/png;base64")
            self.assertTrue(base64.b64decode(contents, validate=True).startswith(b"\x89PNG"))
        self.assertIn("pointerenter", document)
        self.assertEqual(Counter(kind for kind, _ in page.hits), {
            "daily": 30, "calendar": 30, "key": 104, "weekday": 7, "rank": 5, "slot": 48,
        })
        self.assertEqual(page.hits["slot", "slot-47"]["data-label"], "23:30 – 24:00")
        self.assertIn("877 次", page.hits["slot", "slot-47"]["data-detail"])
        self.assertIn("0 次　未使用键盘", page.hits["calendar", "day-2"]["data-detail"])

    def test_layout_heat_scale_and_corresponding_controls(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout.name):
                document = render_report(self.review, layout, NOW)
                page = ReportPage(document)
                self.assertIn(layout.name, document)
                self.assertNotIn("key-None", document)
                self.assertEqual(">Fn</text>" in document, any(k.key_id is None for k in layout.keys))
                self.assertEqual({k for kind, k in page.hits if kind == "key"},
                                 {"key-" + k for k in layout.key_ids})
                self.assertEqual({k for kind, k in page.hits if kind == "extra"},
                                 {"key-" + k for k in self.review.keys.keys() - layout.key_ids})
                hot = "e0_1c" if "e0_1c" in layout.key_ids else "39"
                self.assertEqual(page.shapes["key", "key-" + hot], HEAT_STOPS[-1][1].lower())
                self.assertIn("50.0%", page.hits["rank", "key-e0_1c"]["data-detail"])
                self.assertNotIn(("rank", "key-1d"), page.hits)
                for (kind, identity), hit in page.hits.items():
                    self.assertIn(hit["tabindex"], ("0", "-1"))
                    self.assertTrue(hit["aria-label"])
                    if kind == "rank":
                        peer = "key" if ("key", identity) in page.hits else "extra"
                        self.assertEqual(hit["data-detail"], page.hits[peer, identity]["data-detail"])
                    if kind == "daily":
                        self.assertEqual(hit["data-detail"], page.hits["calendar", identity]["data-detail"])

    def test_empty_month_no_false_peak_or_chart(self):
        document = render_report(build_review(MONTH, {}, {}), DEFAULT_LAYOUT, NOW)
        self.assertIn("上月未记录敲击", document)
        self.assertNotIn("月 1 日最高", document)
        self.assertNotIn("分时数据覆盖", document)
        self.assertFalse(ReportPage(document).hits)

    def test_legacy_and_partial_data(self):
        slots = dict(self.slots)
        slots["2026-11-01", 47] -= 1
        document = render_report(build_review(MONTH, self.counts, slots), DEFAULT_LAYOUT, NOW)
        self.assertIn("分时覆盖率 99.9%", document)
        self.assertNotIn("夜间钢琴演奏家", document)
        self.assertNotIn("覆盖本月全部敲击", document)
        doc = render_report(build_review(MONTH, self.counts, {}), DEFAULT_LAYOUT, NOW)
        self.assertIn("本月暂无分时统计数据", doc)
        self.assertNotIn('class="hit slot"', doc)
        self.assertIn('class="hit daily"', doc)

    def test_sparse_leap_month_outside_only_and_big_numbers(self):
        for year, last in ((2027, 28), (2028, 29)):
            day = f"{year}-02-{last}"
            n = 2**63 - 1
            report = build_review(date(year, 2, 1), {(day, "e0_1c"): n}, {(day, 34): n})
            document = render_report(report, LAYOUT_BY_ID["60"], NOW)
            page = ReportPage(document)
            self.assertIn(f"{n:,}", document)
            self.assertIn("布局内用过 0 个键", document)
            self.assertIn("小键盘 Enter", document)
            self.assertIn("1 月未记录敲击", document)
            self.assertEqual(sum(k == "rank" for k, _ in page.hits), 1)
            self.assertEqual(sum(k == "calendar" for k, _ in page.hits), last)

    def test_trend_and_peak_date(self):
        for current, expected in ((75, "-25.0%"), (200, "+100.0%"), (100, "与 12 月持平")):
            counts = {("2026-12-25", "1e"): 100, ("2027-01-30", "1e"): current}
            review = build_review(date(2027, 1, 1), counts, {})
            document = render_report(review, DEFAULT_LAYOUT, datetime(2027, 2, 3))
            self.assertIn(expected, document)
            self.assertIn("1 月 30 日最高", document)
            self.assertEqual(document.count('class="hit daily"'), 31)

    def test_failure_does_not_truncate_or_leave_partial_files(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "archive.html"
            original.write_bytes(b"previous")
            with patch("qiaoqiao.backup.os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
                write_report(original, MONTH, self.counts, {}, DEFAULT_LAYOUT, NOW)
            self.assertEqual(original.read_bytes(), b"previous")
            self.assertEqual(list(original.parent.iterdir()), [original])
            with self.assertRaises(ValueError):
                write_report(original.with_suffix(".json"), MONTH, {}, {}, DEFAULT_LAYOUT, NOW)
