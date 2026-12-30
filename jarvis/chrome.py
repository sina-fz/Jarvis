"""Opens web pages in Chrome, in front of your other windows, and closes tabs.

Tabs are found the way screen readers find them. Only Chrome's own tab bar is used, never
what's inside a page, so a web page can't pretend to be a tab.
"""

import os
import threading
import time
import winreg
from typing import NamedTuple

from jarvis import windows

LOCATION = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"  # where Windows keeps it
WAIT_SECONDS = 8  # Chrome can take a while to start
CLOSE_SECONDS = 2
MOST_REMEMBERED = 20

_opened = []  # (tab's id, kind) of the pages Jarvis opened, the newest last
_lock = threading.Lock()


class Tab(NamedTuple):
    id: tuple
    name: str
    showing: bool  # the one you see in its window
    window: int
    element: object  # Windows's handle on the tab itself


def open_page(address, kind=None):
    """Open a web page in Chrome, or in the usual browser if Chrome isn't installed.

    kind is a word that's in the page's title, such as Calendar. Jarvis closes the page of that
    kind it opened before, unless you've gone somewhere else in that tab.
    """
    titles = _titles()
    ids = {tab.id for tab in tabs()}
    try:
        os.startfile(winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, LOCATION), "open", address)
    except OSError:
        os.startfile(address)
        return
    threading.Thread(target=_follow_up, args=(titles, ids, kind), daemon=True).start()


def last_opened():
    """The id of the newest page Jarvis opened, or None."""
    with _lock:
        return _opened[-1][0] if _opened else None


def forget(id):
    with _lock:
        _opened[:] = [page for page in _opened if page[0] != id]


def tabs():
    """All of Chrome's tabs, those in the front window first."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()  # Windows needs this before it answers questions about other apps
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as ui

    reader = comtypes.client.CreateObject(ui.CUIAutomation8, interface=ui.IUIAutomation2)
    reader.ConnectionTimeout, reader.TransactionTimeout = 2000, 4000  # in case Chrome is stuck
    found = []
    for window in _titles():
        try:
            chrome = reader.ElementFromHandle(window)
            for element in _find(reader, chrome, ui.UIA_TabItemControlTypeId, ui):
                showing = element.GetCurrentPropertyValue(ui.UIA_SelectionItemIsSelectedPropertyId)
                found.append(Tab(tuple(element.GetRuntimeId()), element.CurrentName, bool(showing), window, element))
        except comtypes.COMError:
            continue  # it was closed just now
    return found


def close(tab):
    """Close a tab. Returns whether it's gone."""
    import comtypes

    try:
        if not _press_close(tab):
            # A narrow tab only has the button while it's showing
            _pattern(tab.element, "SelectionItem").Select()
            time.sleep(0.3)
            if not _press_close(tab):
                return False
    except comtypes.COMError:
        pass  # it was closed just now, which is checked below
    give_up = time.monotonic() + CLOSE_SECONDS
    while time.monotonic() < give_up:
        if tab.id not in {other.id for other in tabs()}:
            forget(tab.id)
            return True
        time.sleep(0.1)
    return False


def _press_close(tab):
    import comtypes.client
    from comtypes.gen import UIAutomationClient as ui

    reader = comtypes.client.CreateObject(ui.CUIAutomation8, interface=ui.IUIAutomation2)
    for button in _find(reader, tab.element, ui.UIA_ButtonControlTypeId, ui):
        if "Close" in button.CurrentClassName:
            _pattern(button, "Invoke").Invoke()
            return True
    return False


def _find(reader, element, kind, ui):
    """Every part of this kind inside, without ever looking inside a web page."""
    walker = reader.ControlViewWalker
    part = walker.GetFirstChildElement(element)
    while part:
        found = part.CurrentControlType
        if found == kind:
            yield part
        elif found != ui.UIA_DocumentControlTypeId:
            yield from _find(reader, part, kind, ui)
        part = walker.GetNextSiblingElement(part)


def _pattern(element, name):
    from comtypes.gen import UIAutomationClient as ui

    pattern = element.GetCurrentPattern(getattr(ui, f"UIA_{name}PatternId"))
    return pattern.QueryInterface(getattr(ui, f"IUIAutomation{name}Pattern"))


def _follow_up(titles, ids, kind):
    """Windows opens the page behind what you're using, so wait for it, lift it up and remember it."""
    give_up = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < give_up:
        time.sleep(0.1)
        # The title changes as soon as the new tab is there
        changed = [window for window, title in _titles().items() if titles.get(window) != title]
        if changed:
            windows.bring_back(changed[0])
            break
    now = tabs()
    new = [tab.id for tab in now if tab.id not in ids]
    if len(new) != 1:  # not sure which one it is, so don't risk closing the wrong one later
        return
    with _lock:
        old = [id for id, other in _opened if kind and other == kind]
        _opened.append((new[0], kind))
        del _opened[:-MOST_REMEMBERED]
    for tab in now:
        if tab.id in old and kind in tab.name:
            close(tab)


def _titles():
    """Chrome's windows and their titles, the front one first."""
    return {window.handle: window.title for window in windows.open_windows() if window.program == "chrome"}
