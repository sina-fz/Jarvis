"""The glowing hologram orb that floats at the edge of the screen."""

import math
from dataclasses import astuple, dataclass

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from jarvis.orb_alive import AliveOrb
from jarvis.orb_art import (
    ALIVE,
    DEFAULT_LOOK,
    PALETTES,
    RING,
    SIZE,
    STYLES,
    heat_color,
    make_backdrop,
    make_layers,
    polar,
)

ACTIVE_FRAME_MS = 33  # about 30 frames per second
IDLE_FRAME_MS = 50  # slower when idle, to save battery
FADE_SECONDS = 1.0  # how long a color change takes
# How dark the glass behind the Alive look is, up to 1. This is too faint to see, but at
# 0 Windows would send clicks between the glowing parts to whatever is behind the orb.
ALIVE_GLASS = 0.02


@dataclass
class Motion:
    """How the orb moves in one state."""

    spin: float  # how fast everything turns
    pulse: float  # how fast the core breathes
    energy: float  # how lively it is, 0 to 1
    glow: float = 1.0  # how bright it is; only the Alive look uses this

    def blend(self, target, amount):
        """Return a motion part of the way from this one to the target."""
        pairs = zip(astuple(self), astuple(target))
        return Motion(*(a + (b - a) * amount for a, b in pairs))


# state name -> (color from orb_art.PALETTES, motion)
STATES = {
    "idle": ("gold", Motion(spin=0.25, pulse=1.5, energy=0.1)),
    "listening": ("gold", Motion(spin=0.4, pulse=3.0, energy=0.25, glow=1.5)),
    "thinking": ("purple", Motion(spin=2.5, pulse=7.0, energy=0.3)),
    "speaking": ("blue", Motion(spin=0.7, pulse=5.0, energy=1.0)),
}


class Orb(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.state = "idle"
        self._old_state = "idle"  # what we are fading away from
        self._fade = 1.0  # 0 shows the old state, 1 shows the current one
        self._motion = STATES["idle"][1]
        self._level = None  # how loud the voice is, or None when nobody is talking
        self._time = 0.0
        self._spin = 0.0
        self._pulse = 0.0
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

        self.set_look(DEFAULT_LOOK)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.setInterval(IDLE_FRAME_MS)

    def set_look(self, name):
        """Switch to one of the looks in orb_art.LOOKS."""
        scale = QGuiApplication.primaryScreen().devicePixelRatio()
        self._backdrop = make_backdrop(scale)
        self._alive = AliveOrb(scale) if name == ALIVE else None
        if not self._alive:
            self._style = STYLES[name]
            self._layers = {p: make_layers(p, scale, self._style) for p in PALETTES}
        self.update()

    def set_state(self, state):
        if state not in STATES:
            raise ValueError(f"Unknown orb state: {state}")
        if state == self.state:
            return
        self._old_state, self.state = self.state, state
        self._fade = 0.0
        self._timer.setInterval(IDLE_FRAME_MS if state == "idle" else ACTIVE_FRAME_MS)
        self.update()

    def set_level(self, level):
        """Make the orb follow a voice: 0 is silent, 1 is loud, None is nobody talking."""
        self._level = level

    def _move_to_right_edge(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - SIZE, area.center().y() - SIZE // 2)

    def _animate(self):
        step = self._timer.interval() / 1000
        self._fade = min(1.0, self._fade + step / FADE_SECONDS)
        self._motion = self._motion.blend(STATES[self.state][1], 0.12)
        if self._level is not None:
            # Follow the voice quickly, so the orb jumps when you speak.
            self._motion.energy += (0.2 + self._level - self._motion.energy) * 0.4
        self._time += step
        self._spin += self._motion.spin * step
        self._pulse += self._motion.pulse * step
        if self._alive:
            self._alive.advance(step, self._motion.spin, self._motion.energy, self._motion.glow)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(SIZE / 2, SIZE / 2)  # makes (0, 0) the middle of the orb

        self._draw_layer(painter, self._backdrop, opacity=ALIVE_GLASS if self._alive else 1.0)
        old_palette, palette = STATES[self._old_state][0], STATES[self.state][0]
        if self._alive:
            self._alive.draw(painter, old_palette, palette, self._fade)
            return
        # From here on, overlapping light adds up instead of covering.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        if self._fade < 1:
            self._draw_hologram(painter, old_palette, 1 - self._fade)
        self._draw_hologram(painter, palette, self._fade)

    def _draw_hologram(self, painter, palette, opacity):
        layers = self._layers[palette]
        turn = math.degrees(self._spin)
        beat = 1 + 0.08 * math.sin(self._pulse)
        flicker = 0.75 + 0.15 * math.sin(self._time * 9) * math.sin(self._time * 5.3)

        if "clouds" in layers:
            drift = self._time * 4
            self._draw_layer(painter, layers["clouds"], drift + turn * 0.3, opacity=opacity)
            self._draw_layer(painter, layers["clouds"], 140 - drift, opacity=opacity * 0.7)
        self._draw_layer(painter, layers["ring"], turn * 0.4, opacity=opacity)
        self._draw_layer(painter, layers["swirl"], -turn, opacity=opacity)
        self._draw_layer(painter, layers["streaks"], opacity=opacity * flicker)
        # The same tangle twice, turning opposite ways, looks like it is churning.
        self._draw_layer(painter, layers["core"], turn * 1.7, beat, opacity)
        self._draw_layer(painter, layers["core"], -turn * 1.2, beat * 0.7, opacity * 0.7)
        self._draw_sparks(painter, palette, opacity)

    @staticmethod
    def _draw_layer(painter, pixmap, degrees=0.0, zoom=1.0, opacity=1.0):
        painter.save()
        painter.setOpacity(opacity)
        painter.rotate(degrees)
        painter.scale(zoom, zoom)
        painter.drawPixmap(QPointF(-SIZE / 2, -SIZE / 2), pixmap)
        painter.restore()

    def _draw_sparks(self, painter, palette, opacity):
        painter.setOpacity(opacity)
        for i in range(56):
            angle = math.tau * i / 56 + self._spin * 0.4
            if self._style.lopsided:
                angle += 0.12 * math.sin(i * 12.9)  # uneven spacing
            # Overlapping waves give an uneven, voice-like movement.
            wave = abs(math.sin(i * 1.9 + self._time * 6) * math.sin(i * 0.7 - self._time * 4))
            length = 26 * self._motion.energy * wave
            pen = QPen(heat_color(palette, 0.4 + 0.5 * wave, 200), 1.3)
            if self._style.dotted:
                pen.setStyle(Qt.PenStyle.DotLine)
            painter.setPen(pen)
            painter.drawLine(polar(angle, RING + 4), polar(angle, RING + 4 + length))

    # Don't spend any power animating while hidden

    def showEvent(self, event):
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()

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

    def mouseDoubleClickEvent(self, event):
        """Count a double-click as one click, so it doesn't start and stop Jarvis at once."""
        self._press_pos = None  # ignore the second release

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        self._press_pos = None
        if not self._dragging:
            self.clicked.emit()
