"""The small Jarvis icon near the clock, with its right-click menu."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from jarvis import shortcuts
from jarvis.orb_art import DEFAULT_LOOK, LOOKS
from jarvis.problems import report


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
    toggled = Signal()

    def __init__(self, app, orb):
        super().__init__(make_icon())
        self.orb = orb
        self.setToolTip("Jarvis")

        self.menu = QMenu()
        self.menu.addAction("Show / hide Jarvis (Ctrl+Alt+J)", self.toggled.emit)
        self._add_look_menu()
        self.menu.addSeparator()
        self._add_shortcut("Start with Windows", shortcuts.STARTUP)
        self._add_shortcut("Show in the Start menu", shortcuts.START_MENU)
        self.menu.addSeparator()
        self.menu.addAction("Quit Jarvis", app.quit)
        self.setContextMenu(self.menu)

    def _add_look_menu(self):
        look_menu = self.menu.addMenu("Look")
        self.looks = QActionGroup(self)  # only one look can be ticked at a time
        for name in LOOKS:
            action = look_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == DEFAULT_LOOK)
            self.looks.addAction(action)
        self.looks.triggered.connect(lambda action: self.orb.set_look(action.text()))

    def _add_shortcut(self, text, shortcut):
        """Add a box you can tick to make a shortcut, and untick to remove it."""
        action = self.menu.addAction(text)
        action.setCheckable(True)

        def update():
            action.setChecked(shortcuts.is_on(shortcut))

        def change(ticked):
            try:
                if ticked:
                    shortcuts.turn_on(shortcut, self.icon())
                else:
                    shortcuts.turn_off(shortcut)
            except Exception as error:
                self.tell(f"I couldn't change that: {error}")
            update()

        self.menu.aboutToShow.connect(update)  # you may have changed it in Task Manager
        action.triggered.connect(change)

    def tell(self, message):
        """Show a message near the clock, for when the orb is hidden."""
        report(message)
        self.showMessage("Jarvis", message, self.icon())
