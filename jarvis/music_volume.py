"""Silences Apple Music while you talk to Jarvis, and brings it back afterwards.

Even very quiet singing sounds like someone talking, so Jarvis wouldn't notice when you've finished
your question. Only Apple Music's own volume changes, not the computer's. All of it runs on one
extra thread, because Windows takes a moment to answer.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor

from jarvis.models import MODEL_FOLDER
from jarvis.problems import report

PROGRAMS = ("applemusic.exe", "amplibraryagent.exe")
# Windows remembers each app's volume, even after the app or Jarvis closes. So the usual volume is
# kept in this file until it's back, or Apple Music could stay silent.
FILE = MODEL_FOLDER.parent / "music_volume.json"
RETRY_SECONDS = 10

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="music volume")
_usual = {}  # program -> its volume before it was silenced
_talking = False  # whether you're in a conversation


def silence():
    """Call this when a conversation starts."""
    global _talking
    _talking = True
    _worker.submit(_run, _silence)


def keep_silent():
    """Call this when music starts, in case that happened during a conversation."""
    _worker.submit(_run, lambda: _talking and _silence())


def bring_back():
    """Call this when a conversation ends, and when Jarvis starts, in case it was stopped halfway."""
    global _talking
    _talking = False
    _worker.submit(_run, _bring_back)


def is_silenced():
    return _talking and bool(_usual)


def is_playing():
    """Whether Apple Music is playing, silenced or not. Takes about a fifth of a second."""
    try:
        return bool(_worker.submit(_run, lambda: any(sound.State == 1 for sound in _sounds())).result(timeout=1))
    except TimeoutError:
        return False


def _run(change):
    try:
        return change()
    except Exception as error:
        report(f"I couldn't change the music's volume: {error!r}")


def _sounds():
    import comtypes
    from pycaw.utils import AudioUtilities

    comtypes.CoInitialize()  # Windows needs this before using its sound controls
    return [sound for sound in AudioUtilities.GetAllSessions()
            if sound.Process and sound.Process.name().lower() in PROGRAMS]


def _silence():
    _read()
    for sound in _sounds():
        name = sound.Process.name().lower()
        if name not in _usual:
            _usual[name] = sound.SimpleAudioVolume.GetMasterVolume()
            FILE.write_text(json.dumps(_usual), encoding="utf-8")
        sound.SimpleAudioVolume.SetMasterVolume(0, None)


def _bring_back():
    _read()
    if _talking or not _usual:  # you may have started talking again
        return
    done = set()
    for sound in _sounds():
        name = sound.Process.name().lower()
        if name in _usual:
            sound.SimpleAudioVolume.SetMasterVolume(_usual[name], None)
            done.add(name)
    for name in done:
        del _usual[name]
    if not _usual:
        FILE.unlink(missing_ok=True)
        return
    # Apple Music was closed in the meantime, so wait until it's open again
    FILE.write_text(json.dumps(_usual), encoding="utf-8")
    again = threading.Timer(RETRY_SECONDS, lambda: _worker.submit(_run, _bring_back))
    again.daemon = True
    again.start()


def _read():
    """Get back what an earlier Jarvis wrote down, if it was stopped halfway."""
    if not _usual and FILE.exists():
        _usual.update(json.loads(FILE.read_text(encoding="utf-8")))
