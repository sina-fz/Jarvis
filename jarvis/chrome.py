"""Opens web pages in Chrome, in front of your other windows."""

import ctypes
import os
import threading
import time
import winreg
from ctypes import wintypes

LOCATION = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"  # where Windows keeps it
WAIT_SECONDS = 8  # Chrome can take a while to start

# Numbers from the Windows documentation
TOPMOST, NOT_TOPMOST = -1, -2
LEAVE_THE_REST = 0x0001 | 0x0002 | 0x0010 | 0x4000  # don't resize, move or select it, and don't wait
RESTORE = 9
READ_NAME = 0x1000

_user32 = ctypes.WinDLL("user32")
_kernel32 = ctypes.WinDLL("kernel32")
_EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_EACH, wintypes.LPARAM]
_user32.IsWindowVisible.argtypes = _user32.IsIconic.argtypes = [wintypes.HWND]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]
_user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, wintypes.LPDWORD,
]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def open_page(address):
    """Open a web page in Chrome, or in the usual browser if Chrome isn't installed."""
    before = _windows()
    try:
        os.startfile(winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, LOCATION), "open", address)
    except OSError:
        os.startfile(address)
        return
    threading.Thread(target=_bring_to_front, args=(before,), daemon=True).start()


def _bring_to_front(before):
    """Windows opens the page behind what you're using, so wait for it and lift it up."""
    give_up = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < give_up:
        time.sleep(0.1)
        now = _windows()
        # The title changes as soon as the new tab is there
        changed = [window for window, title in now.items() if before.get(window) != title]
        if changed:
            _lift(changed[0])
            return


def _lift(window):
    """Put a window on top. What you type still goes where it was going."""
    if _user32.IsIconic(window):
        _user32.ShowWindowAsync(window, RESTORE)
    _user32.SetWindowPos(window, TOPMOST, 0, 0, 0, 0, LEAVE_THE_REST)
    _user32.SetWindowPos(window, NOT_TOPMOST, 0, 0, 0, 0, LEAVE_THE_REST)  # or it would stay there


def _windows():
    """Chrome's windows and their titles, the front one first."""
    found = {}

    def look(window, _):
        if _user32.IsWindowVisible(window) and _program(window) == "chrome.exe":
            title = ctypes.create_unicode_buffer(512)
            _user32.GetWindowTextW(window, title, len(title))
            if title.value:  # the rest are menus and other small pieces
                found[window] = title.value
        return True

    _user32.EnumWindows(_EACH(look), 0)
    return found


def _program(window):
    number = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(window, number)
    process = _kernel32.OpenProcess(READ_NAME, False, number)
    if not process:
        return ""
    path = ctypes.create_unicode_buffer(1024)
    length = wintypes.DWORD(len(path))
    _kernel32.QueryFullProcessImageNameW(process, 0, path, length)
    _kernel32.CloseHandle(process)
    return os.path.basename(path.value).lower()
