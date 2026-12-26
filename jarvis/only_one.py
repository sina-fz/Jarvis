"""Makes sure only one Jarvis runs at a time. Opening it again brings up the one that's running."""

import ctypes
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

ERROR_ALREADY_EXISTS = 183
FOREVER = 0xFFFFFFFF

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


class OnlyOne(QObject):
    """A doorbell shared by every Jarvis. Windows removes it when the last one closes."""

    rang = Signal()  # somebody opened Jarvis again

    def __init__(self, name="Jarvis voice assistant"):
        super().__init__()
        self._leaving = False
        self._bell = kernel32.CreateEventW(None, False, False, f"Local\\{name}")
        self.is_first = ctypes.get_last_error() != ERROR_ALREADY_EXISTS
        if self.is_first:
            threading.Thread(target=self._answer, daemon=True).start()

    def ring(self):
        """Tell the Jarvis that's already running to come up."""
        kernel32.SetEvent(self._bell)

    def leave(self):
        """Make room for a new Jarvis, even while this one is still closing."""
        self._leaving = True
        self.ring()

    def _answer(self):
        while kernel32.WaitForSingleObject(self._bell, FOREVER) == 0:  # 0 means it rang
            if self._leaving:
                kernel32.CloseHandle(self._bell)
                return
            self.rang.emit()
