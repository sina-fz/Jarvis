"""Starts Jarvis: creates each part, connects them, then keeps them running."""

import os
import signal
import sys
import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from jarvis import music_volume
from jarvis.assistant import Assistant
from jarvis.brain import Brain
from jarvis.caption import Caption
from jarvis.echo import EchoRemover
from jarvis.hotkey import Hotkey
from jarvis.listener import Listener
from jarvis.only_one import OnlyOne
from jarvis.orb import Orb
from jarvis.problems import use_file_without_terminal
from jarvis.shortcuts import HIDDEN
from jarvis.speaker import Speaker
from jarvis.transcriber import Transcriber
from jarvis.tray import Tray

QUIT_SECONDS = 10  # if closing takes longer than this, something is stuck, so close anyway


def main():
    if sys.stdout:  # don't crash if the terminal can't show a character
        sys.stdout.reconfigure(errors="replace")
    use_file_without_terminal()
    hidden = HIDDEN in sys.argv

    app = QApplication(sys.argv)
    only_one = OnlyOne()
    if not only_one.is_first:
        print("Jarvis is already running.", flush=True)
        if not hidden:
            only_one.ring()
        return 0
    # Hiding the orb should not quit Jarvis. Only the tray's Quit does that.
    app.setQuitOnLastWindowClosed(False)

    music_volume.bring_back()  # in case Jarvis was stopped last time while the music was silent

    orb = Orb()
    echo = EchoRemover()
    speaker = Speaker(echo)
    brain = Brain()
    assistant = Assistant(orb, Caption(orb), Listener(echo), Transcriber(), speaker, brain)
    orb.clicked.connect(assistant.on_click)

    tray = Tray(app, orb)
    tray.toggled.connect(assistant.toggle)
    tray.show()
    only_one.rang.connect(assistant.come_up)

    # Make Ctrl+C in the terminal close Jarvis too.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    # Python only notices Ctrl+C while running Python code, so run a little of it regularly.
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    if sys.stdout:
        heartbeat.start(250)

    hotkey = Hotkey()
    hotkey.pressed.connect(assistant.toggle)
    if hotkey.register():
        print("Jarvis is running. Press Ctrl+Alt+J to bring it up or send it away.", flush=True)
    else:
        tray.tell("Another program is using Ctrl+Alt+J. Right-click this icon instead.")
    if not hidden:
        assistant.come_up()

    exit_code = app.exec()
    stuck = threading.Timer(QUIT_SECONDS, os._exit, [1])
    stuck.daemon = True
    stuck.start()
    # Turn the microphone off and disappear at once, because the rest can take a few seconds.
    if assistant.mode != "away":
        assistant.toggle()
    tray.hide()
    hotkey.unregister()
    only_one.leave()
    brain.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
