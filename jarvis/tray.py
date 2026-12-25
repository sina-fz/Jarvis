"""The small Jarvis icon near the clock, with its right-click menu."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def make_icon():
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#3aa0ff"))
    painter.drawEllipse(6, 6, 52, 52)
    painter.setBrush(QColor("#d6ecff"))
    painter.drawEllipse(20, 20, 24, 24)
    painter.end()
    return QIcon(pixmap)


class Tray(QSystemTrayIcon):
    def __init__(self, app, orb):
        super().__init__(make_icon())
        self.orb = orb
        self.setToolTip("Jarvis")

        self.menu = QMenu()
        self.menu.addAction("Show / hide orb", self.toggle_orb)
        self.menu.addSeparator()
        self.menu.addAction("Quit Jarvis", app.quit)
        self.setContextMenu(self.menu)

    def toggle_orb(self):
        self.orb.setVisible(not self.orb.isVisible())
