"""The glowing orb that floats at the edge of the screen."""

import math

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

SIZE = 120  # window size in pixels; the glow fades out inside it
FRAME_MS = 33  # about 30 frames per second

# state name -> (color, how fast it pulses, how strongly it pulses)
STATES = {
    "idle": ("#3aa0ff", 1.5, 0.04),
    "listening": ("#2ee6a6", 5.0, 0.12),
    "thinking": ("#b07cff", 8.0, 0.08),
    "speaking": ("#ffb347", 6.0, 0.15),
}


class Orb(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.state = "idle"
        self._phase = 0.0
        self._press_pos = None
        self._dragging = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # keeps it out of the taskbar
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Appearing should not steal focus from whatever you are typing in.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        self._move_to_right_edge()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(FRAME_MS)

    def set_state(self, state):
        if state not in STATES:
            raise ValueError(f"Unknown orb state: {state}")
        self.state = state
        self.update()

    def next_state(self):
        names = list(STATES)
        self.set_state(names[(names.index(self.state) + 1) % len(names)])

    def _move_to_right_edge(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - SIZE, area.center().y() - SIZE // 2)

    def _animate(self):
        self._phase += STATES[self.state][1] * FRAME_MS / 1000
        self.update()

    def paintEvent(self, event):
        color_name, _, strength = STATES[self.state]
        color = QColor(color_name)
        center = QPointF(SIZE / 2, SIZE / 2)
        pulse = 1 + strength * math.sin(self._phase)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        # Soft outer glow
        glow_radius = SIZE * 0.42 * pulse
        glow = QRadialGradient(center, glow_radius)
        inner, outer = QColor(color), QColor(color)
        inner.setAlpha(150)
        outer.setAlpha(0)
        glow.setColorAt(0.4, inner)
        glow.setColorAt(1.0, outer)
        painter.setBrush(glow)
        painter.drawEllipse(center, glow_radius, glow_radius)

        # Solid core, with the highlight slightly up and to the left
        core_radius = SIZE * 0.22 * pulse
        highlight = center - QPointF(core_radius * 0.3, core_radius * 0.3)
        core = QRadialGradient(highlight, core_radius * 1.4)
        core.setColorAt(0.0, color.lighter(170))
        core.setColorAt(0.5, color)
        core.setColorAt(1.0, color.darker(220))
        painter.setBrush(core)
        painter.drawEllipse(center, core_radius, core_radius)

    # Drag to move the orb; a press without dragging counts as a click.

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self._dragging = False

    def mouseMoveEvent(self, event):
        if self._press_pos is None:
            return
        moved = event.position().toPoint() - self._press_pos
        if self._dragging or moved.manhattanLength() >= QApplication.startDragDistance():
            self._dragging = True
            self.move(event.globalPosition().toPoint() - self._press_pos)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        self._press_pos = None
        if not self._dragging:
            self.clicked.emit()
