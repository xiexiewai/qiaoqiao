"""The paged stamp album and its read-only detail window."""

from pathlib import Path

from PySide6.QtCore import QPoint, QPropertyAnimation, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QStackedWidget, QStyle, QToolButton, QVBoxLayout, QWidget,
)

from .achievements import BADGES, Badge, Earned
from .theme import KEY_MUTED, MINT, PINK, TEXT, PixelIconLabel, PixelToolButton, pixel_icon

STAMPS = Path(__file__).resolve().parents[1] / "assets" / "achievements"
CENTER = Qt.AlignmentFlag.AlignCenter
PAGE_SIZE = 6
PAGE_TITLES = ("我的徽章", "键盘边的日子")


class AchievementNotice(QPushButton):
    """An unread stamp in the header; showing it preserves keyboard focus."""

    def __init__(self):
        super().__init__()
        self.badges: tuple[Badge, ...] = ()
        self.setObjectName("achievementNotice")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 3, 12, 3)
        layout.setSpacing(10)
        sleeve = QWidget()
        sleeve.setFixedSize(62, 48)
        self.art = QLabel(sleeve)
        self.animation = QPropertyAnimation(self.art, b"pos", self)
        self.animation.setDuration(200)
        self.animation.setStartValue(QPoint(1, -10))
        self.animation.setKeyValueAt(.65, QPoint(1, 6))
        self.animation.setEndValue(QPoint(1, 2))
        layout.addWidget(sleeve)
        text = QVBoxLayout()
        text.setSpacing(0)
        self.title = QLabel()
        self.title.setObjectName("noticeTitle")
        self.message = QLabel()
        self.message.setWordWrap(True)
        text.addWidget(self.title)
        text.addWidget(self.message)
        layout.addLayout(text, 1)
        for widget in (sleeve, self.title, self.message):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(420, max(56, self.fontMetrics().lineSpacing() * 3 + 12))
        self.hide()

    def present(self, badges: tuple[Badge, ...], image: QPixmap, title: str, message: str) -> None:
        self.badges = badges
        self.title.setText(title)
        self.message.setText(message)
        self.setAccessibleName(f"{title}，{message}")
        self.setToolTip("查看成就详情" if len(badges) == 1 else "打开成就纪念册")
        self.art.setPixmap(image.scaled(60, 44, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.FastTransformation))
        self.art.adjustSize()
        self.show()
        self.animation.stop()
        self.art.move(self.animation.endValue())
        if self.isVisible():
            self.animation.start()

    def hideEvent(self, event):
        self.animation.stop()
        self.art.move(self.animation.endValue())
        super().hideEvent(event)


class StampButton(QAbstractButton):
    def __init__(self, badge: Badge):
        super().__init__()
        self.badge = badge
        self.earned: Earned | None = None
        self.images = {earned: QPixmap(str(STAMPS / f"{badge.id}-{state}.png"))
                       for earned, state in ((True, "earned"), (False, "locked"))}
        self.setText(badge.name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(180, 146)
        self.set_earned(None)

    def set_earned(self, earned: Earned | None):
        self.earned = earned
        self.setAccessibleName(f"{self.badge.name}，{earned.display() if earned else '尚未达成'}")
        self.update()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#30283E" if self.underMouse() else "#201C2B"))
        if self.hasFocus() or self.underMouse():
            p.setPen(QColor(MINT if self.hasFocus() else PINK))
            p.drawRect(self.rect().adjusted(2, 2, -3, -3))
        earned = self.earned is not None
        stamp_h = min(108, h - 76)
        stamp_w = stamp_h * 75 // 54
        top = (h - stamp_h - 66) // 2
        p.drawPixmap(QRect((w-stamp_w)//2, top, stamp_w, stamp_h), self.images[earned])
        p.setFont(QFont("Microsoft YaHei UI", 15, QFont.Weight.DemiBold))
        p.setPen(QColor(TEXT if earned else "#CEC4D5"))
        p.drawText(QRect(0, top+stamp_h+4, w, 32), CENTER, self.badge.name)
        text = self.earned.day.replace("-", ".") if earned else "尚未达成"
        p.setFont(QFont("Consolas" if earned else "Microsoft YaHei UI", 10))
        width = p.fontMetrics().horizontalAdvance(text)
        left = (w - width - 18) // 2
        y = top + stamp_h + 50
        ink = QColor(MINT if earned else KEY_MUTED)
        p.setPen(ink)
        p.drawText(QRect(left+18, y-12, width+4, 24), Qt.AlignmentFlag.AlignVCenter, text)
        if earned:
            for dx, dy in ((0, 0), (2, 2), (4, 0), (6, -2), (8, -4)):
                p.fillRect(left+dx, y+dy, 2, 2, ink)
        else:
            p.drawRect(left+2, y-6, 6, 7)
            p.fillRect(left, y-1, 11, 7, ink)
            p.fillRect(left+5, y+1, 1, 3, QColor("#201C2B"))


class BadgeDetail(QDialog):
    def __init__(self, button: StampButton, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.button = button
        self.setObjectName("badgeDetail")
        self.setWindowTitle("成就详情")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setFixedSize(780, 348)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 18)
        header = QHBoxLayout()
        title = PixelIconLabel("成就详情", "medal")
        title.setObjectName("muted")
        header.addWidget(title)
        header.addStretch()
        close = QToolButton()
        close.setIcon(pixel_icon("close"))
        close.setToolTip("关闭")
        close.setAccessibleName("关闭成就详情")
        close.clicked.connect(self.reject)
        header.addWidget(close)
        layout.addLayout(header)
        body = QHBoxLayout()
        body.setSpacing(30)
        self.art = QLabel()
        self.art.setObjectName("stampArt")
        self.art.setFixedWidth(280)
        self.art.setAlignment(CENTER)
        body.addWidget(self.art)
        text = QVBoxLayout()
        text.setSpacing(6)
        text.addStretch()
        for value, style, icon_name in (
            (button.badge.name, "badgeName", None), (button.badge.description, "badgeDescription", None),
            ("获得方式", "muted", "method"), (button.badge.method, "", None), ("达成时间", "muted", "time"),
        ):
            label = PixelIconLabel(value, icon_name, self) if icon_name else QLabel(value, self)
            label.setObjectName(style)
            label.setWordWrap(style in ("", "badgeDescription"))
            label.ensurePolished()
            label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            text.addWidget(label)
            if style == "badgeDescription":
                text.addStretch()
                line = QFrame()
                line.setObjectName("divider")
                line.setFixedHeight(1)
                text.addWidget(line)
            if not style:
                text.addStretch()
        self.time = QLabel()
        text.addWidget(self.time)
        text.addStretch()
        body.addLayout(text, 1)
        layout.addLayout(body, 1)
        self.refresh()

    def refresh(self):
        earned = self.button.earned
        self.time.setText(earned.display() if earned else "尚未达成")
        self.time.setObjectName("status" if earned else "muted")
        self.time.style().unpolish(self.time)
        self.time.style().polish(self.time)
        self.art.setPixmap(self.button.images[earned is not None].scaled(
            QSize(225, 162), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))


class AlbumPage(QWidget):
    def __init__(self):
        super().__init__()
        self.unlocks = None
        self.detail: BadgeDetail | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        header = QHBoxLayout()
        self.title = PixelIconLabel("", "medal")
        self.title.setObjectName("badgeName")
        header.addWidget(self.title)
        header.addStretch()
        self.counter = PixelIconLabel("", "album")
        self.counter.setObjectName("status")
        header.addWidget(self.counter)
        self.marks = []
        for _ in BADGES:
            mark = QFrame()
            mark.setFixedSize(17, 6)
            header.addWidget(mark)
            self.marks.append(mark)
        self.pages = QStackedWidget()
        self.previous = self._page_arrow("上一页", QStyle.StandardPixmap.SP_ArrowLeft, -1)
        self.next_page = self._page_arrow("下一页", QStyle.StandardPixmap.SP_ArrowRight, 1)
        self.page_number = QLabel()
        header.addWidget(self.previous)
        header.addWidget(self.page_number)
        header.addWidget(self.next_page)
        layout.addLayout(header)
        self.buttons = []
        for start in range(0, len(BADGES), PAGE_SIZE):
            sheet = QFrame()
            sheet.setObjectName("stampSheet")
            grid = QGridLayout(sheet)
            grid.setContentsMargins(1, 1, 1, 1)
            grid.setSpacing(1)
            for i, badge in enumerate(BADGES[start:start + PAGE_SIZE]):
                button = StampButton(badge)
                button.clicked.connect(lambda checked=False, b=button: self.open_detail(b))
                grid.addWidget(button, i//3, i%3)
                self.buttons.append(button)
            self.pages.addWidget(sheet)
        layout.addWidget(self.pages, 1)
        self._show_page(0)
        self.set_unlocks({})

    def _page_arrow(self, label: str, icon: QStyle.StandardPixmap, step: int) -> QToolButton:
        button = PixelToolButton()
        button.setIcon(self.style().standardIcon(icon))
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.clicked.connect(lambda: self._show_page(self.pages.currentIndex() + step))
        return button

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.title.setText(PAGE_TITLES[index])
        self.page_number.setText(f"{index + 1} / {self.pages.count()}")
        self.previous.setEnabled(index > 0)
        self.next_page.setEnabled(index + 1 < self.pages.count())

    def show_badge(self, badge: Badge) -> StampButton:
        index = BADGES.index(badge)
        self._show_page(index // PAGE_SIZE)
        return self.buttons[index]

    def set_unlocks(self, unlocks: dict[str, Earned]):
        if self.unlocks == unlocks:
            return
        self.unlocks = dict(unlocks)
        self.counter.setText(f"已达成  {len(unlocks)} / {len(BADGES)}")
        for index, (button, mark) in enumerate(zip(self.buttons, self.marks)):
            button.set_earned(unlocks.get(button.badge.id))
            mark.setObjectName("stampEarned" if index < len(unlocks) else "stampEmpty")
            mark.style().polish(mark)
        if self.detail:
            self.detail.refresh()

    def open_detail(self, button: StampButton):
        if self.detail is not None:
            return
        window = self.window()
        shade = QFrame(window)
        shade.setObjectName("albumShade")
        shade.setGeometry(window.rect())
        shade.show()
        detail = BadgeDetail(button, window)
        self.detail = detail

        def closed(_result):
            self.detail = None
            shade.hide()
            shade.deleteLater()
            detail.deleteLater()
            button.setFocus(Qt.FocusReason.OtherFocusReason)

        detail.finished.connect(closed)
        center = window.mapToGlobal(window.rect().center())
        detail.move(center - QPoint(detail.width()//2, detail.height()//2))
        detail.open()
