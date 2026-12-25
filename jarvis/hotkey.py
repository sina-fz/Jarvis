"""Tells Jarvis when Ctrl+Alt+J is pressed, in any app."""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
WM_HOTKEY = 0x0312
KEY = ord("J")
HOTKEY_ID = 1

user32 = ctypes.WinDLL("user32", use_last_error=True)


class _Filter(QAbstractNativeEventFilter):
    """Watches the raw messages Windows sends us for the hotkey one."""

    def __init__(self, on_hotkey):
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._on_hotkey()
                return True, 0
        return False, 0


class Hotkey(QObject):
    pressed = Signal()

    def __init__(self):
        super().__init__()
        self._filter = _Filter(self.pressed.emit)
        QCoreApplication.instance().installNativeEventFilter(self._filter)

    def register(self):
        """Claim the hotkey. Returns False if another program already has it."""
        modifiers = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
        return bool(user32.RegisterHotKey(None, HOTKEY_ID, modifiers, KEY))

    def unregister(self):
        user32.UnregisterHotKey(None, HOTKEY_ID)
