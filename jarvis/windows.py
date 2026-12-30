"""Finds the windows of your open apps, and moves them to the front, down or to full size."""

import ctypes
import os
import re
from ctypes import wintypes
from typing import NamedTuple

# Numbers from the Windows documentation
NORMAL, MAXIMIZE, MINIMIZE, RESTORE = 1, 3, 6, 9  # restore goes back to how it was before minimizing
TOPMOST, NOT_TOPMOST = -1, -2
LEAVE_THE_REST = 0x0001 | 0x0002 | 0x0010 | 0x4000  # don't resize, move or select it, and don't wait
STYLE, NOT_AN_APP = -20, 0x0080 | 0x08000000  # small tools and overlays, like Jarvis's own orb
CLOAKED = 14  # "visible" to Windows, but not on the screen
READ_NAME = 0x1000
DESKTOP = ("Progman", "WorkerW")
KEY_DOWN, KEY_UP, ESCAPE = 0x0100, 0x0101, 0x1B

_user32 = ctypes.WinDLL("user32")
_kernel32 = ctypes.WinDLL("kernel32")
_dwmapi = ctypes.WinDLL("dwmapi")
_EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_EACH, wintypes.LPARAM]
_user32.EnumChildWindows.argtypes = [wintypes.HWND, _EACH, wintypes.LPARAM]
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
for _name in ("IsWindowVisible", "IsIconic", "IsZoomed"):
    getattr(_user32, _name).argtypes = [wintypes.HWND]
for _name in ("GetWindowTextW", "GetClassNameW"):
    getattr(_user32, _name).argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowLongW.argtypes = _user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
_dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD]
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, wintypes.LPDWORD,
]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class Window(NamedTuple):
    handle: int
    program: str  # such as chrome
    title: str

    @property
    def app(self):
        """The app's name, which most apps put at the end of the title."""
        return re.split(r"\s[-\u2013\u2014|]\s", self.title)[-1].strip()


def open_windows():
    """The windows of your apps, the front one first."""
    found = []

    def look(handle, _):
        if _is_app(handle) and (title := _text(_user32.GetWindowTextW, handle)):
            found.append(Window(handle, _program(handle), title))
        return True

    _user32.EnumWindows(_EACH(look), 0)
    return found


def windows_of(app):
    """An app's windows. Its program or its name counts more than a word somewhere in a title."""
    wanted = _squash(app)
    if not wanted:
        return []
    windows = open_windows()
    for part in ("program", "app", "title"):
        if found := [window for window in windows if wanted in _squash(getattr(window, part))]:
            return found
    return []


def bring_back(handle):
    """Show a window in front, even if it was minimized."""
    if is_minimized(handle):
        _user32.ShowWindowAsync(handle, RESTORE)
    lift(handle)


def lift(handle):
    """Put a window on top. What you type still goes where it was going."""
    _user32.SetWindowPos(handle, TOPMOST, 0, 0, 0, 0, LEAVE_THE_REST)
    _user32.SetWindowPos(handle, NOT_TOPMOST, 0, 0, 0, 0, LEAVE_THE_REST)  # or it would stay there


def change_size(handle, size):
    """size is NORMAL, MAXIMIZE or MINIMIZE."""
    _user32.ShowWindowAsync(handle, size)


def is_minimized(handle):
    return bool(_user32.IsIconic(handle))


def is_maximized(handle):
    return bool(_user32.IsZoomed(handle))


def popups_of(handle):
    """The small windows an app has open next to this one, such as menus."""
    found, owner = [], _owner(handle)

    def look(other, _):
        if other != handle and _user32.IsWindowVisible(other) and _owner(other) == owner:
            found.append(other)
        return True

    _user32.EnumWindows(_EACH(look), 0)
    return found


def press_escape(handle):
    """Press Escape in one window only, whichever one you're typing in."""
    parts = [handle]
    _user32.EnumChildWindows(handle, _EACH(lambda part, _: parts.append(part) or True), 0)
    for part in parts:
        _user32.PostMessageW(part, KEY_DOWN, ESCAPE, 1)
        _user32.PostMessageW(part, KEY_UP, ESCAPE, 1)


def _is_app(handle):
    if not _user32.IsWindowVisible(handle) or _user32.GetWindowLongW(handle, STYLE) & NOT_AN_APP:
        return False
    cloaked = wintypes.DWORD()
    _dwmapi.DwmGetWindowAttribute(handle, CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    if cloaked.value or _owner(handle) == os.getpid():
        return False
    return _text(_user32.GetClassNameW, handle) not in DESKTOP


def _text(read, handle):
    text = ctypes.create_unicode_buffer(512)
    read(handle, text, len(text))
    return text.value


def _owner(handle):
    number = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(handle, number)
    return number.value


def _program(handle):
    process = _kernel32.OpenProcess(READ_NAME, False, _owner(handle))
    if not process:
        return ""
    path = ctypes.create_unicode_buffer(1024)
    length = wintypes.DWORD(len(path))
    _kernel32.QueryFullProcessImageNameW(process, 0, path, length)
    _kernel32.CloseHandle(process)
    return os.path.splitext(os.path.basename(path.value))[0].lower()


def _squash(text):
    return re.sub(r"[\W_]", "", text).lower()
