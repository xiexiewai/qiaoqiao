"""Shared pixel theme for native Qt controls and the keyboard painter."""

import logging
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import (
    QBuffer, QEasingCurve, QIODevice, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer,
)
from PySide6.QtGui import (
    QColor, QGuiApplication, QIcon, QImageReader, QMovie, QPainter, QPalette, QPixmap, QPolygonF, QTextCharFormat,
)
from PySide6.QtWidgets import (
    QCalendarWidget, QDateEdit, QFrame, QGraphicsOpacityEffect, QLabel, QMenu, QPushButton, QStyle,
    QToolButton, QVBoxLayout, QWidget,
)

LOGGER = logging.getLogger("qiaoqiao")
BACKGROUND = "#171522"
BOARD = "#1D1928"
GRID = "#2A2435"
TEXT = "#F2EBF4"
MUTED = "#A49AB4"
MINT = "#97E4C2"
PINK = "#E59AAC"
BORDER = "#54465F"
SHADOW = "#0D0C14"
KEY_IDLE = "#2C283B"
KEY_DISABLED = "#252230"
KEY_MUTED = "#B2A6C2"
KEY_DARK_TEXT = "#271E30"
ERROR = "#FF9E91"
HEAT_STOPS = ((0, "#4C355E"), (.4, "#8A517C"), (.7, "#C47D98"), (1, "#FFE6B5"))

ICON_NAMES = frozenset((
    "keyboard", "trend", "album", "data", "layout", "recording", "paused", "error", "saved", "saving",
    "day", "week", "month", "all", "peak", "calendar", "ranking", "intraday", "home", "pet",
    "topmost", "milestone", "notice", "exit", "import", "export", "warning", "medal", "method", "time",
    "close", "check",
))

STYLE = f"""
QWidget {{ font-family: "Microsoft YaHei UI"; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QDialog, QWidget#body {{ background: {BACKGROUND}; }}
QLabel {{ background: transparent; }}
QLabel#brand {{ font-size: 21pt; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#range {{ font-size: 14pt; font-weight: 600; }}
QLabel#badgeName {{ font-size: 19pt; font-weight: 600; }}
QLabel#badgeDescription {{ font-size: 13pt; color: #DFCDD9; }}
QPushButton#achievementNotice {{ background: #30283E; border: 1px solid {PINK}; padding: 0; }}
QPushButton#achievementNotice:hover {{ border-color: {MINT}; }}
QLabel#noticeTitle {{ color: {MINT}; font-weight: 600; font-size: 11pt; }}
QLabel#albumUnread {{ color: {MINT}; font-size: 9pt; }}
QDialog#badgeDetail {{ background: #282332; border: 1px solid #796780; }}
QFrame#albumShade {{ background: rgba(10, 8, 16, 190); }}
QLabel#stampArt {{ background: #211D2B; }}
QFrame#stampSheet, QFrame#stampEmpty {{ background: #463C52; }}
QFrame#stampEarned {{ background: {MINT}; }}
QLabel#total {{ color: {MINT}; }}
QLabel#status {{ color: {MINT}; }}
QLabel[state="error"], QLabel#muted[state="error"], QLabel#status[state="error"] {{ color: {ERROR}; }}
QLabel#status[state="paused"] {{ color: {PINK}; }}
QLabel#muted[state="muted"] {{ color: {MUTED}; }}
QFrame#hoverInfoPopup {{
    background: #292335; border: 1px solid #A36B94; padding: 0;
}}
QLabel#hoverInfoText {{ color: {TEXT}; }}
QFrame#divider {{ background: #3D324B; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: #24202F; color: {MUTED}; border-bottom: 2px solid {BORDER};
    padding: 8px 14px; margin-right: 8px;
}}
QTabBar::tab:selected {{ color: {PINK}; background: #342A40; border-bottom-color: {PINK}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:focus {{ border-bottom-color: {MINT}; }}
QWidget#trendPage, QWidget#trendViewport {{ background: {BACKGROUND}; }}
QFrame#trendCard {{ background: {BOARD}; border: 1px solid {BORDER}; }}
QLabel#trendValue {{ font-family: "Consolas"; font-size: 20pt; font-weight: 600; color: {MINT}; }}
QLabel#trendValue[state="empty"] {{ font-family: "Microsoft YaHei UI"; }}
QLabel#trendDetail {{ font-size: 9pt; color: {MUTED}; }}
QPushButton, QToolButton {{
    background: #24202F; border: 1px solid {BORDER}; border-radius: 0;
    padding: 6px 10px; min-height: 22px;
}}
QPushButton:hover, QToolButton:hover {{ border-color: {PINK}; }}
QPushButton:checked {{ color: {PINK}; background: #342A40; }}
QPushButton:disabled, QToolButton:disabled {{ color: #796F86; }}
QPushButton:focus, QToolButton:focus {{ border-color: {MINT}; }}
QDateEdit {{
    background: transparent; border: none; padding: 6px 10px;
    min-width: 158px; min-height: 22px; selection-background-color: #70475F;
}}
QDateEdit:disabled {{ color: #796F86; }}
QDateEdit::drop-down {{ width: 24px; border: none; background: transparent; }}
QDateEdit::down-arrow {{ image: none; width: 0; height: 0; }}
QScrollArea {{ border: none; background: transparent; }}
QWidget#keyboardViewport, QWidget#totalViewport {{ background: {BACKGROUND}; }}
QScrollBar:horizontal {{ background: #24202F; height: 10px; margin: 0; }}
QScrollBar:vertical {{ background: #24202F; width: 10px; margin: 0; }}
QScrollBar::handle {{ background: #685472; min-width: 22px; min-height: 22px; }}
QScrollBar::handle:hover {{ background: #A36B94; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QToolTip {{ color: {TEXT}; background: #292335; border: 1px solid #A36B94; padding: 6px; }}
QMenu {{ color: {TEXT}; background: #24202F; border: 1px solid #A36B94; padding: 5px; }}
QMenu::item {{ padding: 8px 28px; }}
QMenu#iconMenu::item {{ padding: 8px 28px 8px 10px; }}
QMenu::item:selected {{ background: #4C355E; }}
QMenu::item:disabled {{ color: #796F86; }}
QMenu::indicator:checked {{ background: {MINT}; border: 3px solid #24202F; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QCalendarWidget QWidget {{ background: #24202F; }}
QCalendarWidget QAbstractItemView {{
    background: #24202F; alternate-background-color: #30283E;
    selection-background-color: #70475F; selection-color: {TEXT};
}}
QCalendarWidget QToolButton {{ color: {TEXT}; }}
QCalendarWidget QSpinBox {{ background: #30283E; color: {TEXT}; }}
QMessageBox {{ background: {BACKGROUND}; }}
"""


class NightBackdrop(QWidget):
    """A shared, non-interactive scene behind the three main pages."""

    SKY = QRect(192, 0, 768, 96)

    def __init__(self, parent: QWidget, directory: Path | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.lower()
        self._city_bottom = 0
        self._piano_area = QRect()
        self._allowed = True
        directory = directory or Path(__file__).resolve().parents[1] / "assets" / "backgrounds"
        self.city = self._load_image(directory / "city-night.png", QSize(1280, 184))
        self.piano = self._load_image(directory / "piano.png", QSize(520, 28))
        self.movie: QMovie | None = None
        self._buffer = QBuffer(self)
        if not self.city.isNull():
            self._load_sky(directory / "sky.gif")

    @staticmethod
    def _load_image(path: Path, size: QSize) -> QPixmap:
        image = QPixmap(str(path))
        if image.size() != size:
            LOGGER.warning("Missing or invalid background image: %s", path)
            return QPixmap()
        return image

    def _load_sky(self, path: Path) -> None:
        try:
            self._buffer.setData(path.read_bytes())
        except OSError as error:
            LOGGER.warning("Cannot load sky animation: %s", error)
            return
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.movie = movie = QMovie(self._buffer, b"gif", self)
        movie.setCacheMode(QMovie.CacheMode.CacheNone)
        if not movie.isValid() or not movie.jumpToFrame(0) or movie.frameRect().size() != self.SKY.size():
            self._sky_failed()
            return
        movie.error.connect(self._sky_error)
        movie.finished.connect(self._sky_failed)
        movie.updated.connect(self._update_sky)

    def _sky_error(self, error: QImageReader.ImageReaderError) -> None:
        # With CacheNone Qt can signal UnknownError at EOF just before rewinding a
        # QBuffer. A failed rewind still emits finished for this infinite loop.
        movie = self.movie
        if (error == QImageReader.ImageReaderError.UnknownError and movie is not None
                and self._buffer.atEnd() and movie.currentFrameNumber() == movie.frameCount() - 1):
            return
        self._sky_failed()

    def _sky_failed(self) -> None:
        if self.movie is not None:
            LOGGER.warning("Invalid sky animation, keeping static city: %s", self.movie.lastErrorString())
            self.shutdown()
            self._update_sky()

    def shutdown(self) -> None:
        movie, self.movie = self.movie, None
        if movie is not None:
            movie.stop()
            movie.deleteLater()
            self._buffer.close()
            self._buffer.deleteLater()

    def set_playback_allowed(self, allowed: bool) -> None:
        if self._allowed != allowed:
            self._allowed = allowed
            self.sync_playback()

    def sync_playback(self) -> None:
        movie = self.movie
        if movie is None:
            return
        if self._allowed and self.isVisible() and not self.window().isMinimized():
            if movie.state() == QMovie.MovieState.NotRunning:
                movie.start()
            elif movie.state() == QMovie.MovieState.Paused:
                movie.setPaused(False)
        elif movie.state() == QMovie.MovieState.Running:
            movie.setPaused(True)

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_playback()

    def hideEvent(self, event):
        if self.movie is not None and self.movie.state() == QMovie.MovieState.Running:
            self.movie.setPaused(True)
        super().hideEvent(event)

    def set_regions(self, city_bottom: int, piano_area: QRect) -> None:
        if (city_bottom, piano_area) == (self._city_bottom, self._piano_area):
            return
        self.update(self._city_rect())
        self.update(self._piano_area)
        self._city_bottom = city_bottom
        self._piano_area = piano_area
        self.update(self._city_rect())
        self.update(self._piano_area)

    def _city_rect(self) -> QRect:
        x = (self.width() - self.city.width()) // 2
        return QRect(x, 0, self.city.width(), min(self.city.height(), self._city_bottom))

    def _update_sky(self) -> None:
        city = self._city_rect()
        self.update(self.SKY.translated(city.topLeft()).intersected(city).intersected(self.rect()))

    def paintEvent(self, event):
        city = self._city_rect()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if event.region().intersects(city):
            painter.setClipRect(city)
            painter.drawPixmap(city.topLeft(), self.city)
            sky = self.SKY.translated(city.topLeft())
            if self.movie is not None and event.region().intersects(sky):
                painter.drawPixmap(sky.topLeft(), self.movie.currentPixmap())
        if not self.piano.isNull() and event.region().intersects(self._piano_area):
            painter.setClipRect(self._piano_area)
            x = (self.width() - self.piano.width()) // 2
            y = self._piano_area.y() + (self._piano_area.height() - self.piano.height()) // 2
            painter.drawPixmap(x, y, self.piano)
        painter.end()


class HoverInfoPopup(QFrame):
    """A transient, mouse-transparent tooltip for data-rich hover states."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("hoverInfoPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.label = QLabel()
        self.label.setObjectName("hoverInfoText")
        self.label.setWordWrap(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.addWidget(self.label)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._animation = QPropertyAnimation(self._effect, b"opacity", self)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(self._animation_finished)
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.setInterval(90)
        self._show_timer.timeout.connect(self._show_pending)
        self._pending_text = ""
        self._pending_position = None
        self._hiding = False

    def show_tip(self, text: str, global_position: QPoint) -> None:
        if self.isVisible() and not self._hiding:
            self.label.setText(text)
            self.adjustSize()
            self.move(self._popup_position(global_position))
            return
        self._pending_text = text
        self._pending_position = global_position
        self._show_timer.start()

    def _show_pending(self) -> None:
        if not self._pending_text or self._pending_position is None:
            return
        text = self._pending_text
        global_position = self._pending_position
        self._pending_text = ""
        self._pending_position = None
        was_visible = self.isVisible()
        self._animation.stop()
        self._hiding = False
        self.label.setText(text)
        self.adjustSize()
        self.move(self._popup_position(global_position))
        if not was_visible:
            self._effect.setOpacity(0.0)
            self.show()
            self.raise_()
        self._animation.setDuration(160)
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(1.0)
        self._animation.start()

    def hide_tip(self, animated: bool = True) -> None:
        self._show_timer.stop()
        self._pending_text = ""
        self._pending_position = None
        if not self.isVisible() or (animated and self._hiding):
            return
        self._animation.stop()
        if not animated:
            self._hiding = False
            self._effect.setOpacity(0.0)
            self.hide()
            return
        self._hiding = True
        self._animation.setDuration(120)
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(0.0)
        self._animation.start()

    def _animation_finished(self) -> None:
        if self._hiding:
            self._hiding = False
            self.hide()

    def _popup_position(self, global_position: QPoint) -> QPoint:
        position = global_position + QPoint(12, 16)
        screen = QGuiApplication.screenAt(global_position)
        if screen is None:
            return position
        area = screen.availableGeometry()
        position.setX(max(area.left(), min(position.x(), area.right() - self.width() + 1)))
        position.setY(max(area.top(), min(position.y(), area.bottom() - self.height() + 1)))
        return position


def palette() -> QPalette:
    result = QPalette()
    for role, ink in (
        (QPalette.ColorRole.Window, BACKGROUND), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, BOARD), (QPalette.ColorRole.AlternateBase, KEY_IDLE),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, KEY_IDLE),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, "#70475F"),
        (QPalette.ColorRole.HighlightedText, TEXT), (QPalette.ColorRole.ToolTipBase, KEY_IDLE),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, MUTED),
    ):
        result.setColor(role, QColor(ink))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        result.setColor(QPalette.ColorGroup.Disabled, role, QColor("#796F86"))
    return result


def set_state(widget: QWidget, state: str) -> None:
    # Dynamic QSS properties need repolishing, but only when the state changes.
    if widget.property("state") != state:
        widget.setProperty("state", state)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


def blend(first: str | QColor, second: str | QColor, amount: float) -> QColor:
    a, b = QColor(first), QColor(second)
    return QColor(
        round(a.red() + (b.red() - a.red()) * amount),
        round(a.green() + (b.green() - a.green()) * amount),
        round(a.blue() + (b.blue() - a.blue()) * amount),
    )


def heat_color(ratio: float) -> QColor:
    ratio = max(0, min(1, ratio))
    for (low, left), (high, right) in zip(HEAT_STOPS, HEAT_STOPS[1:]):
        if ratio <= high:
            return blend(left, right, (ratio - low) / (high - low))
    return QColor(HEAT_STOPS[-1][1])


def key_ink(fill: QColor) -> QColor:
    # Choose the higher-contrast text across the continuous heat scale.
    def linear(channel):
        return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4

    def luminance(color):
        return sum(weight * linear(channel) for weight, channel in
                   zip((.2126, .7152, .0722), (color.redF(), color.greenF(), color.blueF())))

    value = luminance(fill)
    light, dark = QColor(TEXT), QColor(KEY_DARK_TEXT)
    return light if (luminance(light) + .05) / (value + .05) >= (
        (value + .05) / (luminance(dark) + .05)
    ) else dark


def pixel_shape(painter: QPainter, rect: QRectF, fill: str | QColor, cut: float = 4) -> None:
    # Twelve orthogonal vertices remove a square at each corner. Snap to physical
    # pixels at fractional DPI; antialias only text, never these stepped edges.
    dpr = painter.device().devicePixelRatioF()
    snap = lambda value: round(value * dpr) / dpr
    x, y, right, bottom = map(snap, (rect.left(), rect.top(), rect.right(), rect.bottom()))
    cut = min(cut, rect.width() / 2, rect.height() / 2)
    xl, xr, yt, yb = map(snap, (x + cut, right - cut, y + cut, bottom - cut))
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(fill))
    painter.drawPolygon(QPolygonF([
        QPointF(xl, y), QPointF(xr, y), QPointF(xr, yt), QPointF(right, yt),
        QPointF(right, yb), QPointF(xr, yb), QPointF(xr, bottom), QPointF(xl, bottom),
        QPointF(xl, yb), QPointF(x, yb), QPointF(x, yt), QPointF(xl, yt),
    ]))


def paint_keycap(painter: QPainter, rect: QRectF, fill: QColor, *, pressed: bool, hovered: bool) -> QRectF:
    """Draw the stepped cap and return the face above its lower edge."""
    # Keep the short laptop arrows clear of the corners and lower edge.
    cut = 2 if rect.height() < 28 else 4
    pixel_shape(painter, rect.adjusted(0, 2, 0, 3), SHADOW, cut)
    cap = rect.translated(0, 2 if pressed else 0)
    if pressed or hovered:
        # Keep the top of the outline fixed as the face moves into its shadow.
        pixel_shape(painter, rect.united(cap), MINT if pressed else PINK, cut)
        pixel_shape(painter, cap.adjusted(2, 2, -2, -2), fill, cut)
    else:
        pixel_shape(painter, cap, fill, cut)
        painter.fillRect(QRectF(cap.left() + cut, cap.top(), cap.width() - 2 * cut, 2),
                         blend(fill, "#FFF8EE", .19))
        painter.fillRect(QRectF(cap.left() + cut, cap.bottom() - cut, cap.width() - 2 * cut, cut),
                         blend(fill, SHADOW, .23))
    return cap.adjusted(0, 0, 0, -cut)


def draw_icon(painter: QPainter, rect: QRectF, icon: QIcon, ink: str | QColor) -> None:
    pixmap = icon.pixmap(rect.size().toSize(), painter.device().devicePixelRatioF())
    tint = QPainter(pixmap)
    tint.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    tint.fillRect(pixmap.rect(), QColor(ink))
    tint.end()
    painter.drawPixmap(rect.toRect(), pixmap)


def paint_pixel_icon(painter: QPainter, name: str, ink: str) -> None:
    """Draw on a 16 × 16 grid. Keep cutouts transparent when buttons tint the mask."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(ink))

    def rect(x: int, y: int, width: int, height: int = 2) -> None:
        painter.drawRect(QRectF(x, y, width, height))

    def cut(x: int, y: int, width: int, height: int) -> None:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        rect(x, y, width, height)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def line(*points: tuple[int, int]) -> None:
        for (x, y), (end_x, end_y) in zip(points, points[1:]):
            steps = max(abs(end_x - x), abs(end_y - y))
            for i in range(steps + 1):
                rect(round(x + (end_x - x) * i / steps), round(y + (end_y - y) * i / steps), 2)

    if name == "keyboard":
        rect(1, 3, 14, 10)
        cut(3, 5, 10, 6)
        for x in (4, 7, 10):
            rect(x, 6, 2, 1)
            rect(x, 8, 2, 1)
        rect(5, 10, 6, 1)
    elif name == "trend":
        rect(1, 2, 2, 12)
        rect(1, 12, 14)
        line((4, 8), (7, 5), (9, 7), (13, 2))
    elif name == "album":
        rect(2, 2, 12, 12)
        for pos in (4, 8, 12):
            cut(pos, 2, 1, 1)
            cut(pos, 13, 1, 1)
            cut(2, pos, 1, 1)
            cut(13, pos, 1, 1)
        cut(4, 4, 8, 8)
        rect(9, 5, 2)
        line((4, 10), (6, 7), (9, 10), (10, 9))
    elif name == "data":
        rect(1, 3, 6)
        rect(1, 5, 14, 9)
        cut(3, 7, 10, 5)
    elif name == "layout":
        for x in (2, 9):
            for y in (2, 9):
                rect(x, y, 5, 5)
    elif name == "recording":
        for x, height in ((2, 4), (7, 8), (12, 12)):
            rect(x, 14 - height, 3, height)
    elif name == "paused":
        rect(3, 2, 4, 12)
        rect(9, 2, 4, 12)
    elif name == "error":
        rect(1, 4, 14, 8)
        rect(4, 1, 8, 14)
        rect(2, 2, 12, 12)
        cut(7, 3, 2, 6)
        cut(7, 10, 2, 2)
    elif name == "warning":
        painter.drawPolygon(QPolygonF([QPointF(8, 1), QPointF(16, 15), QPointF(0, 15)]))
        cut(7, 5, 2, 5)
        cut(7, 11, 2, 2)
    elif name == "saved":
        rect(2, 2, 12, 12)
        cut(12, 2, 2, 2)
        cut(5, 2, 5, 4)
        cut(4, 8, 8, 4)
        rect(6, 10, 4, 1)
    elif name == "saving":
        rect(2, 1, 12)
        rect(2, 13, 12)
        line((3, 3), (7, 7), (11, 3))
        line((3, 11), (7, 7), (11, 11))
    elif name == "day":
        rect(5, 5, 6, 6)
        for x, y in ((7, 1), (7, 13), (1, 7), (13, 7), (3, 3), (11, 3), (3, 11), (11, 11)):
            rect(x, y, 2)
    elif name in {"week", "month", "calendar"}:
        rect(1, 3, 14, 12)
        rect(3, 1, 2, 3)
        rect(11, 1, 2, 3)
        cut(3, 6, 10, 7)
        if name == "week":
            rect(4, 8, 8, 3)
        elif name == "month":
            for x in (4, 7, 10):
                rect(x, 7, 2)
                rect(x, 10, 2)
        else:
            rect(6, 8, 4, 3)
    elif name == "all":
        line((0, 6), (2, 4), (4, 4), (10, 10), (12, 10), (14, 8), (14, 6),
             (12, 4), (10, 4), (4, 10), (2, 10), (0, 8), (0, 6))
    elif name == "peak":
        line((0, 12), (5, 5), (8, 9), (11, 3), (14, 12))
        rect(0, 12, 16)
    elif name == "ranking":
        for y, width in ((3, 10), (7, 7), (11, 4)):
            rect(1, y, 2)
            rect(5, y, width)
    elif name == "intraday":
        for x, height in ((2, 3), (5, 6), (8, 10), (11, 5)):
            rect(x, 12 - height, 2, height)
        rect(1, 13, 13)
    elif name == "home":
        line((1, 7), (7, 1), (13, 7))
        rect(3, 7, 10, 7)
        cut(6, 9, 4, 5)
    elif name == "pet":
        rect(2, 5, 12, 7)
        rect(4, 12, 8)
        for x in (2, 11):
            rect(x, 2, 3, 3)
        for x in (5, 9):
            cut(x, 7, 2, 2)
        cut(7, 10, 2, 1)
    elif name == "topmost":
        rect(3, 2, 10)
        rect(5, 4, 6, 5)
        rect(2, 9, 12)
        rect(7, 11, 2, 4)
    elif name == "milestone":
        rect(2, 1, 2, 14)
        rect(4, 2, 7, 6)
        rect(10, 4, 5, 6)
        cut(12, 6, 3, 2)
    elif name == "notice":
        rect(7, 1, 2)
        rect(5, 3, 6)
        rect(3, 5, 10, 5)
        rect(2, 10, 12)
        rect(6, 13, 4)
    elif name == "exit":
        rect(2, 2, 7, 12)
        cut(4, 4, 5, 8)
        rect(6, 7, 9)
        line((10, 4), (13, 7), (10, 10))
    elif name in {"import", "export"}:
        rect(1, 10, 2, 5)
        rect(13, 10, 2, 5)
        rect(3, 13, 10)
        rect(7, 1, 2, 10)
        if name == "import":
            line((3, 5), (7, 9), (11, 5))
        else:
            line((3, 5), (7, 1), (11, 5))
    elif name == "medal":
        rect(3, 1, 4, 5)
        rect(9, 1, 4, 5)
        rect(5, 5, 6, 10)
        rect(3, 7, 10, 6)
        cut(6, 8, 4, 4)
    elif name == "method":
        for y in (3, 7, 11):
            rect(2, y, 2)
            rect(6, y, 8)
    elif name == "time":
        rect(1, 4, 14, 8)
        rect(4, 1, 8, 14)
        rect(2, 2, 12, 12)
        cut(3, 4, 10, 8)
        cut(4, 3, 8, 10)
        rect(7, 4, 2, 5)
        rect(9, 7, 3)
    elif name == "check":
        line((2, 7), (6, 11), (13, 4))
    elif name == "close":
        line((3, 3), (11, 11))
        line((11, 3), (3, 11))
    else:
        raise ValueError(f"Unknown pixel icon: {name}")


@lru_cache(maxsize=64)
def pixel_icon(name: str, size: int = 16) -> QIcon:
    icon = QIcon()
    for dpr in (1.0, 1.5, 2.0):
        normal = pixel_icon_pixmap(name, TEXT, size, dpr)
        selected = pixel_icon_pixmap(name, PINK, size, dpr)
        disabled = pixel_icon_pixmap(name, "#796F86", size, dpr)
        icon.addPixmap(normal)
        icon.addPixmap(selected, QIcon.Mode.Selected)
        icon.addPixmap(disabled, QIcon.Mode.Disabled)
        icon.addPixmap(selected, QIcon.Mode.Normal, QIcon.State.On)
    return icon


@lru_cache(maxsize=384)
def pixel_icon_pixmap(name: str, ink: str, size: int = 16, device_pixel_ratio: float = 1.0) -> QPixmap:
    if name not in ICON_NAMES:
        raise ValueError(f"Unknown pixel icon: {name}")
    extent = round(size * device_pixel_ratio)
    pixmap = QPixmap(extent, extent)
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.scale(size / 16, size / 16)
    paint_pixel_icon(painter, name, ink)
    painter.end()
    return pixmap


class PixelMenu(QMenu):
    """Keep the check visible when Qt uses the indicator column for an action icon."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("iconMenu")
        self.setPalette(palette())
        self.setStyleSheet(STYLE)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        for action in self.actions():
            if action.isVisible() and action.isChecked() and not action.icon().isNull():
                row = self.actionGeometry(action)
                tick = pixel_icon_pixmap("check", MINT, device_pixel_ratio=self.devicePixelRatioF())
                painter.drawPixmap(row.right() - 20, row.center().y() - 8, tick)
        painter.end()


class PixelIconLabel(QLabel):
    """Keep the real text selectable and available to accessibility clients."""

    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.icon_name = icon_name
        self.setContentsMargins(21, 0, 0, 0)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.text():
            return
        painter = QPainter(self)
        ink = self.palette().color(self.foregroundRole()).name()
        icon = pixel_icon_pixmap(self.icon_name, ink, device_pixel_ratio=self.devicePixelRatioF())
        painter.drawPixmap(1, (self.height() - 16) // 2, icon)
        painter.end()


class PixelStatusLabel(PixelIconLabel):
    def paintEvent(self, event) -> None:
        # Only the header status can overlap the bright moon behind the controls.
        if self.objectName() == "status":
            height = max(16, self.fontMetrics().height()) + 6
            with QPainter(self) as painter:
                painter.fillRect(0, (self.height() - height) // 2, self.width(), height, QColor(BACKGROUND))
        super().paintEvent(event)

    def set_status(self, text: str, icon_name: str, state: str) -> None:
        self.setText(text)
        if self.icon_name != icon_name:
            self.icon_name = icon_name
            self.update()
        set_state(self, state)


def configure_calendar(calendar: QCalendarWidget) -> None:
    calendar.setPalette(palette())
    weekend = QTextCharFormat()
    weekend.setForeground(QColor(PINK))
    for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
        calendar.setWeekdayTextFormat(day, weekend)
    # Qt's calendar uses explicit weekend formats and cached navigation icons,
    # which do not follow QSS text colors. Tint the standard icons in both states.
    for name, standard in (
        ("qt_calendar_prevmonth", QStyle.StandardPixmap.SP_ArrowLeft),
        ("qt_calendar_nextmonth", QStyle.StandardPixmap.SP_ArrowRight),
    ):
        button = calendar.findChild(QToolButton, name)
        if button is None:
            continue
        source = calendar.style().standardIcon(standard)
        icon = QIcon()
        dpr = calendar.devicePixelRatioF()
        for mode, ink in ((QIcon.Mode.Normal, TEXT), (QIcon.Mode.Disabled, "#796F86")):
            pixmap = QPixmap(round(16 * dpr), round(16 * dpr))
            pixmap.setDevicePixelRatio(dpr)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            draw_icon(painter, QRectF(0, 0, 16, 16), source, ink)
            painter.end()
            icon.addPixmap(pixmap, mode)
        button.setIcon(icon)


def control_face(
    painter: QPainter, widget: QWidget, down: bool = False, checked: bool = False,
    *, review_progress: float | None = None,
) -> QRectF:
    rect = QRectF(widget.rect()).adjusted(0, 0, 0, -3)
    pixel_shape(painter, rect.translated(0, 3), SHADOW, 3)
    if down:
        rect.translate(0, 2)
    border = MINT if widget.hasFocus() else PINK if checked or widget.underMouse() else BORDER
    fill = "#342A40" if checked or down else "#30283E" if widget.underMouse() else "#24202F"
    if not widget.isEnabled():
        border = "#383044" if review_progress is None else "#57465F"
        fill = "#211E2D"
    elif review_progress is not None:
        border = MINT if widget.hasFocus() or not widget.underMouse() else PINK
        fill = "#20463F"
    pixel_shape(painter, rect, border, 3)
    inset = 2 if widget.hasFocus() else 1
    inner = rect.adjusted(inset, inset, -inset, -inset)
    pixel_shape(painter, inner, fill, 2)
    if review_progress is not None and 0 < review_progress < 1:
        color = "#493760" if review_progress < 1 / 3 else "#63405F" if review_progress < 2 / 3 else "#75425B"
        # Clip the full face so the moving edge stays straight and the corners stay stepped.
        painter.save()
        painter.setClipRect(QRectF(inner.x(), inner.y(), inner.width() * review_progress, inner.height()))
        pixel_shape(painter, inner, color, 2)
        painter.restore()
    if checked:
        painter.fillRect(rect.adjusted(5, rect.height() - 3, -5, -1), QColor(PINK))
    return rect


def paint_button(widget: QPushButton | QToolButton) -> None:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    progress = widget.property("reviewProgress") if widget.objectName() == "monthlyReview" else None
    rect = control_face(painter, widget, widget.isDown(), widget.isChecked(), review_progress=progress)
    if progress is not None:
        ink = MINT if widget.isEnabled() else "#DFD3E5"
    else:
        ink = "#796F86" if not widget.isEnabled() else PINK if widget.isChecked() else TEXT
    content = rect.adjusted(10, 0, -10, 0)
    if widget.menu() is not None:
        draw_icon(painter, QRectF(rect.right() - 23, rect.center().y() - 6, 12, 12),
                  widget.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown), ink)
        content.adjust(0, 0, -18, 0)
    if not widget.icon().isNull():
        gap = 6 if widget.text() else 0
        text_width = widget.fontMetrics().horizontalAdvance(widget.text())
        left = content.center().x() - (16 + gap + text_width) / 2
        draw_icon(painter, QRectF(left, rect.center().y() - 8, 16, 16), widget.icon(), ink)
        content.setLeft(left + 16 + gap)
        content.setWidth(text_width + 1)
    if widget.text():
        painter.setPen(QColor(ink))
        painter.setFont(widget.font())
        painter.drawText(content, Qt.AlignmentFlag.AlignCenter, widget.text())
    painter.end()


class PixelButton(QPushButton):
    def paintEvent(self, event):
        # Keep QPushButton's activation, focus and exclusive-group semantics.
        paint_button(self)


class PixelToolButton(QToolButton):
    def paintEvent(self, event):
        paint_button(self)


class PixelDateEdit(QDateEdit):
    def paintEvent(self, event):
        painter = QPainter(self)
        control_face(painter, self)
        painter.end()
        # Native date editing and the calendar popup remain keyboard accessible.
        super().paintEvent(event)
        painter = QPainter(self)
        draw_icon(painter, QRectF(self.width() - 21, self.height() / 2 - 7, 12, 12),
                  self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown),
                  MUTED if self.isEnabled() else "#796F86")
        painter.end()


DIGITS = {
    "0": ("01110", "11011", "11011", "11011", "11011", "11011", "01110"),
    "1": ("00110", "01110", "00110", "00110", "00110", "00110", "01111"),
    "2": ("11110", "00011", "00011", "01110", "11000", "11000", "11111"),
    "3": ("11110", "00011", "00011", "01110", "00011", "00011", "11110"),
    "4": ("11011", "11011", "11011", "11111", "00011", "00011", "00011"),
    "5": ("11111", "11000", "11000", "11110", "00011", "00011", "11110"),
    "6": ("01110", "11000", "11000", "11110", "11011", "11011", "01110"),
    "7": ("11111", "00011", "00110", "00110", "01100", "01100", "01100"),
    "8": ("01110", "11011", "11011", "01110", "11011", "11011", "01110"),
    "9": ("01110", "11011", "11011", "01111", "00011", "00011", "01110"),
    ",": ("00", "00", "00", "00", "00", "01", "01", "10"),
}


class PixelTotalLabel(QLabel):
    def setText(self, text: str) -> None:
        super().setText(text)
        # QLabel retains the exact text for accessibility. Very large values
        # scroll at a fixed glyph size instead of shrinking or losing digits.
        self.setAccessibleDescription(text)
        self.setMinimumWidth(self.sizeHint().width())
        self.update()

    def sizeHint(self) -> QSize:
        width = sum((len(DIGITS[c][0]) + 1) * 4 for c in self.text()) - 4
        return QSize(max(20, width), 34)

    def paintEvent(self, event):
        painter = QPainter(self)
        x = self.width() - self.sizeHint().width()
        for character in self.text():
            bitmap = DIGITS[character]
            for row, cells in enumerate(bitmap):
                for col, bit in enumerate(cells):
                    if bit == "1":
                        painter.fillRect(QRectF(x + col * 4, 2 + row * 4, 4, 4), QColor(MINT))
            x += (len(bitmap[0]) + 1) * 4
        painter.end()


class HeatLegend(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(270, 24)
        self.setAccessibleName("按键热度由低到高；薄荷绿边框表示实时敲击")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(0, 0, 20, 24), Qt.AlignmentFlag.AlignVCenter, "低")
        for index in range(9):
            painter.fillRect(QRectF(24 + index * 12, 8, 9, 8),
                             QColor(KEY_IDLE) if index == 0 else heat_color(index / 8))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(139, 0, 20, 24), Qt.AlignmentFlag.AlignVCenter, "高")
        pixel_shape(painter, QRectF(174, 6, 12, 12), MINT, 2)
        pixel_shape(painter, QRectF(176, 8, 8, 8), BACKGROUND, 1)
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(196, 0, 74, 24), Qt.AlignmentFlag.AlignVCenter, "实时敲击")
        painter.end()
