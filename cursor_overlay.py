from collections import deque
from time import monotonic

from PySide6.QtCore import QPointF, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget


class GlideCursor(QWidget):
    TRAIL_SECONDS = 0.32

    def __init__(self):
        super().__init__()
        flags = Qt.WindowType
        self.setWindowFlags(
            flags.Tool | flags.FramelessWindowHint | flags.WindowStaysOnTopHint
            | flags.WindowTransparentForInput | flags.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(QApplication.primaryScreen().geometry())

        self.tip = QPointF()
        self.trail = deque(maxlen=48)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.follow_mouse)

        # The arrow's tip is exactly at the mouse position.
        self.arrow = QPainterPath()
        self.arrow.moveTo(0, 0)
        self.arrow.lineTo(34, 13)
        self.arrow.lineTo(16, 18)
        self.arrow.lineTo(11, 35)
        self.arrow.closeSubpath()

    @Slot()
    def begin_move(self):
        """Show the overlay only while Glide controls the pointer."""
        self.setGeometry(QApplication.primaryScreen().geometry())
        self.trail.clear()
        self.follow_mouse()
        self.show()
        self.timer.start()

    @Slot()
    def follow_mouse(self):
        """Sample the actual pointer and discard old trail points."""
        now = monotonic()
        self.tip = QPointF(self.mapFromGlobal(QCursor.pos()))
        self.trail.append((now, self.tip))
        while self.trail and now - self.trail[0][0] > self.TRAIL_SECONDS:
            self.trail.popleft()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            now = monotonic()
            previous = None
            for timestamp, point in self.trail:
                if previous is not None and previous != point:
                    strength = max(0.0, 1 - (now - timestamp) / self.TRAIL_SECONDS)
                    pen = QPen(QColor(112, 255, 225, round(210 * strength)))
                    pen.setWidthF(1 + 2 * strength)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    painter.setPen(pen)
                    painter.drawLine(previous, point)
                previous = point

            painter.translate(self.tip)
            for width, alpha in [(14, 12), (8, 25), (4, 55)]:
                pen = QPen(QColor(40, 255, 210, alpha), width)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.drawPath(self.arrow)

            painter.setPen(QPen(QColor("#65FFDA"), 2))
            painter.setBrush(QColor(30, 160, 145, 90))
            painter.drawPath(self.arrow)
        finally:
            painter.end()

    @Slot()
    def end_move(self):
        """Stop sampling and remove the overlay before screen capture."""
        self.timer.stop()
        self.hide()
        self.trail.clear()
