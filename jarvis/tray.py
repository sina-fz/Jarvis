"""The small Jarvis icon near the clock, with its right-click menu."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from jarvis.orb_art import DEFAULT_STYLE, STYLES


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
        self._add_look_menu()
        self.menu.addSeparator()
        self.menu.addAction("Quit Jarvis", app.quit)
        self.setContextMenu(self.menu)

    def _add_look_menu(self):
        look_menu = self.menu.addMenu("Look")
        self.looks = QActionGroup(self)  # only one look can be ticked at a time
        for name in STYLES:
            action = look_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == DEFAULT_STYLE)
            self.looks.addAction(action)
        self.looks.triggered.connect(lambda action: self.orb.set_style(action.text()))

    def toggle_orb(self):
        self.orb.setVisible(not self.orb.isVisible())
