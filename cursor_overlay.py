from PySide6.QtCore import Qt, QPointF, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QPainterPath, QLinearGradient
from PySide6.QtWidgets import QApplication, QWidget


class GlideCursor(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setGeometry(QApplication.primaryScreen().geometry())

        self.tip = QPointF(150, 400)
        self.origin = QPointF(self.tip)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        trail = QLinearGradient(self.origin, self.tip)
        trail.setColorAt(0, QColor(70, 255, 220, 0))
        trail.setColorAt(1, QColor(190, 255, 235, 220))

        painter.setPen(QPen(QBrush(trail), 3))
        painter.drawLine(self.origin, self.tip)

        painter.translate(self.tip)

        arrow = QPainterPath()
        arrow.moveTo(0, 0)
        arrow.lineTo(34, 13)
        arrow.lineTo(16, 18)
        arrow.lineTo(11, 35)
        arrow.closeSubpath()

        for width, alpha in [(14, 12), (8, 25), (4, 55)]:
            painter.setPen(QPen(QColor(40, 255, 210, alpha), width))
            painter.drawPath(arrow)

        painter.setPen(QPen(QColor("#65FFDA"), 2))
        painter.setBrush(QColor(30, 160, 145, 90))
        painter.drawPath(arrow)

    def move_to(self, x, y):
        self.origin = QPointF(self.tip)

        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(self.tip)
        self.animation.setEndValue(QPointF(x, y))
        self.animation.setDuration(900)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.update_position)
        self.animation.start()

    def update_position(self, position):
        self.tip = position
        self.update()

if __name__ == "__main__":
    app = QApplication([])

    cursor = GlideCursor()
    cursor.show()

    QTimer.singleShot(
        500,
        lambda: cursor.move_to(cursor.width() * 0.65, cursor.height() * 0.30)
    )

    QTimer.singleShot(6000, app.quit)
    app.exec()