"""Plays Apple Music by pressing the buttons in its app, because Apple gives Windows no other way.

It only presses the few buttons named in this file, so it can't delete or remove anything. Music
that isn't in your library is looked up in Apple's public search, which doesn't know who's asking.
"""

import ctypes
import difflib
import json
import os
import random
import re
import ssl
import threading
import time
import unicodedata
from functools import wraps
from typing import NamedTuple
from urllib.parse import urlencode
from urllib.request import urlopen

from jarvis import actions, music_volume, windows
from jarvis.actions import ActionError

APP, PROGRAM = "Apple Music", "applemusic"
APPLE = "https://itunes.apple.com/"  # Apple's free search, the same for everyone
KINDS = {"song": "song", "album": "album", "artist": "musicArtist"}  # our words, and Apple's
# Where each kind is in the app's sidebar, and the title of that page
LIBRARY = {
    "song": ("Sidebar_Library_Songs", "Songs"),
    "album": ("Sidebar_Library_Albums", "Albums"),
    "artist": ("Sidebar_Library_Artists", "Artists"),
    "playlist": ("Sidebar_AllPlaylists", "All Playlists"),
    "whole_library": ("Sidebar_Library_Songs", "Songs"),
}
# The only things Jarvis may choose from the app's menus
WHEN = {"now": "Play \u201c", "next": "Play Next", "last": "Add to Queue"}
MISSING = "Item Not Available"  # the title of the page for music that isn't there
NOT_THE_PAGE = ("PaneRoot", "TransportBar", "NavigationViewBackButton")  # the sidebar and the player
# Versions nobody means unless they say so: copies by someone else, and other recordings
COPIES = re.compile(r"karaoke|tribute|originally performed|in the style of|lullaby|kidz bop|instrumental|8.bit", re.I)
OTHERS = re.compile(r"\b(?:live|remix|acoustic|sped up|slowed|demo|edit|commentary|reimagined|stripped)\b", re.I)

# Extra words in a title, such as "(feat. Drake)"
_BRACKETS = re.compile(r"\(.*?\)|\[.*?\]| - (?:single|ep)$", re.I)
# What comes after the title in a row of a list
_ROW_DETAILS = re.compile(r" Explicit\b| \d+:\d\d\b| \d+ (?:hours?|minutes?|seconds?)\b")

START_SECONDS = 25  # how long to wait for the app to start
PAGE_SECONDS = 10  # for a page to open
MENU_SECONDS = 6  # for a menu to open
PLAY_SECONDS = 15  # and for the music to start
SAME_SONG_SECONDS = 8  # if it still shows the old song after this long, that's the one that's playing
CLOSE_ENOUGH = 0.6  # 0 to 1: how alike a name has to be to count as the one you meant
MOST_NAMES = 20

_doing = threading.local()  # each conversation does its actions on a thread of its own


def stop_when(is_cancelled):
    """What this thread does next stops as soon as is_cancelled() is true."""
    _doing.is_cancelled = is_cancelled


class Cancelled(ActionError):
    pass


def _check_cancelled():
    if getattr(_doing, "is_cancelled", bool)():
        raise Cancelled("Cancelled by the user.")


class Place(NamedTuple):
    """Where the app is, ready to press play."""
    title: str  # what it is
    expected: str = ""  # what has to show up in the player once it plays
    row: object = None  # for a song, its row on the page


class Item(NamedTuple):
    """Something in Apple's search."""
    title: str
    artist: str
    link: str
    track: int | None = None  # its number on the album

    def __str__(self):
        return f"{self.title!r} by {self.artist}" if self.title != self.artist else self.title


def _explain_problems(action):
    """If the app doesn't answer, say that instead of a code."""
    @wraps(action)
    def run(*args, **details):
        import comtypes

        try:
            return action(*args, **details)
        except comtypes.COMError:
            raise ActionError("Apple Music didn't answer. It may be busy, so try once more.") from None
    return run


def _again_if_it_vanished(step):
    """The app redraws its pages now and then, so a button or row can vanish just before we use it."""
    import comtypes

    try:
        return step()
    except comtypes.COMError:
        time.sleep(1)
        return step()


# What's on the menu in tools.py

@_explain_problems
def play_music(kind, name="", artist="", when="now", shuffle=False, in_library=False):
    kind, name, artist = _check(kind, name, artist)
    if when not in WHEN:
        raise ActionError(f"It can play {', '.join(WHEN)}.")
    if when != "now" and kind in ("artist", "whole_library"):
        raise ActionError("Only a song, an album or a playlist can go in the queue. Ask which one.")
    before = windows.open_windows()[:1]
    app = _App()
    was_minimized = windows.is_minimized(app.window)
    place = _again_if_it_vanished(lambda: _go_to(app, kind, name, artist, in_library))
    if when == "now":
        old = app.song()
        if place.row:
            app.choose(app.find_button("More", place.row), "now", place.expected)
        else:
            _again_if_it_vanished(
                lambda: app.press(shuffle and app.find_button("Shuffle") or app.find_button("Play")))
        song = app.wait_for_music(old, place.expected)
        app.clear_filter()
        return f"Playing now: {song}. This conversation ends after your reply, so don't ask anything."
    app.choose(app.find_button("More", place.row), when, place.expected or place.title)
    app.clear_filter()
    # You only wanted it in the queue, so give back what was on the screen
    if was_minimized:
        windows.change_size(app.window, windows.MINIMIZE)
    elif before and before[0].handle != app.window:
        windows.lift(before[0].handle)
    paused = "" if app.is_playing() else " The music is paused, so nothing plays until they start it."
    return (f"{place.title} plays next." if when == "next" else f"{place.title} is in the queue.") + paused


@_explain_problems
def show_music(kind, name="", artist="", in_library=False):
    kind, name, artist = _check(kind, name, artist, needs_name=not (in_library or kind == "playlist"))
    if kind == "artist" and in_library:
        kind, name, artist = "song", "", name  # their songs say more than the artist's page
    app = _App()
    if (in_library and kind == "song") or (not name and kind != "whole_library"):
        rows = app.search_library(kind, name or artist)
        rows = [row for row in rows if set(_words(artist)) <= set(_words(row.CachedName))]
        windows.bring_back(app.window)
        if not rows:
            raise ActionError(_not_in_library(kind, name, artist))
        names = "; ".join(row.CachedName for row in rows[:MOST_NAMES])
        return f"On the screen: {len(rows)}{'+' if len(rows) > 50 else ''} from their library. {names}"
    place = _again_if_it_vanished(lambda: _go_to(app, kind, name, artist, in_library))
    windows.bring_back(app.window)
    return f"{place.title} is on the screen in Apple Music."


@_explain_problems
def whats_playing():
    app = _App(start=False)
    song = app.song()
    if not song:
        return "Nothing is playing in Apple Music."
    page = ", ".join([text.CachedName for text in app.texts() if text.CachedName][:2])
    return f"{'Playing' if app.is_playing() else 'Paused'}: {song}. The page that's open: {page or 'unknown'}."


def _check(kind, name, artist, needs_name=True):
    name, artist = " ".join(name.split()), " ".join(artist.split())
    if kind not in LIBRARY:
        raise ActionError(f"It has to be one of these: {', '.join(LIBRARY)}.")
    if kind == "artist" or (kind == "song" and not name and artist and needs_name):
        kind, name, artist = "artist", name or artist, ""
    if needs_name and not name and kind != "whole_library":
        raise ActionError(f"Say the name of the {kind}.")
    return kind, name, artist


# Finding things

def _go_to(app, kind, name, artist, in_library):
    """Open the right page. Returns a Place."""
    if kind == "whole_library":
        rows = app.search_library(kind, "")
        if not rows:
            raise ActionError("Their library is empty.")
        row = random.choice(rows)
        return Place("their library", _title(row), row)
    if in_library or kind == "playlist":
        rows = app.search_library(kind, name)
        row = _best_row(rows, name, artist)
        if not row:
            app.clear_filter()
            raise ActionError(_not_in_library(kind, name, artist, app))
        if kind == "song":
            return Place(_title(row), _title(row), row)
        app.open_row(row, kind)
        # The player shows the song, artist and album, but not the playlist
        return Place(_title(row), "" if kind == "playlist" else name)

    found = _search_apple(kind, name, artist)
    if not found:
        raise ActionError(f"Apple Music has no {kind} like that. Ask if they meant something else.")
    app.open_link(found.link, found.title)
    if kind != "song":
        return Place(str(found), found.title)
    row = app.wait_for(lambda: _find_track(app.rows(), found), MENU_SECONDS)
    if not row:
        raise ActionError(f"I opened {found}, but couldn't find the song on its page.")
    return Place(found.title, found.title, row)


def _find_track(rows, song):
    """A song on its album's page. The search and the app don't always agree on "(feat. Drake)"."""
    plain = _BRACKETS.sub(" ", song.title)
    numbered = [row for row in rows if row.CachedName.startswith(f"Track {song.track} ")]
    return _best_row(numbered, plain, "") or _best_row(rows, song.title, "") or _best_row(rows, plain, "")


def _not_in_library(kind, name, artist, app=None):
    if kind == "playlist":
        names = "; ".join(row.CachedName for row in app.search_library(kind, "")[:MOST_NAMES]) if app else ""
        return f"They have no playlist called {name!r}." + (f" Theirs are: {names}." if names else "")
    found = _search_apple(kind, name or artist, artist if name else "")
    offer = f" But Apple Music has {found}. Ask if they want that one." if found else ""
    return f"That {kind} isn't in their library.{offer}"


def _best_row(rows, name, artist):
    """The row that fits best. A row is one line, such as "SICKO MODE Explicit 5:13 Travis Scott"."""
    wanted, by = _words(name), set(_words(artist))
    fits = []
    for place, row in enumerate(rows):
        title = _words(_title(row))
        if by <= set(_words(row.CachedName)) and set(wanted) <= set(title):
            fits.append((title != wanted, title[:len(wanted)] != wanted, len(title), place, row))
    return min(fits)[-1] if fits else None


def _title(row):
    return _ROW_DETAILS.split(re.sub(r"^Track \d+ ", "", row.CachedName))[0]


def _search_apple(kind, name, artist):
    """The closest match in everything Apple Music has, or None."""
    results = _ask_apple("search", term=f"{name} {artist}".strip(), media="music", entity=KINDS[kind], limit=25)
    label = {"song": "trackName", "album": "collectionName", "artist": "artistName"}[kind]
    scored = [(_likeness(result, result.get(label, ""), name, artist), -place, result)
              for place, result in enumerate(results)]
    score, _, best = max(scored, key=lambda entry: entry[:2], default=(0, 0, None))
    if score < CLOSE_ENOUGH:
        return None
    country = _country().lower()
    if kind == "artist":
        link = f"{country}/artist/{int(best['artistId'])}"
        return Item(best["artistName"], best["artistName"], link)
    album = _original_album(best)
    link = f"{country}/album/{int(album['collectionId'])}"
    return Item(best[label], best["artistName"], link, best.get("trackNumber"))


def _likeness(result, title, name, artist):
    wanted, full = " ".join(_words(name)), " ".join(_words(title))
    short = " ".join(_words(_BRACKETS.sub(" ", title)))
    score = max(difflib.SequenceMatcher(None, wanted, text).ratio() for text in (full, short))
    if set(wanted.split()) <= set(full.split()):
        score = max(score, 0.8)
    by = result.get("artistName", "")
    if artist and not set(_words(artist)) <= set(_words(by)):
        score -= 1 - difflib.SequenceMatcher(None, " ".join(_words(artist)), " ".join(_words(by))).ratio()
    everything = f"{title} {by} {result.get('collectionName', '')}"
    for versions, cost in ((COPIES, 0.5), (OTHERS, 0.2)):
        if versions.search(everything) and not versions.search(f"{name} {artist}"):
            score -= cost
    return score + 0.1 * (full == wanted)  # the plain version before a remix


def _original_album(result):
    """Apple's search only has the clean version of an explicit album, but the artist's list has both."""
    if result.get("collectionExplicitness") != "cleaned" and result.get("trackExplicitness") != "cleaned":
        return result
    for album in _ask_apple("lookup", id=result["artistId"], entity="album", limit=200):
        if album.get("collectionExplicitness") == "explicit" and (
            _words(album["collectionName"]) == _words(result["collectionName"])
        ):
            return album
    return result


def _ask_apple(page, **details):
    import certifi

    trusted = ssl.create_default_context(cafile=certifi.where())
    try:
        address = f"{APPLE}{page}?{urlencode({**details, 'country': _country()})}"
        with urlopen(address, timeout=8, context=trusted) as answer:
            return json.load(answer)["results"]
    except (OSError, ValueError, KeyError):
        raise ActionError("I couldn't reach Apple's music search. The internet may be down.") from None


def _country():
    """The country Windows is set to, such as CA, because every country has its own shop."""
    code = ctypes.create_unicode_buffer(8)
    ctypes.windll.kernel32.GetUserDefaultGeoName(code, len(code))
    return code.value if re.fullmatch("[A-Z]{2}", code.value) else "US"


def _words(text):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode() or text
    return re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", plain).lower())


# The app itself

class _App:
    """Apple Music's window, used the way screen readers use it."""

    def __init__(self, start=True):
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()  # Windows needs this before it answers questions about other apps
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as ui

        self._ui, self._com_error = ui, comtypes.COMError
        self._reader = comtypes.client.CreateObject(ui.CUIAutomation8, interface=ui.IUIAutomation2)
        self._reader.ConnectionTimeout, self._reader.TransactionTimeout = 5000, 12000  # it can freeze a while
        self._wanted = self._reader.CreateCacheRequest()  # read these at once, which is much faster
        self._wanted.AddProperty(ui.UIA_NamePropertyId)
        self._filtered = False
        self.window = self._find_window()
        if not self.window:
            if not start:
                raise ActionError("Apple Music isn't open.")
            actions.open_app(APP)
        if not self.wait_for(self._is_ready, START_SECONDS):
            raise ActionError("Apple Music is taking too long to open.")

    @staticmethod
    def _find_window():
        return next((window.handle for window in windows.open_windows() if window.program == PROGRAM), None)

    def _is_ready(self):
        self.window = self._find_window()
        if not self.window:
            return False
        self._whole = self._reader.ElementFromHandle(self.window)
        # Keep these, because looking through a big page for them is slow
        self._frame, self._player = self._part("NavView"), self._part("TransportBar")
        return self._frame and self._player

    # Reading it

    def is_playing(self):
        button = self._play_or_pause()
        return bool(button) and button.CurrentName == "Pause"  # it offers to pause, so it's playing

    def _play_or_pause(self):
        return self._part("TransportControl_PlayPauseStop", self._player)

    def song(self):
        """What's in the player, such as "SICKO MODE Travis Scott — ASTROWORLD"."""
        display = self._part("LCD", self._player)
        return display.CurrentName or "" if display else ""

    def texts(self):
        return self._all(self._ui.UIA_TextControlTypeId)

    def rows(self):
        return [row for row in self._all(self._ui.UIA_ListItemControlTypeId) if row.CachedName]

    def find_button(self, name, inside=None):
        """The first button with this name on the page, or in one row of it."""
        return self._named(self._ui.UIA_ButtonControlTypeId, name, inside)

    # Moving around

    def open_link(self, link, name):
        """Open a page by its link, and wait until it's really a new page."""
        old = self._page_id()

        def has_opened():
            page = self._page_id()
            if page:
                return page != old
            return self._has_text(MISSING) and MISSING

        for _ in range(2):  # when the app has only just started, it can miss the first one
            os.startfile(f"musics://music.apple.com/{link}")
            opened = self.wait_for(has_opened, PAGE_SECONDS)
            if opened:
                break
        if not opened or opened == MISSING:
            raise ActionError(f"Apple Music couldn't open {name!r}. It may not be available in their country.")

    def search_library(self, kind, words):
        """Go to a page of the library and filter it. Returns its rows."""
        place, title = LIBRARY[kind]
        sidebar = self._part(place)
        if not sidebar:
            raise ActionError("I can't see Apple Music's sidebar. Ask them to make its window wider.")
        self._pattern(sidebar, "SelectionItem").Select()
        if not self.wait_for(lambda: self._has_text(title) and self._part("FilterButton"), PAGE_SECONDS):
            raise ActionError("Apple Music didn't open their library.")
        self._filtered = True  # it may still be from before
        self.clear_filter()
        if words:
            self._filtered = True
            self._pattern(self._part("FilterButton"), "Toggle").Toggle()
            box = self.wait_for(lambda: self._part("FilterTextBox"), MENU_SECONDS)
            if not box:
                raise ActionError("I couldn't search their library.")
            self._pattern(box, "Value").SetValue(words)
            wanted = set(_words(words))
            self.wait_for(lambda: all(wanted <= set(_words(row.CachedName)) for row in self.rows()), 1.5)
        return self._settled_rows()

    def clear_filter(self):
        """Show the whole list again, if it was filtered."""
        button = self._filtered and self._part("FilterButton")
        self._filtered = False
        if button and self._pattern(button, "Toggle").CurrentToggleState:
            if box := self._part("FilterTextBox"):
                self._pattern(box, "Value").SetValue("")
            self._pattern(button, "Toggle").Toggle()

    def open_row(self, row, kind):
        """Open an album or playlist from a list, or pick an artist in it."""
        old = self._page_id()
        if kind != "artist":
            self._pattern(row, "Invoke").Invoke()
        else:
            self._pattern(row, "SelectionItem").Select()
            self.clear_filter()  # it hides some of the artist's albums
            time.sleep(0.5)
        # If the artist was picked already, nothing changes
        opened = self.wait_for(lambda: self._page_id() not in (None, old), 2 if kind == "artist" else PAGE_SECONDS)
        if not opened and not (kind == "artist" and self._page_id()):
            raise ActionError(f"Apple Music didn't open {row.CachedName!r}.")

    # Pressing things

    def press(self, button):
        if not button:
            raise ActionError("I couldn't find the play button on that page.")
        _check_cancelled()
        self._pattern(button, "Invoke").Invoke()

    def choose(self, more, when, title):
        """Open the menu of a song, album or playlist, and choose when to play it."""
        if windows.is_minimized(self.window):  # its menus don't open then
            windows.bring_back(self.window)
            self.wait_for(lambda: not windows.is_minimized(self.window), 2)
            time.sleep(0.5)

        def offered():
            """The menu, once it has what we want. It fills up bit by bit."""
            items = self._menu()
            return items if any(item.CachedName.startswith(WHEN[when]) for item in items) else None

        try:
            for _ in range(2):  # a page that's still loading can miss the first press
                self._close_menu()
                self.press(more)
                items = self.wait_for(offered, MENU_SECONDS)
                if items:
                    break
            else:
                raise ActionError("Apple Music doesn't offer that for this one.")
        except ActionError:
            self._close_menu()
            raise
        choices = [item for item in items if item.CachedName.startswith(WHEN[when])]
        # The menu says which song it's for, so check that it's the right one
        names = [_words(item.CachedName)[1:] for item in items if item.CachedName.startswith(WHEN["now"])]
        right = not names or set(_words(title)) & set(names[0])
        if len(choices) != 1 or not right or (when != "now" and choices[0].CachedName != WHEN[when]):
            self._close_menu()
            raise ActionError("Apple Music opened the menu of something else. Try once more.")
        self.press(choices[0])

    def wait_for_music(self, old, expected):
        """Wait until it really plays, and return what. old is what was in the player before."""
        wanted = set(_words(_BRACKETS.sub(" ", expected)))
        started_at = time.monotonic()
        silenced = False

        def has_started():
            nonlocal silenced
            if not self.is_playing():
                return None
            if not silenced:  # new music can come in at full volume, while Jarvis is still talking
                music_volume.keep_silent()
                silenced = True
            song = self.song()
            if "\u2014" not in song or not wanted <= set(_words(song)):  # it's still loading
                return None
            # For a moment it still shows the old song. But that can also be the one that's meant to play
            return (song != old or time.monotonic() - started_at > SAME_SONG_SECONDS) and song

        try:
            song = self.wait_for(has_started, PLAY_SECONDS)
        except Cancelled:  # but play was pressed already, so pause it once it starts
            stop_when(bool)
            if self.wait_for(self.is_playing, SAME_SONG_SECONDS):
                self._pattern(self._play_or_pause(), "Invoke").Invoke()
            raise
        music_volume.keep_silent()
        song = song or self.song()
        if not self.is_playing() or not song or (song == old and not wanted <= set(_words(song))):
            raise ActionError("I pressed play, but it didn't start. Ask them to check Apple Music.")
        return song  # if it isn't what was expected, Claude can see that

    # Small helpers

    def _menu(self):
        """What the open menu offers, or an empty list. Windows makes a menu a window of its own."""
        for popup in windows.popups_of(self.window):
            try:
                items = self._all(self._ui.UIA_MenuItemControlTypeId, self._reader.ElementFromHandle(popup))
            except self._com_error:
                continue  # it closed just now
            if items:
                return items
        return []

    def _close_menu(self):
        if self._menu():
            for popup in windows.popups_of(self.window):
                windows.press_escape(popup)
            self.wait_for(lambda: not self._menu(), 2)

    def _page(self):
        """The parts of the window that belong to the page."""
        walker, parts = self._reader.ControlViewWalker, []
        part = walker.GetFirstChildElement(self._frame)
        while part:
            if part.CurrentAutomationId not in NOT_THE_PAGE:
                parts.append(part)
            part = walker.GetNextSiblingElement(part)
        return parts

    def _page_id(self):
        """Something that's different for every page that opens, or None while it's loading."""
        button = self.find_button("Play")
        return tuple(button.GetRuntimeId()) if button else None

    def _has_text(self, text):
        return self._named(self._ui.UIA_TextControlTypeId, text) is not None

    def _settled_rows(self):
        """The rows, once the list has stopped changing."""
        rows = self.rows()
        for _ in range(8):
            time.sleep(0.2)
            again = self.rows()
            if [row.CachedName for row in again] == [row.CachedName for row in rows]:
                return again
            rows = again
        return rows

    def _part(self, name, inside=None):
        condition = self._reader.CreatePropertyCondition(self._ui.UIA_AutomationIdPropertyId, name)
        return (inside or self._whole).FindFirst(self._ui.TreeScope_Subtree, condition) or None

    def _named(self, kind, name, inside=None):
        ui = self._ui
        condition = self._reader.CreateAndCondition(
            self._reader.CreatePropertyCondition(ui.UIA_ControlTypePropertyId, kind),
            self._reader.CreatePropertyCondition(ui.UIA_NamePropertyId, name),
        )
        for part in [inside] if inside else self._page():
            if found := part.FindFirst(ui.TreeScope_Subtree, condition):
                return found
        return None

    def _all(self, kind, inside=None):
        condition = self._reader.CreatePropertyCondition(self._ui.UIA_ControlTypePropertyId, kind)
        found = []
        for part in [inside] if inside else self._page():
            matches = part.FindAllBuildCache(self._ui.TreeScope_Subtree, condition, self._wanted)
            found += [matches.GetElement(number) for number in range(matches.Length)]
        return found

    def _pattern(self, element, name):
        pattern = element.GetCurrentPattern(getattr(self._ui, f"UIA_{name}PatternId"))
        return pattern.QueryInterface(getattr(self._ui, f"IUIAutomation{name}Pattern"))

    def wait_for(self, is_done, seconds):
        """Wait until something is true. Parts of a page can vanish while it's changing."""
        give_up = time.monotonic() + seconds
        while True:
            _check_cancelled()
            try:
                if done := is_done():
                    return done
            except (self._com_error, AttributeError):
                pass
            if time.monotonic() > give_up:
                return False
            time.sleep(0.25)  # asking more often slows the app down
