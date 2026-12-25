"""Starts Jarvis: creates the orb and the tray icon, then keeps them running."""

import signal
import sys

from PySide6.QtWidgets import QApplication

from jarvis.orb import Orb
from jarvis.tray import Tray


def main():
    app = QApplication(sys.argv)
    # Hiding the orb should not quit Jarvis. Only the tray's Quit does that.
    app.setQuitOnLastWindowClosed(False)
    # Make Ctrl+C in the terminal close Jarvis too.
    signal.signal(signal.SIGINT, lambda *_: app.quit())

    orb = Orb()
    orb.show()

    tray = Tray(app, orb)
    tray.show()

    # Temporary: clicking the orb steps through its looks so we can see them.
    # Later steps replace this with real listening.
    orb.clicked.connect(orb.next_state)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
