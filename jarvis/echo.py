"""Takes Jarvis's own voice out of what the microphone hears, so you can talk over it.

It knows exactly what the speakers are playing, so it can work out what that sounds like in
your room and subtract it. The hard part is done by WebRTC, which web browsers use for calls.
That only works if the time between playing a sound and hearing it back stays the same, so
every piece of sound comes with the time it was played or heard.
"""

import threading
import time
from collections import deque

import numpy as np
from pywebrtc_audio import EchoCanceller

RATE = 16000  # samples per second, the same as the microphone
FRAME = RATE // 100  # it works on a hundredth of a second at a time
LEARNING_SECONDS = 3  # how much of Jarvis's voice it has to hear before it works well


class EchoRemover:
    def __init__(self):
        self._canceller = EchoCanceller(RATE, 1)
        self._playing = deque()  # (place, sound) for each piece; a place is a time in samples
        self._lock = threading.Lock()  # the speaker and the listener use this at the same time
        self._learned = 0.0  # seconds of Jarvis's voice heard so far

    @property
    def ready(self):
        return self._learned >= LEARNING_SECONDS

    def start_over(self):
        """The microphone calls this when it's turned on, because the timing may have changed."""
        self._learned = 0.0

    def played(self, sound, rate, when):
        """The speaker calls this with every piece of sound it plays."""
        places = np.arange(0, len(sound), rate / RATE)
        sound = np.interp(places, np.arange(len(sound)), sound).astype(np.float32)
        with self._lock:
            self._playing.append((round(when * RATE), sound))

    def silenced(self):
        """The speaker calls this when it's cut off, so the rest won't be heard after all."""
        now = round(time.monotonic() * RATE)
        with self._lock:
            cut = [(place, sound[: max(0, now - place)]) for place, sound in self._playing]
            self._playing = deque(piece for piece in cut if len(piece[1]))

    def clean(self, heard, when):
        """Returns what the microphone heard, without Jarvis."""
        start = round(when * RATE)
        playing = np.zeros(len(heard), dtype=np.float32)
        with self._lock:
            while self._playing and self._playing[0][0] + len(self._playing[0][1]) <= start:
                self._playing.popleft()
            for place, sound in self._playing:
                first, last = max(place, start), min(place + len(sound), start + len(heard))
                if first < last:
                    playing[first - start : last - start] = sound[first - place : last - place]
        if playing.any():
            self._learned += len(heard) / RATE
        frames = range(0, len(heard), FRAME)
        cleaned = [self._canceller.process(heard[i : i + FRAME], playing[i : i + FRAME]) for i in frames]
        return np.concatenate([np.asarray(frame, dtype=np.float32).ravel() for frame in cleaned])
