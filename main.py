"""Starts Jarvis: creates each part, connects them, then keeps them running."""

import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from jarvis.assistant import Assistant
from jarvis.brain import Brain
from jarvis.caption import Caption
from jarvis.echo import EchoRemover
from jarvis.hotkey import Hotkey
from jarvis.listener import Listener
from jarvis.orb import Orb
from jarvis.speaker import Speaker
from jarvis.transcriber import Transcriber
from jarvis.tray import Tray


def main():
    if sys.stdout:  # don't crash if the terminal can't show a character
        sys.stdout.reconfigure(errors="replace")

    app = QApplication(sys.argv)
    # Hiding the orb should not quit Jarvis. Only the tray's Quit does that.
    app.setQuitOnLastWindowClosed(False)

    orb = Orb()
    echo = EchoRemover()
    speaker = Speaker(echo)
    brain = Brain()
    assistant = Assistant(orb, Caption(orb), Listener(echo), Transcriber(), speaker, brain)
    orb.clicked.connect(assistant.on_click)

    tray = Tray(app, orb)
    tray.toggled.connect(assistant.toggle)
    tray.show()

    # Make Ctrl+C in the terminal close Jarvis too.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    # Python only notices Ctrl+C while running Python code, so run a little of it regularly.
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(250)

    hotkey = Hotkey()
    hotkey.pressed.connect(assistant.toggle)
    if hotkey.register():
        print("Jarvis is running. Press Ctrl+Alt+J to bring it up or send it away.", flush=True)
    else:
        print("Another program is using Ctrl+Alt+J. Use the tray icon instead.", flush=True)

    exit_code = app.exec()
    hotkey.unregister()
    speaker.stop()
    brain.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
