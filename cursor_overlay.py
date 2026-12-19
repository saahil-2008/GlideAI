from collections import deque
from time import monotonic

from PySide6.QtCore import QPointF, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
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

        self.tip = QPointF(self.width() * 0.5, self.height() * 0.5)
        self.arrived = None
        self.trail = deque(maxlen=48)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)

        # The arrow's tip is the local origin.
        self.arrow = QPainterPath()
        self.arrow.moveTo(0, 0)
        self.arrow.lineTo(34, 13)
        self.arrow.lineTo(16, 18)
        self.arrow.lineTo(11, 35)
        self.arrow.closeSubpath()

    @Slot()
    def begin_move(self):
        """Restore the independent pointer after screen capture."""
        self.setGeometry(QApplication.primaryScreen().geometry())
        self.trail.clear()
        self.update()
        self.show()
        self.raise_()


    @Slot(float, float)
    def track_caret(self, x, y):
        # The caret is already moving as characters appear.
        if self.arrived is None:
            self.tip = QPointF(x * (self.width() - 1), y * (self.height() - 1))
            self.started = monotonic() - 0.65
            self.timer.start()
            self.tick()

    @Slot(float, float, object)
    def animate_to(self, x, y, arrived):
        self.start_tip = QPointF(self.tip)
        self.destination = QPointF(x * (self.width()-1), y * (self.height()-1))
        self.started = monotonic()
        self.arrived = arrived
        self.timer.start()
        self.tick()

    @Slot()
    def tick(self):
        now = monotonic()
        if self.arrived is not None:
            t = min(1.0, (now - self.started) / 0.65)
            self.tip = self.start_tip + (self.destination - self.start_tip) * (t*t*(3-2*t))
            if t >= 1:
                self.repaint()
                self.arrived.set()
                self.arrived = None
        elif now - self.started > 0.65 + self.TRAIL_SECONDS:
            self.timer.stop()
            self.trail.clear()
            self.update()
            return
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
            painter.scale(-1 if self.tip.x() > self.width() - 55 else 1,
                          -1 if self.tip.y() > self.height() - 55 else 1)
            painter.scale(1.25, 1.25)
            for width, alpha in [(14, 12), (8, 25), (4, 55)]:
                pen = QPen(QColor(40, 255, 210, alpha), width)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.drawPath(self.arrow)

            painter.setPen(QPen(QColor("#65FFDA"), 2))
            painter.setBrush(QColor(30, 160, 145, 185))
            painter.drawPath(self.arrow)
        finally:
            painter.end()

    @Slot()
    def end_move(self):
        """Stop sampling and remove the overlay before screen capture."""
        self.timer.stop()
        self.hide()
        self.trail.clear()
