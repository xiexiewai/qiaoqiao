import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox, QSystemTrayIcon

from qiaoqiao.app import Controller
from qiaoqiao.keys import PhysicalEvent
from qiaoqiao.layouts import LAYOUT_BY_ID
from qiaoqiao.monthly_report import write_report
from qiaoqiao.storage import Database
from test_app import APPLICATION, FakeListener
from test_backup_app import TestFileDialog


class MonthlyReviewAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "月度档案.html"
        self.month = date(2026, 11, 1)
        self.clock = self.enterContext(patch("qiaoqiao.app.datetime"))
        self.clock.now.return_value = datetime(2026, 12, 5, 23, 59)
        self.enterContext(patch("qiaoqiao.app.QFileDialog", TestFileDialog))
        self.open_url = self.enterContext(patch("qiaoqiao.app.QDesktopServices.openUrl", return_value=True))
        database = Database(self.path.parent / "counts.sqlite3")
        database.initialize()
        self.controller = Controller(APPLICATION, database, FakeListener)
        self.controller._tray_tip_shown = True
        self.errors = self.enterContext(patch.object(self.controller, "_show_error"))
        self.button = self.controller.window.monthly_button
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            self.controller.start()
        self.controller.timer.stop()
        APPLICATION.processEvents()

    def tearDown(self):
        self.controller.dispose()
        self.controller.window.deleteLater()
        self.controller.menu.deleteLater()
        self.controller.deleteLater()
        APPLICATION.processEvents()

    def choose_path(self):
        QTest.mouseClick(self.button, Qt.MouseButton.LeftButton)
        dialog = self.controller._data_dialog
        self.assertIsInstance(dialog, QFileDialog)
        self.assertEqual(Path(dialog.selectedFiles()[0]).name, "敲敲-月度回顾-2026年11月.html")
        self.assertFalse(dialog.testOption(QFileDialog.Option.DontConfirmOverwrite))
        dialog.selectFile(str(self.path))
        return dialog

    def button_colors(self, *positions):
        image = self.button.grab().toImage()
        scale = image.devicePixelRatio()
        # Sample above the text and icon, inside the button face.
        return [image.pixelColor(round(x * scale), round(5 * scale)).name() for x in positions]

    def test_progress_fill_advances_while_disabled_and_resumes_after_backup(self):
        self.assertEqual(self.button_colors(5, 104), ["#20463f", "#20463f"])
        empty = "#211e2d"
        for day, edge, fill in (
            (6, 5, empty),
            (12, 25, "#493760"),
            (19, 54, "#63405f"),
            (31, 103, "#75425b"),
        ):
            with self.subTest(day=day):
                self.clock.now.return_value = datetime(2026, 12, day)
                self.controller.tick()
                self.assertFalse(self.button.isEnabled())
                self.assertEqual(self.button_colors(edge - 2, edge + 1), [fill, empty])
        self.controller.export_data()
        self.assertEqual(self.button_colors(5, 90), [empty, empty])
        self.controller._data_dialog.reject()
        self.assertEqual(self.button_colors(5, 90), ["#75425b", "#75425b"])

    def test_midnight_and_tray_restore_recheck_dates(self):
        self.assertTrue(self.button.isEnabled())
        self.assertEqual(self.button.toolTip(), "点击生成你的月度回顾吧")
        self.clock.now.return_value = datetime(2026, 12, 6)
        self.controller.tick()
        self.assertFalse(self.button.isEnabled())
        self.assertEqual(self.button.toolTip(), "月度数据积累中，下个月的月初就可以查看啦")
        self.controller.export_monthly_review()
        self.assertIsNone(self.controller._data_dialog)
        self.controller.window.close()
        self.clock.now.return_value = datetime(2027, 1, 1)
        self.controller.restore_window()
        self.assertTrue(self.button.isEnabled())
        self.assertEqual(self.button_colors(5, 104), ["#20463f", "#20463f"])
        self.assertEqual(self.button.toolTip(), "点击生成你的月度回顾吧")

    def test_picker_cancel_backup_and_rollover(self):
        c = self.controller
        c.export_data()
        self.assertFalse(self.button.isEnabled())
        c._data_dialog.reject()
        dialog = self.choose_path()
        self.assertFalse(c.import_action.isEnabled())
        self.assertFalse(self.button.isEnabled())
        c.export_data()
        self.assertIs(c._data_dialog, dialog)
        dialog.reject()
        self.assertTrue(self.button.isEnabled())
        self.assertFalse(self.path.exists())
        for new_date in (datetime(2027, 1, 2), datetime(2026, 12, 6)):
            dialog = self.choose_path()
            self.clock.now.return_value = new_date
            dialog.accept()
            self.assertFalse(c._data_flow)
            self.assertIsNone(c._transfer_future)
            self.assertFalse(self.path.exists())
            self.assertIn("已过期", self.errors.call_args.args[0])
            self.clock.now.return_value = datetime(2026, 12, 5)
            c.refresh()

    def test_unsaved_snapshot_layout_and_busy_state(self):
        c = self.controller
        c.window.set_keyboard_layout("laptop")
        c.model.accept(PhysicalEvent(1, "1e", True), self.month, minute="19:35")
        with patch("qiaoqiao.app.write_report", wraps=write_report) as write:
            self.choose_path().accept()
            self.assertEqual(c.window.save_label.text(), "正在生成月度回顾")
            self.assertEqual(self.button_colors(5, 104), ["#211e2d", "#211e2d"])
            self.assertFalse(c.exit_action.isEnabled())
            self.assertFalse(c.export_action.isEnabled())
            self.assertFalse(c.request_exit())
            with self.assertRaises(RuntimeError):
                c.start_export(self.path, self.month, self.month)
            c.window.set_keyboard_layout("full")
            c._key(PhysicalEvent(1, "30", True))
            self.clock.now.return_value = datetime(2026, 12, 6)
            c._poll_transfer(wait=True, notify=False)
        write.assert_called_once_with(
            self.path, self.month, {("2026-11-01", "1e"): 1}, {("2026-11-01", 39): 1},
            LAYOUT_BY_ID["laptop"], datetime(2026, 12, 5, 23, 59),
        )
        document = self.path.read_text("utf-8")
        self.assertIn(LAYOUT_BY_ID["laptop"].name, document)
        self.assertIn('data-label="19:30 – 20:00" data-detail="1 次', document)
        self.assertNotIn("12 月 5 日", document)
        self.assertEqual(c.model.counts[("2026-12-05", "30")], 1)
        self.assertEqual(c.database.load(), {})
        self.assertTrue(c.exit_action.isEnabled())
        self.assertFalse(self.button.isEnabled())

    def test_error_keeps_data_and_can_retry_as_empty_report(self):
        c = self.controller
        c._key(PhysicalEvent(1, "1e", True))
        with self.assertRaises(ValueError):
            c.start_monthly_review(self.path.with_suffix(".txt"), self.month)
        with self.assertLogs("qiaoqiao", level="ERROR"), \
                patch("qiaoqiao.app.write_report", side_effect=OSError("disk full")):
            c.start_monthly_review(self.path, self.month)
            c._poll_transfer(wait=True)
        self.assertIn("生成月度回顾失败", self.errors.call_args.args[0])
        self.assertTrue(self.button.isEnabled())
        self.assertEqual(c.model.counts[("2026-12-05", "1e")], 1)
        self.choose_path().accept()
        c._poll_transfer(wait=True)
        self.assertIn("上月未记录敲击", self.path.read_text("utf-8"))
        self.assertIsInstance(c._dialogs[-1], QMessageBox)
        self.assertEqual(c._dialogs[-1].defaultButton().text(), "完成")
        c._dialogs[-1].defaultButton().click()
        self.open_url.assert_not_called()

    def test_open_report_or_directory_only_on_request(self):
        self.path.touch()
        for label, target in (("打开报告", self.path), ("打开文件夹", self.path.parent)):
            self.controller._show_monthly_result(self.path)
            box = self.controller._dialogs[-1]
            self.open_url.assert_not_called()
            next(button for button in box.buttons() if button.text() == label).click()
            self.open_url.assert_called_once_with(QUrl.fromLocalFile(str(target)))
            self.open_url.reset_mock()
        self.open_url.return_value = False
        self.controller._show_monthly_result(self.path)
        box = self.controller._dialogs[-1]
        next(button for button in box.buttons() if button.text() == "打开报告").click()
        self.assertIn(str(self.path), self.errors.call_args.args[1])

    def test_system_exit_finishes_report_and_flushes_latest_keys(self):
        c = self.controller
        c.start_monthly_review(self.path, self.month)
        c._key(PhysicalEvent(1, "1e", True))
        with patch.object(APPLICATION, "quit"), patch.object(c, "_show_monthly_result") as result:
            self.assertTrue(c.request_exit(system=True))
        result.assert_not_called()
        self.assertTrue(self.path.is_file())
        self.assertEqual(c.database.load(), {("2026-12-05", "1e"): 1})
