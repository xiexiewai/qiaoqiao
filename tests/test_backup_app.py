import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QDate, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QLineEdit, QSystemTrayIcon, QToolButton

from qiaoqiao.app import Controller
from qiaoqiao.achievements import Album, Earned
from qiaoqiao.backup import Backup, read_backup, write_backup
from qiaoqiao.keys import PhysicalEvent
from qiaoqiao.storage import Database
from qiaoqiao.theme import PixelIconLabel, pixel_icon
from qiaoqiao.ui import BackupDialog
from test_app import APPLICATION, FakeListener


class TestFileDialog(QFileDialog):
    __test__ = False

    def __init__(self, *args):
        super().__init__(*args)
        self.setOption(QFileDialog.Option.DontUseNativeDialog)


class BackupAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.database = Database(self.directory / "counts.sqlite3")
        self.database.initialize()
        self.controller = Controller(APPLICATION, self.database, FakeListener)
        self.controller._tray_tip_shown = True
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            self.controller.start()
        self.controller.timer.stop()
        self.errors = patch.object(self.controller, "_show_error").start()
        self.results = patch.object(self.controller, "_show_result").start()
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        APPLICATION.processEvents()

    def tearDown(self):
        self.controller.dispose()
        self.controller.window.deleteLater()
        self.controller.menu.deleteLater()
        self.controller.deleteLater()
        APPLICATION.processEvents()
        patch.stopall()
        self.temp.cleanup()

    def tap(self, key="1e"):
        self.controller._key(PhysicalEvent(1, key, True))
        self.controller._key(PhysicalEvent(1, key, False))

    def incoming(self, counts, start=None, end=None):
        path = self.directory / "incoming.qiaoqiao.json"
        write_backup(path, counts, start or self.today, end or self.today)
        return read_backup(path)

    def test_export_snapshot_includes_unsaved_counts_and_excludes_later_presses(self):
        self.tap()
        self.assertEqual(self.database.load(), {})
        path = self.directory / "export.qiaoqiao.json"
        self.controller.start_export(path, self.today, self.today)
        self.tap()
        self.controller._poll_transfer(wait=True)
        self.assertEqual(read_backup(path).counts, {(self.today.isoformat(), "1e"): 1})
        self.assertEqual(sum(read_backup(path).intraday.values()), 1)
        self.assertEqual(sum(self.controller.model.day_slots(self.today)), 2)
        self.assertEqual(self.controller.model.counts[(self.today.isoformat(), "1e")], 2)
        self.assertTrue(self.controller.export_action.isEnabled())
        self.results.assert_called_once()

    def test_export_failure_keeps_counts_and_reenables_actions(self):
        self.tap()
        with self.assertLogs("qiaoqiao", level="ERROR"), \
                patch("qiaoqiao.app.write_backup", side_effect=OSError("disk full")):
            self.controller.start_export(self.directory / "export.qiaoqiao.json", self.today, self.today)
            self.controller._poll_transfer(wait=True)
        self.assertEqual(self.controller.model.counts[(self.today.isoformat(), "1e")], 1)
        self.assertTrue(self.controller.import_action.isEnabled())
        self.errors.assert_called_once()
        self.assertTrue(self.controller.persistence.flush())

    def test_full_export_captures_latest_extent_and_unsaved_award_together(self):
        path = self.directory / "full.qiaoqiao.json"
        self.tap()
        self.controller.start_export(path, self.yesterday, self.yesterday, full=True)
        self.tap("10")
        self.controller._poll_transfer(wait=True)
        backup = read_backup(path)
        self.assertEqual((backup.start, backup.end), (self.today, self.today))
        self.assertEqual(sum(backup.intraday.values()), 1)
        restored = Album.from_snapshot(backup.achievements)
        self.assertEqual(restored.total, 1)
        self.assertEqual(restored.unlocks["first_press"], self.controller.model.album.unlocks["first_press"])
        self.assertIsNotNone(restored.unlocks["first_press"].minute)

    def test_full_backup_subrange_keeps_outside_slots_and_refreshes_chart(self):
        self.tap()
        original = dict(self.controller.model.intraday)
        counts = {(self.yesterday.isoformat(), "1e"): 12, (self.today.isoformat(), "30"): 20}
        slots = {(self.yesterday.isoformat(), 47): 12, (self.today.isoformat(), 0): 20}
        path = write_backup(self.directory / "slots.json", counts, None, None, Album.rebuild(counts).snapshot(), slots)
        backup = read_backup(path)
        self.controller.start_import(backup, self.yesterday, self.yesterday)
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.database.load_model().intraday, original | {(self.yesterday.isoformat(), 47): 12})
        self.controller.start_import(backup, self.yesterday, self.today, full=True)
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.database.load_model().intraday, slots)
        self.assertEqual(self.controller.model.intraday, slots)
        self.assertEqual(self.controller.window.intraday.values[0], 20)

    def test_full_and_explicit_partial_restore_at_identical_dates(self):
        counts = {(self.today.isoformat(), "1e"): 7}
        incoming = Album.rebuild(counts)
        incoming.merge({"alphabet": Earned("2024-01-01")})
        file = write_backup(self.directory / "full.json", counts, None, None, incoming.snapshot())
        backup = read_backup(file)
        for mode in ("custom", "all"):
            self.controller._preview_import(backup)
            dialog = self.controller._data_dialog
            self.assertEqual(dialog.mode, "all")
            dialog.confirm.click()
            dialog.mode_buttons[mode].click()
            self.assertFalse(dialog.submit_button.isEnabled())
            dialog.confirm.click()
            dialog.accept()
            self.controller._poll_transfer(wait=True)
            self.assertEqual("alphabet" in self.controller.model.album.unlocks, mode == "all")
        self.assertEqual(self.database.load_model().album.unlocks, self.controller.model.album.unlocks)
        with patch.object(QSystemTrayIcon, "showMessage") as notify:
            self.tap()
            self.controller.tick()
            notify.assert_not_called()
        self.assertFalse(self.controller.window.notice.isVisible())
        self.assertFalse(self.controller.window.album_mark.text())
        self.controller.start_import(self.incoming({}), self.today, self.today)
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.controller.model.album.total, 0)
        self.assertIn("alphabet", self.controller.model.album.unlocks)

    def test_badges_only_can_be_exported_and_confirmed_without_deleting_statistics(self):
        empty = Album.rebuild({})
        empty.merge({"old_friend": Earned("2024-01-01")})
        self.controller.model.album = empty
        self.controller.export_data()
        dialog = self.controller._data_dialog
        dialog.mode_buttons["all"].click()
        self.assertEqual(dialog.selected_range(), (None, None))
        self.assertIn("1 枚", dialog.warning_label.text())
        self.assertIn("保留目标设备的统计", dialog.warning_label.text())
        dialog.reject()
        path = self.directory / "awards.qiaoqiao.json"
        self.controller.start_export(path, None, None, full=True)
        self.controller._poll_transfer(wait=True)
        self.tap()
        backup = read_backup(path)
        self.controller._preview_import(backup)
        dialog = self.controller._data_dialog
        self.assertIn("无统计范围", dialog.summary_label.text())
        self.assertEqual(dialog.confirm.accessibleName(), "确认合并徽章，保留本机统计")
        self.assertFalse(dialog.mode_buttons["custom"].isEnabled())
        dialog.confirm.click()
        dialog.accept()
        self.controller._poll_transfer(wait=True)
        self.assertIsNone(self.controller._transfer_path)
        self.assertEqual(self.database.load_model().album.total, 1)
        self.assertFalse((self.directory / "backups").exists())

    def test_album_from_tray_keyboard_detail_focus_and_history(self):
        window = self.controller.window
        self.assertIsInstance(window.album.title, PixelIconLabel)
        self.assertIsInstance(window.album.counter, PixelIconLabel)
        self.assertEqual(window.album.title.icon_name, "medal")
        self.assertEqual(window.album.counter.icon_name, "album")
        window.open_day(self.yesterday)
        window.set_keyboard_layout("60")
        self.controller.milestone_action.setChecked(False)
        window.hide()
        self.tap()
        self.controller.restore_window()
        window.tabs.setCurrentIndex(2)
        self.assertEqual(window.tabs.tabText(2), "成就纪念册")
        self.assertIn("1 / 12", window.album.counter.text())
        for index in (0, 1):
            button = window.album.buttons[index]
            self.assertTrue(all(not img.isNull() for img in button.images.values()))
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Return)
            APPLICATION.processEvents()
            detail = window.album.detail
            self.assertIsNotNone(detail)
            close = detail.findChild(QToolButton)
            self.assertIsNotNone(close)
            self.assertEqual(close.icon().cacheKey(), pixel_icon("close").cacheKey())
            self.assertTrue(close.accessibleName())
            expected = self.controller.model.album.unlocks["first_press"].display() if index == 0 else "尚未达成"
            self.assertEqual(detail.time.text(), expected)
            QTest.keyClick(detail, Qt.Key.Key_Escape)
            APPLICATION.processEvents()
            self.assertIsNone(window.album.detail)
            self.assertIs(window.focusWidget(), button)
        window.album.next_page.click()
        self.assertEqual(window.album.title.text(), "键盘边的日子")
        self.assertFalse(window.album.next_page.isEnabled())
        self.assertEqual([b.isVisible() for b in window.album.buttons], [False] * 6 + [True] * 6)
        for button in window.album.buttons[6:]:
            self.assertTrue(all(not img.isNull() for img in button.images.values()))
            QTest.keyClick(button, Qt.Key.Key_Return)
            self.assertEqual(window.album.detail.time.text(), "尚未达成")
            QTest.keyClick(window.album.detail, Qt.Key.Key_Escape)
            APPLICATION.processEvents()
            self.assertIs(window.focusWidget(), button)
        window.album.previous.click()
        self.assertFalse(window.album.previous.isEnabled())
        self.assertEqual(window.tabs.currentIndex(), 2)
        window.tabs.setCurrentIndex(0)
        self.assertEqual(window.anchor, self.yesterday)
        self.assertEqual(window.keyboard_layout.layout_id, "60")

    def test_import_replaces_lower_values_refreshes_both_tabs_and_rebases_milestone(self):
        original = {
            (self.today.isoformat(), "1e"): 7000, (self.today.isoformat(), "30"): 12,
            (self.yesterday.isoformat(), "1e"): 88,
        }
        self.database.save(original)
        self.controller.model.counts.update(original)
        self.controller.milestones.reset(self.today, 7012, handled=7000)
        self.controller._save_milestone_preferences()
        backup = self.incoming({(self.today.isoformat(), "1e"): 999})
        window = self.controller.window
        window.set_keyboard_layout("60")
        window.tabs.setCurrentIndex(1)
        self.controller.pet._pending_celebration = (7000, float("inf"))
        self.controller.start_import(backup, self.today, self.today)
        self.assertIn("暂停", window.status_label.text())
        self.controller._poll_transfer(wait=True)
        self.assertEqual(window.trends.cards[0].value.text(), "999")
        self.assertEqual(self.database.load(), {
            (self.today.isoformat(), "1e"): 999, (self.yesterday.isoformat(), "1e"): 88,
        })
        self.assertEqual(self.controller.milestones.handled, 0)
        self.assertEqual(self.controller.settings.value("milestones/last_threshold", type=int), 0)
        self.assertIsNone(self.controller.milestones.pending)
        self.assertIsNone(self.controller.pet._pending_celebration)
        self.assertEqual(window.keyboard_layout.layout_id, "60")
        window.tabs.setCurrentIndex(0)
        self.assertEqual(window.total_label.text(), "999")
        before = read_backup(self.controller._transfer_path)
        self.assertEqual(before.counts, {
            (self.today.isoformat(), "1e"): 7000, (self.today.isoformat(), "30"): 12,
        })
        self.tap()
        self.assertEqual(self.controller.milestones.pending, 1000)
        self.assertTrue(self.controller.persistence.flush())
        restarted = Controller(APPLICATION, self.database, FakeListener)
        try:
            self.assertEqual(restarted.model.counts[(self.today.isoformat(), "1e")], 1000)
            self.assertEqual(restarted.milestones.handled, 1000)
        finally:
            restarted.dispose()
            restarted.window.deleteLater()
            restarted.menu.deleteLater()
            restarted.deleteLater()

    def test_import_empty_subrange_preserves_other_days_and_today_milestone(self):
        oldest = self.today - timedelta(days=2)
        counts = {
            (oldest.isoformat(), "1e"): 4,
            (self.yesterday.isoformat(), "1e"): 100,
            (self.today.isoformat(), "1e"): 3000,
        }
        self.database.save(counts)
        self.controller.model.counts.update(counts)
        self.controller.milestones.reset(self.today, 3000, handled=4000)
        backup = self.incoming({}, oldest, self.today)
        self.controller.start_import(backup, self.yesterday, self.yesterday)
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.database.load(), {
            (oldest.isoformat(), "1e"): 4, (self.today.isoformat(), "1e"): 3000,
        })
        self.assertEqual(self.controller.milestones.handled, 4000)
        self.assertEqual(self.controller.model.trends(self.today).recent_days[-2].count, None)

    def test_import_pauses_counts_but_tracks_held_keys_and_releases(self):
        self.controller._key(PhysicalEvent(1, "1e", True))
        backup = self.incoming({(self.today.isoformat(), "1e"): 50})
        self.controller.start_import(backup, self.today, self.today)
        with patch.object(self.controller.pet, "on_key_press") as feedback, \
                patch.object(self.controller.pet, "celebrate") as celebrate:
            self.tap("30")
            self.controller._key(PhysicalEvent(1, "2e", True))
            self.controller._key(PhysicalEvent(1, "1e", True))
            feedback.assert_not_called()
            celebrate.assert_not_called()
        self.assertEqual(self.controller.model.counts, {(self.today.isoformat(), "1e"): 1})
        self.controller._poll_transfer(wait=True)
        self.controller._key(PhysicalEvent(1, "1e", True))
        self.controller._key(PhysicalEvent(1, "2e", True))
        self.assertEqual(self.controller.model.counts, {(self.today.isoformat(), "1e"): 50})
        self.controller._key(PhysicalEvent(1, "1e", False))
        self.tap()
        self.assertEqual(self.controller.model.counts[(self.today.isoformat(), "1e")], 51)

    def test_import_failure_resumes_counting_without_overwriting_memory(self):
        self.tap()
        backup = self.incoming({})
        with self.assertLogs("qiaoqiao", level="ERROR"), \
                patch("qiaoqiao.storage.write_backup", side_effect=OSError("cannot back up")):
            self.controller.start_import(backup, self.today, self.today)
            self.controller._poll_transfer(wait=True)
        self.errors.assert_called_once()
        self.assertEqual(self.controller.window.status_label.text(), "正在统计")
        self.assertTrue(self.controller.import_action.isEnabled())
        self.tap()
        self.assertTrue(self.controller.persistence.flush())
        self.assertEqual(self.database.load(), {(self.today.isoformat(), "1e"): 2})

    def test_committed_import_is_reconciled_on_system_exit_before_poll(self):
        self.tap()
        original_award = self.controller.model.album.unlocks["first_press"]
        backup = self.incoming({(self.today.isoformat(), "30"): 50})
        self.controller.start_import(backup, self.today, self.today)
        self.controller.persistence.import_future.result(timeout=3)
        self.assertIn((self.today.isoformat(), "1e"), self.controller.model.counts)
        with patch.object(APPLICATION, "quit"):
            self.assertTrue(self.controller.request_exit(system=True))
        self.assertEqual(self.database.load(), {(self.today.isoformat(), "30"): 50})
        restored = self.database.load_model().album
        self.assertEqual(restored.unlocks["first_press"], original_award)
        self.assertEqual(restored.key_totals, {"30": 50})
        self.assertTrue(self.controller.closed)

    def test_busy_import_prevents_second_operation_and_normal_exit(self):
        backup = self.incoming({})
        self.controller.start_import(backup, self.today, self.today)
        self.assertFalse(self.controller.import_action.isEnabled())
        self.assertFalse(self.controller.exit_action.isEnabled())
        with self.assertRaises(RuntimeError):
            self.controller.start_import(backup, self.today, self.today)
        self.assertFalse(self.controller.request_exit())
        self.controller._poll_transfer(wait=True)
        self.assertTrue(self.controller.exit_action.isEnabled())

    def test_read_failure_does_not_pause_or_write_counts(self):
        self.tap()
        path = self.directory / "broken.qiaoqiao.json"
        path.write_text("{}", encoding="utf-8")
        self.controller._read_import(path)
        with self.assertLogs("qiaoqiao", level="ERROR"):
            self.controller._poll_transfer(wait=True)
        self.errors.assert_called_once()
        self.assertIsNone(self.controller._data_dialog)
        self.assertEqual(self.controller.model.counts, {(self.today.isoformat(), "1e"): 1})
        self.assertFalse((self.directory / "backups").exists())

    def test_read_preview_cancel_keeps_capture_and_data_untouched(self):
        backup = self.incoming({(self.today.isoformat(), "1e"): 50})
        self.controller._data_flow = True
        self.controller._read_import(self.directory / "incoming.qiaoqiao.json")
        self.controller._poll_transfer(wait=True)
        dialog = self.controller._data_dialog
        self.assertIsInstance(dialog, BackupDialog)
        self.assertEqual(dialog.backup, backup)
        self.tap()
        QTest.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)
        APPLICATION.processEvents()
        self.assertFalse(self.controller._data_flow)
        self.assertEqual(self.controller.model.counts, {(self.today.isoformat(), "1e"): 1})
        self.assertEqual(self.database.load(), {})

    def test_menu_and_export_dialog_flow(self):
        self.tap()
        self.assertIn(self.controller.export_action, self.controller.tray_data_menu.actions())
        self.assertIn(self.controller.import_action, self.controller.window.data_menu.actions())
        with patch("qiaoqiao.app.QFileDialog", TestFileDialog):
            self.controller.export_action.trigger()
            dialog = self.controller._data_dialog
            self.assertIsInstance(dialog, BackupDialog)
            QTest.mouseClick(dialog.submit_button, Qt.MouseButton.LeftButton)
            APPLICATION.processEvents()
            file_dialog = self.controller._data_dialog
            self.assertIsInstance(file_dialog, QFileDialog)
            path = self.directory / "flow.qiaoqiao.json"
            file_dialog.setDirectory(str(self.directory))
            name_edit = file_dialog.findChild(QLineEdit, "fileNameEdit")
            name_edit.selectAll()
            QTest.keyClicks(name_edit, path.name)
            self.assertEqual(Path(file_dialog.selectedFiles()[0]), path)
            file_dialog.accept()
            APPLICATION.processEvents()
        self.controller._poll_transfer(wait=True)
        self.assertEqual(read_backup(path).counts[(self.today.isoformat(), "1e")], 1)

    def test_tray_actions_use_semantic_pixel_icons_and_keep_text(self):
        actions = (
            (self.controller.open_action, "打开主界面", "home"),
            (self.controller.pet_action, "显示宠物", "pet"),
            (self.controller.topmost_action, "宠物顶置", "topmost"),
            (self.controller.milestone_action, "千次里程碑提醒", "milestone"),
            (self.controller.achievement_action, "成就提醒", "notice"),
            (self.controller.export_action, "导出数据…", "export"),
            (self.controller.import_action, "导入数据…", "import"),
            (self.controller.exit_action, "退出程序", "exit"),
        )
        for action, label, icon_name in actions:
            with self.subTest(action=label):
                self.assertEqual(action.text(), label)
                self.assertEqual(action.icon().cacheKey(), pixel_icon(icon_name).cacheKey())
        self.assertEqual(self.controller.tray_data_menu.icon().cacheKey(), pixel_icon("data").cacheKey())

    def test_import_file_picker_preview_and_confirmation_flow(self):
        self.incoming({(self.today.isoformat(), "1e"): 50})
        with patch("qiaoqiao.app.QFileDialog", TestFileDialog):
            self.controller.import_action.trigger()
            file_dialog = self.controller._data_dialog
            file_dialog.selectFile(str(self.directory / "incoming.qiaoqiao.json"))
            file_dialog.accept()
            APPLICATION.processEvents()
        self.controller._poll_transfer(wait=True)
        dialog = self.controller._data_dialog
        self.assertFalse(dialog.submit_button.isEnabled())
        QTest.mouseClick(dialog.confirm, Qt.MouseButton.LeftButton)
        QTest.mouseClick(dialog.submit_button, Qt.MouseButton.LeftButton)
        APPLICATION.processEvents()
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.database.load(), {(self.today.isoformat(), "1e"): 50})

    def test_post_commit_preference_error_never_restores_old_totals(self):
        self.tap()
        backup = self.incoming({(self.today.isoformat(), "1e"): 50})
        self.controller.window.tabs.setCurrentIndex(1)
        self.controller.start_import(backup, self.today, self.today)
        with self.assertLogs("qiaoqiao", level="ERROR"), \
                patch.object(self.controller, "_save_milestone_preferences", side_effect=OSError("preferences")):
            self.controller._poll_transfer(wait=True)
        self.assertIn("统计已导入", self.errors.call_args.args[1])
        self.assertEqual(self.controller.window.trends.cards[0].value.text(), "50")
        self.assertTrue(self.controller.persistence.flush())
        self.assertEqual(self.database.load(), {(self.today.isoformat(), "1e"): 50})

    def test_automatic_backup_can_restore_the_replaced_interval(self):
        self.tap()
        self.tap("30")
        original = dict(self.controller.model.counts)
        slots = dict(self.controller.model.intraday)
        self.controller.start_import(self.incoming({}), self.today, self.today)
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.database.load(), {})
        self.assertEqual(self.database.load_model().intraday, {})
        self.assertEqual(self.controller.model.intraday, {})
        before = read_backup(self.controller._transfer_path)
        self.assertEqual(before.intraday, slots)
        self.controller.start_import(before, self.today, self.today)
        self.controller._poll_transfer(wait=True)
        self.assertEqual(self.database.load(), original)
        self.assertEqual(self.controller.model.counts, original)
        self.assertEqual(self.database.load_model().intraday, slots)
        self.assertEqual(self.controller.model.intraday, slots)
        self.assertEqual(len(list((self.directory / "backups").glob("*.qiaoqiao.json"))), 2)

    def test_import_crossing_midnight_resumes_with_the_new_day_baseline(self):
        self.tap()
        backup = self.incoming({(self.today.isoformat(), "1e"): 5000})
        self.controller.start_import(backup, self.today, self.today)
        tomorrow = self.today + timedelta(days=1)
        with patch("qiaoqiao.app.datetime") as clock:
            clock.now.return_value = datetime.combine(tomorrow, datetime.min.time())
            self.tap("30")
            self.controller.tick()
            self.controller._poll_transfer(wait=True)
            self.tap()
        self.assertEqual(self.controller.milestones.day, tomorrow)
        self.assertEqual(self.controller.milestones.total, 1)
        self.assertIsNone(self.controller.milestones.pending)
        self.assertEqual(self.controller.model.counts, {
            (self.today.isoformat(), "1e"): 5000, (tomorrow.isoformat(), "1e"): 1,
        })


class BackupDialogTests(unittest.TestCase):
    def setUp(self):
        self.dialogs = []

    def tearDown(self):
        for dialog in self.dialogs:
            dialog.close()
            dialog.deleteLater()
        APPLICATION.processEvents()

    def dialog(self, counts, backup=None):
        dialog = BackupDialog(counts, backup)
        self.dialogs.append(dialog)
        dialog.show()
        APPLICATION.processEvents()
        return dialog

    def test_month_export_caps_today_and_completed_month_includes_last_day(self):
        dialog = self.dialog({})
        today = date.today()
        self.assertEqual(dialog.selected_range(), (today.replace(day=1), today))
        QTest.keyClick(dialog.month_edit, Qt.Key.Key_Home)
        dialog.month_edit.setDate(QDate(2024, 2, 10))
        self.assertEqual(dialog.selected_range(), (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertIn("清空", dialog.warning_label.text())
        self.assertFalse(dialog.mode_buttons["all"].isEnabled())

    def test_backup_controls_and_sections_have_semantic_pixel_icons(self):
        export = self.dialog({(date.today().isoformat(), "1e"): 100})
        self.assertEqual(export.month_label.icon_name, "month")
        self.assertEqual(export.start_label.icon_name, "calendar")
        self.assertEqual(export.end_label.icon_name, "calendar")
        self.assertEqual(export.summary_label.icon_name, "data")
        self.assertEqual(export.warning_label.icon_name, "warning")
        self.assertFalse(export.warning_label.text())
        empty = export.warning_label.grab().toImage()
        self.assertTrue(all(empty.pixel(x, y) == empty.pixel(0, 0)
                            for y in range(empty.height()) for x in range(empty.width())))
        self.assertEqual(export.cancel_button.icon().cacheKey(), pixel_icon("close").cacheKey())
        self.assertEqual(export.submit_button.icon().cacheKey(), pixel_icon("export").cacheKey())
        self.assertEqual(export.submit_button.accessibleName(), "选择保存位置")

        backup = Backup(date(2024, 2, 1), date(2024, 2, 29), {}, "0.2.2",
                        "2024-03-01T10:00:00+08:00")
        imported = self.dialog({}, backup)
        self.assertEqual(imported.submit_button.icon().cacheKey(), pixel_icon("import").cacheKey())
        self.assertEqual(imported.warning_label.icon_name, "warning")
        self.assertTrue(imported.confirm.accessibleName().startswith("确认覆盖所选日期"))

    def test_all_records_uses_observed_extent_and_custom_dates_are_validated(self):
        dialog = self.dialog({("2024-01-02", "1e"): 1, ("2024-02-04", "30"): 2})
        QTest.mouseClick(dialog.mode_buttons["all"], Qt.MouseButton.LeftButton)
        self.assertEqual(dialog.selected_range(), (date(2024, 1, 2), date(2024, 2, 4)))
        QTest.mouseClick(dialog.mode_buttons["custom"], Qt.MouseButton.LeftButton)
        dialog.start_edit.setDate(QDate(2024, 3, 1))
        self.assertFalse(dialog.submit_button.isEnabled())
        self.assertIn("起始日期", dialog.warning_label.text())

    def test_import_subset_cannot_exceed_file_and_requires_fresh_confirmation(self):
        backup = Backup(date(2024, 2, 1), date(2024, 2, 29), {}, "0.2.2", "2024-03-01T10:00:00+08:00")
        dialog = self.dialog({("2024-02-09", "1e"): 100}, backup)
        self.assertFalse(dialog.submit_button.isEnabled())
        self.assertIn("清空", dialog.warning_label.text())
        QTest.mouseClick(dialog.confirm, Qt.MouseButton.LeftButton)
        self.assertTrue(dialog.submit_button.isEnabled())
        dialog.start_edit.setDate(QDate(2024, 2, 9))
        self.assertFalse(dialog.confirm.isChecked())
        dialog.start_edit.setDate(QDate(2024, 1, 1))
        dialog.end_edit.setDate(QDate(2024, 3, 1))
        self.assertEqual(dialog.selected_range(), (backup.start, backup.end))
        self.assertIn("100", dialog.summary_label.text())

    def test_future_statistics_require_a_partial_import_until_local_date_catches_up(self):
        today = date.today()
        tomorrow = today + timedelta(days=1)
        counts = {(d.isoformat(), "1e"): 5 for d in (today, tomorrow)}
        album = Album.rebuild(counts).snapshot()
        backup = Backup(today, tomorrow, counts, "0.4.3", "2026-03-01T10:00:00+08:00", album)
        dialog = self.dialog({}, backup)
        self.assertEqual(dialog.selected_range(), (today, today))
        self.assertEqual(dialog.mode, "custom")
        self.assertFalse(dialog.mode_buttons["all"].isEnabled())
        self.assertIn("核对两台设备的日期", dialog.warning_label.text())
        with self.assertRaisesRegex(ValueError, "全部位于未来"):
            BackupDialog({}, Backup(tomorrow, tomorrow, {}, "0.4.3", backup.exported_at, album))


if __name__ == "__main__":
    unittest.main()
