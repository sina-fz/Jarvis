"""The small text bubble that appears next to the orb."""

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QLabel

MAX_WIDTH = 320
GAP = 8  # space between the bubble and the orb


class Caption(QLabel):
    def __init__(self, orb):
        super().__init__()
        self._orb = orb
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput  # clicks go straight through it
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setStyleSheet("color: #ffe9b8; padding: 10px 14px; font-size: 14px;")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_text(self, text, seconds=7):
        """Show some text beside the orb, then hide it. Use seconds=0 to keep it up."""
        self.setText(text)
        # Short text gets a snug bubble; long text wraps onto more lines.
        self.setWordWrap(False)
        self.setMinimumWidth(0)
        width = min(MAX_WIDTH, self.sizeHint().width())
        self.setWordWrap(True)
        self.setFixedWidth(width)
        self.setFixedHeight(self.heightForWidth(width))
        self._place()
        self.show()
        self._timer.stop()
        if seconds:
            self._timer.start(int(seconds * 1000))

    def paintEvent(self, event):
        # See-through windows don't get a background, so draw the bubble first.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(255, 170, 60, 110))
        painter.setBrush(QColor(12, 10, 8, 215))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        painter.end()
        super().paintEvent(event)

    def _place(self):
        orb = self._orb.geometry()
        area = self._orb.screen().availableGeometry()
        x = orb.left() - self.width() - GAP
        if x < area.left():  # no room on the left, so use the right side
            x = orb.right() + GAP
        y = orb.center().y() - self.height() // 2
        self.move(x, max(area.top(), min(y, area.bottom() - self.height())))
