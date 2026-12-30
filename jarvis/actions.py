"""The things Jarvis can do on this computer.

Claude never gets to run commands. It can only ask for the actions in this file, and each
one checks what it was given first. Nothing here can delete, send or buy anything.
"""

import ctypes
import difflib
import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from jarvis import chrome

SEARCH_PAGES = {
    "google": "https://www.google.com/search?q=",
    "youtube": "https://www.youtube.com/results?search_query=",
    "maps": "https://www.google.com/maps/search/",
}
CALENDAR_PAGE = "https://calendar.google.com/calendar/r"
CALENDAR_VIEWS = ("day", "week", "month")
MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}  # Windows key codes
VOLUME_STEP = 10

# Files that are safe to open. Anything else, like a program, is only shown in its folder.
SAFE_FILES = set(
    ".pdf .txt .md .rtf .csv .doc .docx .odt .xls .xlsx .ods .ppt .pptx .odp "
    ".jpg .jpeg .png .gif .bmp .webp .heic .tif .tiff "
    ".mp3 .wav .m4a .flac .ogg .mp4 .mov .mkv .avi .webm".split()
)
SKIP_FOLDERS = {"node_modules", "venv", "env", "__pycache__", "site-packages", "appdata"}
MAX_RESULTS = 8
SEARCH_SECONDS = 6

# Shortcuts in the Start menu that aren't really apps, or that remove or reset things
NOT_APPS = re.compile(r"\b(?:un-?install|remove|reset|repair)", re.IGNORECASE)
NOT_APP_IDS = re.compile(r"^[a-z]+://|unins\w*\.exe$|\.(?:pdf|html?|txt|chm|url|md|rtf)$", re.IGNORECASE)
NICKNAMES = {"vs code": "visual studio code", "vscode": "visual studio code"}


class ActionError(Exception):
    """Something couldn't be done. The message is for Claude to pass on to you."""


# Apps

_apps = {}  # name -> the ID Windows uses to open it
_apps_lock = threading.Lock()


def load_apps():
    """Read the list of apps in the Start menu."""
    command = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    with _apps_lock:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True, encoding="utf-8", timeout=30, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        found = keep_apps(json.loads(result.stdout))
        _apps.clear()
        _apps.update(found)


def keep_apps(entries):
    return {
        entry["Name"]: entry["AppID"]
        for entry in entries
        if not NOT_APPS.search(entry["Name"]) and not NOT_APP_IDS.search(entry["AppID"])
    }


def match_app(wanted, names):
    """Find the app that was meant. Returns (name, None), or (None, similar names)."""
    wanted = " ".join(_words(wanted))
    wanted = NICKNAMES.get(wanted, wanted)
    cleaned = {name: " ".join(_words(name)) for name in names}
    for name, clean in cleaned.items():
        if clean == wanted:
            return name, None

    # Next best: names with all the words you said and the fewest extra ones
    words = set(wanted.split())
    extra = {name: len(clean.split()) for name, clean in cleaned.items() if words and words <= set(clean.split())}
    if extra:
        best = [name for name in extra if extra[name] == min(extra.values())]
        return (best[0], None) if len(best) == 1 else (None, sorted(extra, key=extra.get)[:MAX_RESULTS])

    # Maybe it was misheard, so suggest names that are spelled alike
    close = difflib.get_close_matches(wanted, cleaned.values(), n=4, cutoff=0.6)
    return None, [name for name in cleaned if cleaned[name] in close]


def open_app(name):
    match, similar = match_app(name, _apps_now())
    if not match:  # it may have been installed a moment ago
        load_apps()
        match, similar = match_app(name, _apps_now())
    if match:
        os.startfile(f"shell:AppsFolder\\{_apps_now()[match]}")
        return f"Opened {match}."
    if similar:
        raise ActionError(f"No single match for {name!r}. Similar apps: {', '.join(similar)}.")
    raise ActionError(f"No installed app is called {name!r}.")


def _apps_now():
    with _apps_lock:  # waits if the list is still loading
        return dict(_apps)


# Websites

def check_address(address):
    """Only allow normal web pages. Other kinds of links can start programs."""
    address = address.strip()
    if "://" not in address:
        address = "https://" + address
    try:
        parts = urlsplit(address)
        host = parts.hostname or ""
        parts.port  # raises an error if it isn't a number
    except ValueError:
        host = ""
    if (
        not host
        or parts.scheme not in ("http", "https")
        or parts.username is not None
        or not re.fullmatch(r"localhost|[\w-]+(?:\.[\w-]+)+", host)
        or re.search(r"[\s\\\"<>\x00-\x1f]", address)
    ):
        raise ActionError(f"{address!r} isn't a normal web address.")
    return address


def open_website(address):
    address = check_address(address)
    chrome.open_page(address)
    return f"Opened {address} in the browser."


def search_in_browser(site, words):
    if site not in SEARCH_PAGES:
        raise ActionError(f"I can only search on {', '.join(SEARCH_PAGES)}.")
    chrome.open_page(SEARCH_PAGES[site] + quote_plus(words))
    return f"Opened a {site} search for {words!r} in the browser. You can't see the results."


def show_calendar(view, day):
    if view not in CALENDAR_VIEWS:
        raise ActionError(f"The view has to be one of these: {', '.join(CALENDAR_VIEWS)}.")
    try:
        day = date.fromisoformat(day)
    except ValueError:
        raise ActionError(f"{day!r} isn't a date like 2027-01-31.") from None
    chrome.open_page(f"{CALENDAR_PAGE}/{view}/{day.year}/{day.month}/{day.day}")
    shown = f"{day:%A, %B} {day.day}, {day.year}"
    return f"The {view} with {shown} is on the screen." if view != "day" else f"{shown} is on the screen."


# Sound

def change_volume(change, level=None):
    import comtypes
    from pycaw.utils import AudioUtilities

    comtypes.CoInitialize()  # Windows needs this before using its sound controls
    speakers = AudioUtilities.GetSpeakers()
    if change in ("mute", "unmute"):
        speakers.EndpointVolume.SetMute(change == "mute", None)
        return "Muted." if change == "mute" else "Unmuted."
    if change == "set":
        if level is None:
            raise ActionError("Say which level to set, from 0 to 100.")
    elif change in ("up", "down"):
        level = speakers.volume_percent + (VOLUME_STEP if change == "up" else -VOLUME_STEP)
    else:
        raise ActionError(f"I don't know how to change the volume by {change!r}.")
    speakers.volume_percent = level
    return f"The volume is now {round(speakers.volume_percent)} percent."


def press_media_key(key):
    if key not in MEDIA_KEYS:
        raise ActionError(f"There's no media key called {key!r}.")
    ctypes.windll.user32.keybd_event(MEDIA_KEYS[key], 0, 0, 0)  # press
    ctypes.windll.user32.keybd_event(MEDIA_KEYS[key], 0, 2, 0)  # let go
    return f"Pressed the {key} key. Whatever is playing decides what happens."


# Files

_found = {}  # number -> path, for files found in this conversation


def forget_files():
    _found.clear()


def find_files(name):
    """Search by name only, so nothing gets opened, read or downloaded."""
    words = _words(name)
    if not words:
        raise ActionError("Say at least one word from the file's name.")
    matches, complete = _search(words)
    if not matches:
        return "Nothing found with all of those words in its name." + ("" if complete else " I ran out of time.")
    # Closest names first, and newer files before older ones
    matches.sort(key=lambda path: (len(_words(path.stem)), -_changed(path)))
    lines = []
    for path in matches[:MAX_RESULTS]:
        number = len(_found) + 1
        _found[number] = path
        changed = time.strftime("%B %d, %Y", time.localtime(_changed(path)))
        kind = "folder" if path.is_dir() else "file"
        lines.append(f"{number}. {kind} {path.name!r}, inside {path.parent.name!r}, changed {changed}")
    more = f"\n{len(matches) - MAX_RESULTS} more matched." if len(matches) > MAX_RESULTS else ""
    return "\n".join(lines) + more


def open_file(number):
    path = _found.get(number)
    if not path:
        raise ActionError("Use find_files first, then give one of its numbers.")
    if not path.exists():
        raise ActionError(f"{path.name} isn't there anymore.")
    if path.is_dir() or path.suffix.lower() in SAFE_FILES:
        os.startfile(path)
        return f"Opened {path.name}."
    subprocess.Popen(f'explorer /select,"{path}"')
    return f"I don't open that type of file, so I showed {path.name} in its folder instead."


def _search(words):
    """Look through your folders. Returns the matches, and whether there was time to finish."""
    matches, stop_at = [], time.monotonic() + SEARCH_SECONDS
    for top in _your_folders():
        for folder, folders, files in os.walk(top):
            if time.monotonic() > stop_at:
                return matches, False
            folders[:] = [f for f in folders if not f.startswith((".", "$")) and f.lower() not in SKIP_FOLDERS]
            for name in folders + files:
                lower = name.lower()
                if all(word in lower for word in words):
                    matches.append(Path(folder, name))
    return matches, True


def _your_folders():
    """Desktop, Documents and so on, wherever Windows keeps them, plus OneDrive."""
    ids = (
        "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",  # Desktop
        "FDD39AD0-238F-46AF-ADB4-6C85480369C7",  # Documents
        "374DE290-123F-4565-9164-39C4925E467B",  # Downloads
        "33E28130-4E1E-4676-835A-98395C3BC3BB",  # Pictures
        "4BD8D571-6D19-48D3-BE97-422220080E43",  # Music
        "18989B1D-99B5-455B-841C-AB7C74E4DDFC",  # Videos
    )
    folders = [Path(os.environ["OneDrive"])] if os.environ.get("OneDrive") else []
    for folder_id in ids:
        place = ctypes.c_wchar_p()
        guid = ctypes.c_char_p(uuid.UUID(folder_id).bytes_le)
        if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(place)) == 0:
            folder = Path(place.value)
            if not any(folder.is_relative_to(other) for other in folders):  # don't search twice
                folders.append(folder)
    return folders


def _changed(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _words(text):
    return re.findall(r"[^\W_]+", text.lower())
