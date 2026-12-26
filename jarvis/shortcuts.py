"""The two shortcuts that open Jarvis without a terminal. Both are off until you tick them.

START_MENU  lets you find Jarvis in the Start menu, like any other app
STARTUP     is opened by Windows each time you sign in

They're ordinary files, so deleting one does the same as unticking it.
"""

import os
import sys
import winreg
from pathlib import Path

from jarvis.models import MODEL_FOLDER

MAIN = Path(__file__).resolve().parent.parent / "main.py"
ICON = MODEL_FOLDER.parent / "jarvis.ico"
HIDDEN = "--hidden"  # start without showing the orb, so the microphone stays off

PROGRAMS = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
START_MENU = PROGRAMS / "Jarvis.lnk"
STARTUP = PROGRAMS / "Startup" / "Jarvis.lnk"

# Task Manager can switch startup shortcuts off too, and Windows keeps that choice here.
SWITCHES = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"


def is_on(shortcut):
    return shortcut.exists() and not (shortcut == STARTUP and _switched_off())


def turn_on(shortcut, icon):
    from comtypes import CoInitialize
    from comtypes.client import CreateObject
    from comtypes.persist import IPersistFile
    from comtypes.shelllink import IShellLinkW, ShellLink

    ICON.parent.mkdir(parents=True, exist_ok=True)
    icon.pixmap(64, 64).save(str(ICON), "ICO")

    CoInitialize()  # Windows needs this before making shortcuts
    link = CreateObject(ShellLink, interface=IShellLinkW)
    # pythonw is Python without a terminal window
    link.SetPath(str(Path(sys.executable).with_name("pythonw.exe")))
    link.SetArguments(f'"{MAIN}" {HIDDEN}' if shortcut == STARTUP else f'"{MAIN}"')
    link.SetWorkingDirectory(str(MAIN.parent))
    link.SetIconLocation(str(ICON), 0)
    link.SetDescription("Jarvis, your voice assistant")
    link.QueryInterface(IPersistFile).Save(str(shortcut), True)
    if shortcut == STARTUP and _switched_off():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SWITCHES, access=winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, shortcut.name)


def turn_off(shortcut):
    shortcut.unlink(missing_ok=True)


def _switched_off():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SWITCHES) as key:
            return winreg.QueryValueEx(key, STARTUP.name)[0][0] % 2 == 1  # odd means off
    except (OSError, IndexError, TypeError):  # there's no choice saved, so it's on
        return False
