"""Compact keyboard-first Qt Widgets interface."""

import math
from datetime import date, datetime
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QPoint, QDate, QEvent, QEasingCurve, QPropertyAnimation, QRect, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QFontMetricsF, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFormLayout, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QMainWindow, QMenu, QScrollArea, QSizePolicy, QStyle, QTabBar, QTabWidget, QToolTip, QVBoxLayout,
    QWidget,
)

from .achievements import Badge
from .album_view import AchievementNotice, AlbumPage
from .backup import MIN_DAY, Backup, select_counts
from .core import Counts, CounterModel, date_range, half_hour, move_date
from .keys import key_name
from .layouts import DEFAULT_LAYOUT, LAYOUTS, LAYOUT_BY_ID
from .trends import IntradayBarChart, TrendPage
from .theme import (
    BACKGROUND, BOARD, BORDER, GRID, KEY_DISABLED, KEY_IDLE, KEY_MUTED, MINT, MUTED,
    PINK, SHADOW, STYLE, HeatLegend, HoverInfoPopup, NightBackdrop, PixelButton, PixelDateEdit,
    PixelIconLabel, PixelStatusLabel, PixelToolButton, PixelTotalLabel, blend, configure_calendar, draw_icon,
    heat_color, key_ink, palette,
    pixel_icon, pixel_shape, set_state,
)

SHORT_ARROW_LABELS = {"e0_48": "\u2191", "e0_50": "\u2193"}


def application_icon() -> QIcon:
    # PyInstaller preserves this relative layout inside the bundled data directory.
    return QIcon(str(Path(__file__).resolve().parents[1] / "assets" / "qiaoqiao.ico"))


class BackupDialog(QDialog):
    """Date selection and an explicit destructive-import preview; no storage I/O."""

    def __init__(self, counts: Counts, backup: Backup | None = None, parent=None, *, badge_count: int = 0):
        super().__init__(parent)
        self.counts = dict(counts)
        self.backup = backup
        self.badge_count = badge_count
        self.today = date.today()
        self.setWindowTitle("导入数据" if backup else "导出数据")
        self.setWindowIcon(application_icon())
        self.setPalette(palette())
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(530)
        self.resize(580, 440)
        full_file = backup is not None and backup.achievements is not None
        self.future_range = bool(backup and backup.end and backup.end > self.today)
        self.mode = "month"
        if backup:
            self.mode = "all" if full_file and not self.future_range else "custom"
        self.available_days = sorted({day for day, _ in counts})
        lower = (backup.start or self.today) if backup else MIN_DAY
        upper = min(backup.end, self.today) if backup and backup.end else self.today
        if lower > upper:
            raise ValueError("备份日期全部位于未来，当前无法导入。")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        self.mode_buttons = {}
        if backup is None or full_file:
            modes = QHBoxLayout()
            group = QButtonGroup(self)
            options = (("all", "完整恢复"), ("custom", "仅导入日期范围")) if backup else (
                ("month", "按月"), ("custom", "自定义"), ("all", "完整换机备份"))
            for key, label in options:
                button = PixelButton(label)
                button.setIcon(pixel_icon("calendar" if key == "custom" else key))
                button.setAccessibleName(label)
                button.setCheckable(True)
                button.setChecked(key == self.mode)
                if key == "all":
                    button.setEnabled(bool(backup or counts or badge_count) and not self.future_range)
                elif full_file and key == "custom":
                    button.setEnabled(backup.start is not None)
                button.clicked.connect(lambda checked=False, value=key: self._set_mode(value))
                group.addButton(button)
                modes.addWidget(button)
                self.mode_buttons[key] = button
            layout.addLayout(modes)
        if backup:
            file_span = f"{backup.start} 至 {backup.end}" if backup.start else "无统计范围"
            label = PixelIconLabel(
                f"{'完整换机备份' if full_file else '日期范围备份'}    文件范围：{file_span}\n"
                f"来源版本：{backup.app_version}    导出时间：{backup.exported_at}", "data"
            )
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setObjectName("muted")
            layout.addWidget(label)
        form = QFormLayout()
        form.setSpacing(10)
        self.month_edit = self._date_control(self.today, MIN_DAY, self.today, "导出月份")
        self.month_edit.setDisplayFormat("yyyy 年 MM 月")
        self.month_label = PixelIconLabel("月份", "month")
        form.addRow(self.month_label, self.month_edit)
        self.month_label.setVisible(backup is None)
        self.month_edit.setVisible(backup is None)
        self.start_edit = self._date_control(lower if backup else self.today.replace(day=1),
                                             lower, upper, "起始日期")
        self.end_edit = self._date_control(upper, lower, upper, "结束日期")
        self.start_label = PixelIconLabel("起始日期（含）", "calendar")
        self.end_label = PixelIconLabel("结束日期（含）", "calendar")
        form.addRow(self.start_label, self.start_edit)
        form.addRow(self.end_label, self.end_edit)
        self.date_form = form
        layout.addLayout(form)
        self.summary_label = PixelIconLabel("", "data")
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextFormat(Qt.TextFormat.PlainText)
        self.summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.summary_label)
        self.warning_label = PixelIconLabel("", "warning")
        self.warning_label.setWordWrap(True)
        self.warning_label.setObjectName("muted")
        layout.addWidget(self.warning_label)
        self.confirm = QCheckBox("确认覆盖所选日期；文件中没有的日期和按键也将清除")
        self.confirm.setVisible(backup is not None)
        layout.addWidget(self.confirm)
        layout.addStretch()
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel_button = PixelButton("取消")
        self.cancel_button.setIcon(pixel_icon("close"))
        self.cancel_button.setAccessibleName("取消")
        self.cancel_button.setDefault(True)
        self.cancel_button.clicked.connect(self.reject)
        self.submit_button = PixelButton("覆盖导入" if backup else "选择保存位置")
        self.submit_button.setIcon(pixel_icon("import" if backup else "export"))
        self.submit_button.setAccessibleName(self.submit_button.text())
        self.submit_button.setAutoDefault(False)
        self.submit_button.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.submit_button)
        layout.addLayout(buttons)
        self.month_edit.dateChanged.connect(self._update_range)
        self.start_edit.dateChanged.connect(self._update_summary)
        self.end_edit.dateChanged.connect(self._update_summary)
        self.confirm.toggled.connect(self._update_submit)
        self._update_range()

    def _date_control(self, value: date, lower: date, upper: date, name: str) -> PixelDateEdit:
        control = PixelDateEdit(QDate(value.year, value.month, value.day))
        control.setDateRange(QDate(lower.year, lower.month, lower.day), QDate(upper.year, upper.month, upper.day))
        control.setDisplayFormat("yyyy / MM / dd")
        control.setCalendarPopup(True)
        configure_calendar(control.calendarWidget())
        control.setAccessibleName(name)
        control.setMinimumHeight(38)
        return control

    def selected_range(self) -> tuple[date | None, date | None]:
        if self.mode == "all":
            if self.backup:
                return self.backup.start, self.backup.end
            if self.available_days:
                return date.fromisoformat(self.available_days[0]), date.fromisoformat(self.available_days[-1])
            return None, None
        return self.start_edit.date().toPython(), self.end_edit.date().toPython()

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self._update_range()

    def _update_range(self, *_args) -> None:
        for control in (self.start_edit, self.end_edit):
            self.date_form.setRowVisible(control, self.mode != "all")
        self.month_edit.setEnabled(self.mode == "month")
        self.start_edit.setEnabled(self.mode == "custom")
        self.end_edit.setEnabled(self.mode == "custom")
        if self.mode == "month":
            start, end = date_range("month", self.month_edit.date().toPython())
            end = min(end, self.today)
        elif self.mode == "all" and self.selected_range()[0] is not None:
            start, end = self.selected_range()
        else:
            self._update_summary()
            return
        self.start_edit.setDate(QDate(start.year, start.month, start.day))
        self.end_edit.setDate(QDate(end.year, end.month, end.day))
        self._update_summary()

    @staticmethod
    def _summary(counts: Counts) -> str:
        return f"{len({day for day, _ in counts}):,} 个有记录日期，{len(counts):,} 条记录，{sum(counts.values()):,} 次敲击"

    def _update_summary(self, *_args) -> None:
        self.confirm.setChecked(False)
        start, end = self.selected_range()
        valid = start is None or start <= end
        span = f"{start} 至 {end}" if start else "无统计范围"
        if not valid:
            warning = "起始日期不能晚于结束日期。"
            self.summary_label.setText("")
        elif self.backup is not None:
            incoming = self.backup.select(start, end)
            current = select_counts(self.counts, start, end) if start else {}
            self.confirm.setText("确认合并徽章，保留本机统计" if not start else
                                 "确认覆盖所选日期；文件中没有的日期和按键也将清除")
            self.confirm.setAccessibleName(self.confirm.text())
            self.summary_label.setText(
                f"覆盖范围：{span}\n"
                f"导入记录：{self._summary(incoming)}\n"
                f"本机记录（预览时）：{self._summary(current)}"
            )
            if start:
                warning = ("所选范围将完整替换，缺失的日期、按键和分时统计会被清除。" if incoming else
                           "所选范围没有导入记录，将清空该范围的本机数据。")
                warning += "\n范围外数据保留。覆盖前将自动备份；执行期间暂停计数。"
            else:
                warning = "此文件只恢复徽章，本机统计将保留。"
            if self.backup.achievements is not None:
                n = len(self.backup.achievements["unlocks"])
                self.summary_label.setText(self.summary_label.text() + f"\n文件徽章：{n} 枚，本机：{self.badge_count} 枚")
                if self.future_range:
                    warning += "\n文件含未来日期。请核对两台设备的日期后再完整恢复。"
            if self.mode == "all":
                warning += "\n合并纪念册并接续进度。"
            else:
                warning += "\n仅恢复区间统计，保留本机徽章并更新进度。"
        else:
            selected = self.counts if self.mode == "all" else select_counts(self.counts, start, end)
            self.summary_label.setText(
                f"导出范围：{span}\n{self._summary(selected)}"
            )
            if self.mode == "all":
                warning = f"包含 {self.badge_count} 枚已获徽章、达成时间和当前进度。"
                if not selected:
                    warning += "此文件仅含纪念册，导入时保留目标设备的统计。"
            else:
                warning = "所选范围暂无记录；此文件用于导入时会清空对应日期的数据。" if not selected else ""
        self.warning_label.setText(warning)
        set_state(self.warning_label, "error" if not valid or self.backup else "muted")
        self._update_submit()

    def _update_submit(self, *_args) -> None:
        start, end = self.selected_range()
        self.submit_button.setEnabled((start is None or start <= end)
                                      and (self.backup is None or self.confirm.isChecked()))

    def accept(self) -> None:
        if self.submit_button.isEnabled():
            super().accept()


class KeyboardWidget(QWidget):
    hover_tip = Signal(str, object)
    hover_tip_hidden = Signal()
    # Limit the retained 32-bit image to 32 MiB, even for large scrollable layouts.
    MAX_CACHE_PIXELS = 8 * 1024 * 1024

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.keyboard_layout = DEFAULT_LAYOUT
        self.counts = {}
        self.pressed = set()
        self.hovered = None
        self._flashes: dict[str, float] = {}
        self._feedback_timer = QTimer(self)
        self._feedback_timer.setInterval(33)
        self._feedback_timer.timeout.connect(self._advance_feedback)
        self._arrow_icons = {
            key: self.style().standardIcon(icon) for key, icon in (
                ("e0_48", QStyle.StandardPixmap.SP_ArrowUp),
                ("e0_50", QStyle.StandardPixmap.SP_ArrowDown),
                ("e0_4b", QStyle.StandardPixmap.SP_ArrowLeft),
                ("e0_4d", QStyle.StandardPixmap.SP_ArrowRight),
            )
        }
        self.set_keyboard_layout(DEFAULT_LAYOUT)

    def sizeHint(self):
        return QSize(math.ceil(self.keyboard_layout.width * 50 + 32), 365)

    def set_keyboard_layout(self, layout):
        self.keyboard_layout = layout
        self._base_pixmap = QPixmap()
        self.hovered = None
        self._flashes = {key: until for key, until in self._flashes.items() if key in layout.key_ids}
        self.setAccessibleName(f"{layout.name}键盘统计图")
        self._update_minimum_size()
        self.hover_tip_hidden.emit()
        self.updateGeometry()
        self.update()

    def key_rects(self) -> list[tuple[object, QRectF]]:
        width, height = self.keyboard_layout.width, self.keyboard_layout.height
        unit = min((self.width() - 32) / width, (self.height() - 32) / height)
        left, top = (self.width() - width * unit) / 2, (self.height() - height * unit) / 2
        return [
            (key, QRectF(left + key.x * unit + 2, top + key.y * unit + 2,
                         key.width * unit - 7, key.height * unit - 7))
            for key in self.keyboard_layout.keys
        ]

    def _update_minimum_size(self):
        metrics = QFontMetricsF(QFont("Consolas", 7, QFont.Weight.DemiBold))
        label_metrics = QFontMetricsF(QFont("Consolas", 7))
        # Leave vertical room for two readable text lines and a hard shadow.
        unit = max(46, math.ceil(metrics.height() + label_metrics.height() + 18))
        for key in self.keyboard_layout.keys:
            if key.key_id is None:
                continue
            content_width = metrics.horizontalAdvance(f"{self.counts.get(key.key_id, 0):,}") + 21
            if key.height < 1:
                content_width += metrics.horizontalAdvance(SHORT_ARROW_LABELS[key.key_id]) + 10
                unit = max(unit, (metrics.height() + 15) / key.height)
            content_width = max(content_width, label_metrics.horizontalAdvance(key.label) + 21)
            unit = max(unit, content_width / key.width)
        # Both dimensions grow together, including for half-height laptop arrows.
        self.setMinimumSize(
            max(600, math.ceil(unit * self.keyboard_layout.width + 32)),
            max(300, math.ceil(unit * self.keyboard_layout.height + 32)),
        )

    def set_counts(self, counts, pressed):
        if self.counts != counts or self.pressed != pressed:
            visible_changed = any(self.counts.get(key, 0) != counts.get(key, 0)
                                  for key in self.keyboard_layout.key_ids)
            self.counts = dict(counts)
            self.pressed = set(pressed)
            if visible_changed:
                self._base_pixmap = QPixmap()
                self._update_minimum_size()
            self.update()

    def heat_maximum(self):
        return max((self.counts.get(key_id, 0) for key_id in self.keyboard_layout.key_ids), default=0)

    def flash_key(self, key_id: str) -> None:
        if not self.isVisible() or key_id not in self.keyboard_layout.key_ids:
            return
        # Only keep an expiring visual state per key, never an input event log.
        # A bounded timer coalesces quick taps; counting/saving stays at its
        # existing cadence and hidden windows do not animate.
        self._flashes[key_id] = monotonic() + .18
        if not self._feedback_timer.isActive():
            self._feedback_timer.start()

    def _advance_feedback(self) -> None:
        now = monotonic()
        self._flashes = {key: until for key, until in self._flashes.items() if until > now}
        self.update()
        if not self._flashes:
            self._feedback_timer.stop()

    def hideEvent(self, event):
        self._feedback_timer.stop()
        self._flashes.clear()
        self.hovered = None
        self.hover_tip_hidden.emit()
        super().hideEvent(event)

    def paintEvent(self, event):
        dpr = self.devicePixelRatioF()
        size = self.size() * dpr
        if self._base_pixmap.size() != size or self._base_pixmap.devicePixelRatioF() != dpr:
            fits = size.width() * size.height() <= self.MAX_CACHE_PIXELS
            self._base_pixmap = QPixmap(size) if fits else QPixmap()
            if not self._base_pixmap.isNull():
                self._base_pixmap.setDevicePixelRatio(dpr)
                base = QPainter(self._base_pixmap)
                self._paint_base(base, self.rect())
                base.end()

        painter = QPainter(self)
        if self._base_pixmap.isNull():
            self._paint_base(painter, event.rect().intersected(self.rect()))
        else:
            painter.drawPixmap(0, 0, self._base_pixmap)
        if self.pressed or self._flashes or self.hovered is not None:
            self._paint_keys(painter, feedback=True)
        painter.end()

    def _paint_base(self, painter: QPainter, visible: QRect) -> None:
        painter.fillRect(self.rect(), QColor(BACKGROUND))
        board = QRectF(self.rect()).adjusted(0, 0, -1, -1)
        pixel_shape(painter, board, "#43364E", 6)
        pixel_shape(painter, board.adjusted(1, 1, -1, -1), BOARD, 5)
        # Clip the static grid to the damaged area, especially on wide,
        # horizontally scrolled keyboards containing unusually large counts.
        for x in range(max(16, visible.left() // 16 * 16), min(self.width() - 8, visible.right()) + 1, 16):
            for y in range(max(16, visible.top() // 16 * 16), min(self.height() - 8, visible.bottom()) + 1, 16):
                painter.fillRect(QRectF(x, y, 1, 1), QColor(GRID))
        for x, y in ((5, 5), (self.width() - 10, 5), (5, self.height() - 9),
                     (self.width() - 10, self.height() - 9)):
            painter.fillRect(QRectF(x, y, 5, 2), QColor("#A36B94"))
            painter.fillRect(QRectF(x, y, 2, 5), QColor("#A36B94"))
        self._paint_keys(painter, feedback=False)

    def _paint_keys(self, painter: QPainter, *, feedback: bool) -> None:
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        maximum = self.heat_maximum()
        for key, rect in self.key_rects():
            pressed = feedback and (key.key_id in self.pressed or key.key_id in self._flashes)
            hovered = feedback and key.key_id is not None and key.key_id == self.hovered
            if feedback and not (pressed or hovered):
                continue
            count = self.counts.get(key.key_id, 0)
            if key.key_id is None:
                fill = QColor(KEY_DISABLED)
            elif count and maximum:
                ratio = math.log1p(count) / math.log1p(maximum)
                fill = heat_color(ratio)
            else:
                fill = QColor(KEY_IDLE)
            # The outline and face displacement fit within the key's reserved
            # gap, including the two half-height laptop arrows.
            pixel_shape(painter, rect.translated(0, 3), SHADOW, 3)
            edge = MINT if pressed else PINK if hovered else (
                blend(fill, "#FFFFFF", .19) if count else BORDER
            )
            pixel_shape(painter, rect, edge, 3)
            face = rect.adjusted(2, 2, -2, -4)
            if pressed:
                face.translate(0, 2)
            pixel_shape(painter, face, fill, 2)
            painter.fillRect(QRectF(face.x() + 3, face.y() + 1, face.width() - 6, 1),
                             blend(fill, "#FFFFFF", .16))
            ink = key_ink(fill) if count else QColor(KEY_MUTED)
            painter.setPen(ink)
            if key.key_id is None:
                painter.setPen(QColor(MUTED))
                painter.setFont(QFont("Consolas", 9))
                painter.drawText(face, Qt.AlignmentFlag.AlignCenter, key.label)
                continue
            if key.height < 1:
                # Short laptop arrows keep the label and exact count on one line.
                painter.setFont(QFont("Consolas", 7, QFont.Weight.DemiBold))
                text_rect = face.adjusted(4, 0, -4, 0)
                painter.drawText(
                    text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    SHORT_ARROW_LABELS[key.key_id],
                )
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{count:,}")
                continue
            label_font = QFont("Consolas", 8 if len(key.label) > 5 else 9)
            painter.setFont(label_font)
            label_rect = QRectF(face.x() + 4, face.y() + 2, face.width() - 8, 17)
            while painter.fontMetrics().horizontalAdvance(key.label) > label_rect.width() and label_font.pointSizeF() > 7:
                label_font.setPointSizeF(label_font.pointSizeF() - 0.5)
                painter.setFont(label_font)
            if key.key_id in self._arrow_icons:
                draw_icon(painter, QRectF(label_rect.x(), label_rect.y() + 2, 12, 12),
                          self._arrow_icons[key.key_id], ink)
            else:
                painter.drawText(label_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, key.label)
            value_rect = face.adjusted(4, 19, -4, -1)
            value_font = QFont("Consolas", 10, QFont.Weight.DemiBold)
            painter.setFont(value_font)
            text = f"{count:,}"
            while painter.fontMetrics().horizontalAdvance(text) > value_rect.width() and value_font.pointSizeF() > 7:
                value_font.setPointSizeF(value_font.pointSizeF() - 0.5)
                painter.setFont(value_font)
            painter.setPen(ink)
            painter.drawText(value_rect, Qt.AlignmentFlag.AlignCenter, text)
            if key.key_id in ("21", "24"):
                painter.fillRect(QRectF(face.center().x() - 4, face.bottom() - 1, 8, 1),
                                 blend(fill, ink, .3))

    def mouseMoveEvent(self, event):
        for key, rect in self.key_rects():
            if rect.contains(event.position()):
                if self.hovered != key.key_id:
                    self.hovered = key.key_id
                    self.update()
                self.hover_tip.emit(
                    f"{key_name(key.key_id)}\n{self.counts.get(key.key_id, 0):,} 次"
                    if key.key_id is not None else "Fn\n此键位不单独统计",
                    event.globalPosition().toPoint(),
                )
                return
        if self.hovered is not None:
            self.hovered = None
            self.update()
        self.hover_tip_hidden.emit()

    def leaveEvent(self, event):
        self.hovered = None
        self.update()
        self.hover_tip_hidden.emit()


class StatsWindow(QMainWindow):
    view_changed = Signal()
    hidden_to_tray = Signal()
    album_viewed = Signal()

    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle("敲敲 - 键盘统计")
        self.setWindowIcon(application_icon())
        self.setPalette(palette())
        self.setStyleSheet(STYLE)
        self.resize(1280, 760)
        self.setMinimumSize(1040, 570)
        self.period = "day"
        self.anchor = date.today()
        self.follow_today = True
        self.last_today = date.today()
        self.allow_close = False
        self._render_key = None
        self._trend_render_key = None
        self._trend_updated_at = float("-inf")
        self._trend_force_refresh = True
        self.settings = settings
        self._last_tab_index = 0
        self._page_animation = None
        self._page_effect = None
        self._animated_page = None
        self._layout_overlay = None
        self._layout_animation = None
        saved_layout = settings.value("keyboard/layout", "full") if settings is not None else "full"
        self.keyboard_layout = (
            LAYOUT_BY_ID.get(saved_layout, DEFAULT_LAYOUT) if isinstance(saved_layout, str) else DEFAULT_LAYOUT
        )
        self._build()

    def _build(self):
        body = QWidget()
        body.setObjectName("body")
        self.setCentralWidget(body)
        self.backdrop = NightBackdrop(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(28, 18, 28, 16)
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(application_icon().pixmap(QSize(48, 48)))
        logo.setFixedSize(48, 48)
        header.addWidget(logo)
        brand_titles = QVBoxLayout()
        brand_titles.setSpacing(0)
        brand = QLabel("敲敲")
        brand.setObjectName("brand")
        brand_titles.addWidget(brand)
        subtitle = QLabel("键盘统计")
        subtitle.setObjectName("muted")
        brand_titles.addWidget(subtitle)
        header.addLayout(brand_titles)
        header.addStretch()
        self.notice = AchievementNotice()
        self.notice.clicked.connect(self._open_notice)
        header.addStrut(self.notice.height())
        self.monthly_button = PixelButton("月度回顾")
        self.monthly_button.setObjectName("monthlyReview")
        self.monthly_button.setIcon(pixel_icon("month"))
        self.monthly_button.setAccessibleName("月度回顾")
        self.monthly_button.setFixedSize(108, 38)
        self.monthly_button.setEnabled(False)
        header.addWidget(self.monthly_button)
        self.data_button = PixelToolButton()
        self.data_button.setIcon(pixel_icon("data"))
        self.data_button.setText("数据管理")
        self.data_button.setAccessibleName("数据管理")
        self.data_button.setToolTip("导入或导出统计数据")
        self.data_button.setFixedSize(120, 38)
        self.data_button.setPopupMode(PixelToolButton.ToolButtonPopupMode.InstantPopup)
        self.data_menu = QMenu(self.data_button)
        self.data_menu.setObjectName("iconMenu")
        self.data_button.setMenu(self.data_menu)
        header.addWidget(self.data_button)
        self.status_label = PixelStatusLabel("正在启动", "time")
        self.status_label.setObjectName("status")
        header.addWidget(self.status_label)
        header.addWidget(self.notice)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("统计视图")
        self.tabs.setIconSize(QSize(16, 16))
        self.keyboard_page = QWidget()
        keyboard_page_layout = QVBoxLayout(self.keyboard_page)
        keyboard_page_layout.setContentsMargins(0, 10, 0, 0)
        keyboard_page_layout.setSpacing(10)
        self.tabs.addTab(self.keyboard_page, pixel_icon("keyboard"), "键盘热区")
        self.trends = TrendPage()
        self.tabs.addTab(self.trends, pixel_icon("trend"), "趋势视图")
        self.album = AlbumPage()
        album_index = self.tabs.addTab(self.album, pixel_icon("album"), "成就纪念册")
        self.album_mark = QLabel()
        self.album_mark.setObjectName("albumUnread")
        self.album_mark.setFixedWidth(22)
        self.album_mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tabs.tabBar().setTabButton(album_index, QTabBar.ButtonPosition.RightSide, self.album_mark)
        self.trends.day_activated.connect(self.open_day)
        layout.addWidget(self.tabs, 1)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.period_buttons = {}
        self.period_group = QButtonGroup(self)
        for period, text in (("day", "日"), ("week", "周"), ("month", "月"), ("all", "全部")):
            button = PixelButton(text)
            button.setIcon(pixel_icon(period))
            button.setFixedSize(68, 38)
            button.setCheckable(True)
            button.setChecked(period == "day")
            button.setAccessibleName(f"按{text}统计")
            button.setToolTip(f"按{text}统计")
            button.clicked.connect(lambda checked=False, p=period: self.set_period(p))
            self.period_group.addButton(button)
            self.period_buttons[period] = button
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.previous = self._arrow(QStyle.StandardPixmap.SP_ArrowLeft, "上一时段")
        self.previous.clicked.connect(lambda: self.navigate(-1))
        toolbar.addWidget(self.previous)
        self.date_edit = PixelDateEdit(QDate.currentDate())
        self.date_edit.setFixedHeight(38)
        self.date_edit.setDisplayFormat("yyyy / MM / dd")
        self.date_edit.setCalendarPopup(True)
        configure_calendar(self.date_edit.calendarWidget())
        self.date_edit.setMaximumDate(QDate.currentDate())
        self.date_edit.setMinimumDate(QDate(1900, 1, 1))
        self.date_edit.setAccessibleName("统计日期")
        self.date_edit.dateChanged.connect(self._date_changed)
        toolbar.addWidget(self.date_edit)
        self.next = self._arrow(QStyle.StandardPixmap.SP_ArrowRight, "下一时段")
        self.next.clicked.connect(lambda: self.navigate(1))
        toolbar.addWidget(self.next)
        self.today_button = PixelButton("今天")
        self.today_button.setFixedSize(66, 38)
        self.today_button.clicked.connect(self.go_today)
        toolbar.addWidget(self.today_button)
        keyboard_page_layout.addLayout(toolbar)
        self.separator = QFrame()
        self.separator.setObjectName("divider")
        self.separator.setFrameShape(QFrame.Shape.HLine)
        self.separator.setFixedHeight(1)
        keyboard_page_layout.addWidget(self.separator)

        summary_block = QVBoxLayout()
        summary_block.setSpacing(0)
        summary = QHBoxLayout()
        summary.setSpacing(24)
        # Shift the chart into the gap above the legend without moving the keyboard.
        offset = keyboard_page_layout.spacing()
        self.summary_titles = QWidget()
        titles = QVBoxLayout(self.summary_titles)
        titles.setContentsMargins(0, 0, 0, offset)
        titles.setSpacing(5)
        self.range_label = QLabel()
        self.range_label.setObjectName("range")
        self.active_label = QLabel()
        self.active_label.setObjectName("muted")
        titles.addWidget(self.range_label)
        titles.addWidget(self.active_label)
        summary.addWidget(self.summary_titles)
        chart_column = QVBoxLayout()
        chart_column.setContentsMargins(0, offset, 0, 0)
        self.intraday = IntradayBarChart()
        chart_column.addWidget(self.intraday)
        summary.addLayout(chart_column, 1)
        total_column = QVBoxLayout()
        total_column.setContentsMargins(0, 0, 0, offset)
        total_column.setSpacing(2)
        total_caption = QLabel("总敲击")
        total_caption.setObjectName("muted")
        total_column.addWidget(total_caption, alignment=Qt.AlignmentFlag.AlignRight)
        self.total_label = PixelTotalLabel()
        self.total_label.setText("0")
        self.total_label.setObjectName("total")
        self.total_label.setAccessibleName("总敲击次数")
        self.total_scroll = QScrollArea()
        self.total_scroll.setWidgetResizable(True)
        self.total_scroll.setFixedSize(360, 44)
        self.total_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.total_scroll.viewport().setObjectName("totalViewport")
        self.total_scroll.setWidget(self.total_label)
        total_column.addWidget(self.total_scroll)
        self.daily_heat_legend = HeatLegend()
        total_column.addWidget(self.daily_heat_legend, alignment=Qt.AlignmentFlag.AlignRight)
        summary.addLayout(total_column)
        summary_block.addLayout(summary)

        self.heat_legend_row = QWidget()
        legend = QHBoxLayout(self.heat_legend_row)
        legend.setContentsMargins(0, 0, 0, 0)
        legend.addWidget(QLabel("按键热度"))
        legend.addStretch()
        legend.addWidget(HeatLegend())
        summary_block.addWidget(self.heat_legend_row)
        keyboard_page_layout.addLayout(summary_block)
        self.keyboard = KeyboardWidget()
        self.keyboard.set_keyboard_layout(self.keyboard_layout)
        keyboard_scroll = QScrollArea()
        self.keyboard_scroll = keyboard_scroll
        keyboard_scroll.viewport().setObjectName("keyboardViewport")
        keyboard_scroll.setWidgetResizable(True)
        keyboard_scroll.setWidget(self.keyboard)
        keyboard_page_layout.addWidget(keyboard_scroll, stretch=1)
        self.other_label = QLabel()
        self.other_label.setWordWrap(True)
        self.other_label.setObjectName("muted")
        self.other_label.hide()
        keyboard_page_layout.addWidget(self.other_label)

        footer = QHBoxLayout()
        self.layout_button = PixelToolButton()
        self.layout_button.setIcon(pixel_icon("layout"))
        self.layout_button.setFixedHeight(38)
        self.layout_button.setAccessibleName("切换键盘布局")
        self.layout_button.setToolTip("切换键盘布局")
        self.layout_button.setPopupMode(PixelToolButton.ToolButtonPopupMode.InstantPopup)
        self.layout_menu = QMenu(self.layout_button)
        self.layout_group = QActionGroup(self)
        self.layout_group.setExclusive(True)
        self.layout_actions = {}
        for preset in LAYOUTS:
            action = self.layout_menu.addAction(preset.name)
            action.setCheckable(True)
            action.setChecked(preset == self.keyboard_layout)
            action.triggered.connect(lambda checked=False, layout_id=preset.layout_id: self.set_keyboard_layout(layout_id))
            self.layout_group.addAction(action)
            self.layout_actions[preset.layout_id] = action
        self.layout_button.setMenu(self.layout_menu)
        self.layout_button.setText(f"键盘布局：{self.keyboard_layout.name}")
        layout_metrics = QFontMetricsF(QFont("Microsoft YaHei UI", 10))
        self.layout_button.setFixedWidth(
            math.ceil(max(layout_metrics.horizontalAdvance(f"键盘布局：{preset.name}") for preset in LAYOUTS)) + 70
        )
        footer.addWidget(self.layout_button)
        self.footer_info = QLabel("所有键盘")
        self.footer_info.setObjectName("muted")
        footer.addWidget(self.footer_info)
        footer.addStretch()
        self.save_label = PixelStatusLabel("本地数据", "saved")
        self.save_label.setObjectName("muted")
        footer.addWidget(self.save_label)
        layout.addLayout(footer)
        self.hover_popup = HoverInfoPopup(self)
        self.keyboard.hover_tip.connect(self._show_hover_tip)
        self.keyboard.hover_tip_hidden.connect(self._hide_hover_tip)
        self.intraday.hover_tip.connect(self._show_hover_tip)
        self.intraday.hover_tip_hidden.connect(self._hide_hover_tip)
        self.trends.hover_tip.connect(self._show_hover_tip)
        self.trends.hover_tip_hidden.connect(self._hide_hover_tip)
        self._last_tab_index = self.tabs.currentIndex()
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabBarClicked.connect(self._album_tab_clicked)
        self._update_controls()
        for widget in (body, self.tabs, self.separator, self.footer_info, self.save_label):
            widget.installEventFilter(self)

    def _position_backdrop(self) -> None:
        body = self.centralWidget()
        self.backdrop.setGeometry(body.rect())
        page = self.tabs.currentWidget()
        edge = self.separator if page is self.keyboard_page else page
        city_bottom = edge.mapTo(body, QPoint()).y()
        # Clip the ornament between the labels without moving it off the window center.
        gap = 8
        left = self.footer_info.x() + self.footer_info.width() + gap
        save = self.save_label.geometry()
        height = self.backdrop.piano.height()
        top = save.y() + (save.height() - height) // 2
        piano_area = QRect(left, top, max(0, save.left() - gap - left), height)
        self.backdrop.set_regions(city_bottom, piano_area)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self._position_backdrop()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._position_backdrop()

    def _tab_changed(self, index: int) -> None:
        changed = index != self._last_tab_index
        self._last_tab_index = index
        self.layout_button.setVisible(index == 0)
        self._position_backdrop()
        self._trend_force_refresh = True
        self._hide_hover_tip(animated=False)
        QToolTip.hideText()
        if changed and self.isVisible():
            self._clear_layout_overlay()
            self._animate_page(self.tabs.widget(index))
        self.view_changed.emit()
        if self.isVisible() and self.tabs.widget(index) is self.album:
            self.album_viewed.emit()

    def _album_tab_clicked(self, index: int) -> None:
        # A badge may arrive while the album is already the selected page.
        if self.tabs.currentIndex() == index and self.tabs.widget(index) is self.album:
            self.album_viewed.emit()

    def set_album_unread(self, unread: bool) -> None:
        self.album_mark.setText("●" if unread else "")
        hint = "成就纪念册有新徽章" if unread else ""
        self.album_mark.setAccessibleName(hint)
        self.tabs.setTabToolTip(self.tabs.indexOf(self.album), hint)

    def show_achievement_notice(self, badges: tuple[Badge, ...], title: str, message: str) -> None:
        stamp = next(button for button in self.album.buttons if button.badge == badges[0])
        self.notice.present(badges, stamp.images[True], title, message)

    def _open_notice(self) -> None:
        badges = self.notice.badges
        if self.tabs.currentWidget() is self.album:
            self.album_viewed.emit()
        else:
            self.tabs.setCurrentWidget(self.album)
        if badges:
            button = self.album.show_badge(badges[0])
            if len(badges) == 1:
                self.view_changed.emit()
                self.album.open_detail(button)

    def open_day(self, day: date) -> None:
        if day > date.today():
            return
        # Set the selection together before emitting one refresh for navigation.
        self.period = "day"
        self.period_buttons["day"].setChecked(True)
        self.date_edit.blockSignals(True)
        self.date_edit.setDate(QDate(day.year, day.month, day.day))
        self.date_edit.blockSignals(False)
        self.anchor = self.date_edit.date().toPython()
        self.follow_today = self.anchor == date.today()
        self._update_controls()
        if self.tabs.currentIndex() == 0:
            self.view_changed.emit()
        else:
            self.tabs.setCurrentIndex(0)

    def set_keyboard_layout(self, layout_id):
        preset = LAYOUT_BY_ID.get(layout_id, DEFAULT_LAYOUT)
        if preset == self.keyboard_layout:
            return
        old_snapshot = None
        if self.isVisible() and self.tabs.currentIndex() == 0:
            self._clear_layout_overlay()
            old_snapshot = self.keyboard_scroll.viewport().grab()
        self.keyboard_layout = preset
        self.keyboard.set_keyboard_layout(preset)
        self.layout_actions[preset.layout_id].setChecked(True)
        self.layout_button.setText(f"键盘布局：{preset.name}")
        self.layout_button.setToolTip("切换键盘布局")
        if self.settings is not None:
            self.settings.setValue("keyboard/layout", preset.layout_id)
            self.settings.sync()
            if self.settings.status() != QSettings.Status.NoError:
                self.layout_button.setToolTip("布局偏好保存失败，下次启动可能需要重新选择")
        self._render_key = None
        if old_snapshot is not None:
            self._fade_layout_snapshot(old_snapshot)
        self.view_changed.emit()

    def _show_hover_tip(self, text: str, position: QPoint) -> None:
        if self.isVisible():
            self.hover_popup.show_tip(text, position)

    def _hide_hover_tip(self, animated: bool = True) -> None:
        self.hover_popup.hide_tip(animated)

    def _animate_page(self, page: QWidget) -> None:
        self._clear_page_animation()
        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(.35)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(280)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.setStartValue(.35)
        animation.setEndValue(1.0)
        animation.finished.connect(lambda: self._finish_page_animation(page, effect, animation))
        self._animated_page = page
        self._page_effect = effect
        self._page_animation = animation
        animation.start()

    def _finish_page_animation(self, page: QWidget, effect: QGraphicsOpacityEffect,
                               animation: QPropertyAnimation) -> None:
        if self._page_animation is animation:
            page.setGraphicsEffect(None)
            animation.deleteLater()
            self._animated_page = None
            self._page_effect = None
            self._page_animation = None

    def _clear_page_animation(self) -> None:
        if self._page_animation is not None:
            self._page_animation.stop()
        if self._animated_page is not None:
            self._animated_page.setGraphicsEffect(None)
        if self._page_animation is not None:
            self._page_animation.deleteLater()
        self._animated_page = None
        self._page_effect = None
        self._page_animation = None

    def _fade_layout_snapshot(self, snapshot) -> None:
        overlay = QLabel(self.keyboard_scroll.viewport())
        overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        overlay.setPixmap(snapshot)
        overlay.setGeometry(self.keyboard_scroll.viewport().rect())
        effect = QGraphicsOpacityEffect(overlay)
        effect.setOpacity(1.0)
        overlay.setGraphicsEffect(effect)
        overlay.show()
        overlay.raise_()
        animation = QPropertyAnimation(effect, b"opacity", overlay)
        animation.setDuration(300)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.setStartValue(1.0)
        animation.setEndValue(0.0)
        animation.finished.connect(lambda: self._finish_layout_overlay(overlay, animation))
        self._layout_overlay = overlay
        self._layout_animation = animation
        animation.start()

    def _finish_layout_overlay(self, overlay: QLabel, animation: QPropertyAnimation) -> None:
        if self._layout_animation is animation:
            overlay.hide()
            overlay.deleteLater()
            self._layout_overlay = None
            self._layout_animation = None

    def _clear_layout_overlay(self) -> None:
        if self._layout_animation is not None:
            self._layout_animation.stop()
        if self._layout_overlay is not None:
            self._layout_overlay.hide()
            self._layout_overlay.deleteLater()
        self._layout_overlay = None
        self._layout_animation = None

    def _arrow(self, icon, tooltip):
        button = PixelToolButton()
        button.setIcon(self.style().standardIcon(icon))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setFixedSize(38, 38)
        return button

    def set_period(self, period):
        self.period = period
        self.period_buttons[period].setChecked(True)
        self._update_controls()
        self.view_changed.emit()

    def _date_changed(self, value):
        self.anchor = value.toPython()
        self.follow_today = self.anchor == date.today()
        self._update_controls()
        self.view_changed.emit()

    def navigate(self, amount):
        target = move_date(self.anchor, self.period, amount)
        self.date_edit.setDate(QDate(target.year, target.month, target.day))

    def go_today(self):
        self.date_edit.setDate(QDate.currentDate())
        self.follow_today = True
        self.view_changed.emit()

    def _update_controls(self):
        enabled = self.period != "all"
        self.intraday.setVisible(self.period == "day")
        self.summary_titles.setVisible(self.period != "day")
        self.heat_legend_row.setVisible(self.period != "day")
        self.daily_heat_legend.setVisible(self.period == "day")
        self.date_edit.setEnabled(enabled)
        self.previous.setEnabled(enabled and self.anchor > date(1900, 1, 1))
        self.today_button.setEnabled(enabled and self.anchor != date.today())
        next_start, _ = date_range(self.period, move_date(self.anchor, self.period, 1))
        self.next.setEnabled(enabled and next_start is not None and next_start <= date.today())

    def refresh(self, model: CounterModel):
        today = date.today()
        if today != self.last_today:
            self.last_today = today
            self.date_edit.setMaximumDate(QDate.currentDate())
            if self.follow_today:
                self.go_today()
            self._update_controls()
        if self.tabs.currentWidget() is self.album:
            if self.isVisible():
                self.album.set_unlocks(model.album.unlocks)
            return
        if self.tabs.currentWidget() is self.trends:
            if not self.isVisible():
                return
            now = monotonic()
            key = (model.revision, today)
            day_changed = self._trend_render_key is None or self._trend_render_key[1] != today
            if (key != self._trend_render_key and (
                    self._trend_force_refresh or day_changed or now - self._trend_updated_at >= 1)):
                self.trends.set_snapshot(model.trends(today))
                self._trend_render_key = key
                self._trend_updated_at = now
            self._trend_force_refresh = False
            return
        current = half_hour(datetime.now().time()) if self.period == "day" and self.anchor == today else None
        render_key = (model.revision, self.period, self.anchor, self.keyboard_layout.layout_id, current)
        if render_key != self._render_key:
            totals = model.totals(self.period, self.anchor)
            start, end = date_range(self.period, self.anchor)
            if self.period == "day":
                label = self.anchor.strftime("%Y / %m / %d")
                if self.anchor == today:
                    label += "  今天"
            elif self.period == "month":
                label = self.anchor.strftime("%Y 年 %m 月")
            elif self.period == "week":
                label = f"{start:%Y/%m/%d} - {end:%Y/%m/%d}"
            else:
                label = "全部累计"
                if model.first_day:
                    label += f"  自 {model.first_day:%Y/%m/%d}"
            self.range_label.setText(label)
            total = sum(totals.values())
            self.total_label.setText(f"{total:,}")
            if self.period == "day":
                self.intraday.set_counts(self.anchor, model.day_slots(self.anchor), total, current)
            used = sum(1 for count in totals.values() if count)
            self.active_label.setText(f"已使用 {used} 个按键")
            visible_ids = self.keyboard_layout.key_ids
            other = [(key, count) for key, count in totals.items() if key not in visible_ids and count]
            self.other_label.setText("布局外按键  " + "    ".join(
                key_name(key).replace(" ", "\u00a0") + f":\u00a0{count:,}" for key, count in sorted(other)
            ))
            self.other_label.setVisible(bool(other))
            self.keyboard.set_counts(totals, {key for _, key in model.pressed})
            self._render_key = render_key
        else:
            self.keyboard.set_counts(self.keyboard.counts, {key for _, key in model.pressed})

    def invalidate_counts(self) -> None:
        self._render_key = None
        self._trend_force_refresh = True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.intraday.setFixedHeight(max(64, min(104, self.height() - 656)))
        if self._layout_overlay is not None:
            self._layout_overlay.setGeometry(self.keyboard_scroll.viewport().rect())

    def hideEvent(self, event):
        self._hide_hover_tip(animated=False)
        self._clear_page_animation()
        self._clear_layout_overlay()
        super().hideEvent(event)

    def restore(self):
        self._trend_force_refresh = True
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.view_changed.emit()

    def closeEvent(self, event):
        if self.allow_close:
            event.accept()
        else:
            event.ignore()
            self.hide()
            self.hidden_to_tray.emit()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            self.backdrop.sync_playback()
            if self.isMinimized():
                QTimer.singleShot(0, self._hide_minimized)
        super().changeEvent(event)

    def _hide_minimized(self):
        if self.isMinimized():
            self.hide()
            self.hidden_to_tray.emit()
