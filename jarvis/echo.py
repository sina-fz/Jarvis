"""Takes Jarvis's own voice out of what the microphone hears, so you can talk over it.

It knows exactly what the speakers are playing, so it can work out what that sounds like in
your room and subtract it. The hard part is done by WebRTC, which web browsers use for calls.
That only works if both sounds line up, and the delay between them is different for every
computer, and even changes a little each time the speakers start. So this measures the delay
again for every answer.
"""

import threading
import time
from collections import deque

import numpy as np
from pywebrtc_audio import EchoCanceller

RATE = 16000  # samples per second, the same as the microphone
FRAME = RATE // 100  # it works on a hundredth of a second at a time
LEARNING_SECONDS = 3  # how much of Jarvis's voice it has to hear before it works well
ADJUSTING_SECONDS = 0.5  # and how much it needs to get used to a different delay

# Measuring the delay
WINDOW = RATE  # look for the last second of what was heard in what was played
LONGEST_DELAY = RATE  # Bluetooth speakers can be slow
NO_ECHO_SECONDS = 2  # if Jarvis can't be heard after this long, you're probably wearing headphones
SURE = 12  # how much the best match has to stand out from the rest
CLOSE = RATE // 500  # two measurements this close together are the same
EARLY = RATE // 100  # let the reference run slightly ahead, because an echo can't come first


class EchoRemover:
    def __init__(self):
        self._canceller = EchoCanceller(RATE, 1)
        self._playing = deque()  # (place, sound) for each piece; a place is a time in samples
        self._heard = deque()  # the same for the microphone
        self._lock = threading.Lock()  # the speaker and the listener use this at the same time
        self._learned = 0.0  # seconds of Jarvis's voice heard so far
        self._delay = EARLY
        self._last_measured = None
        self._measured = False  # whether the delay is known for this answer
        self._not_found = 0.0  # seconds spent looking for Jarvis's voice without finding it
        self._recent = deque(maxlen=4)  # the power of the last few pieces, before and after
        self._usual = 0.0  # the power Jarvis's voice usually has when it reaches the microphone

    @property
    def ready(self):
        """Whether what's left can be trusted to be you."""
        if self._measured:
            return self._learned >= LEARNING_SECONDS
        return self._not_found >= NO_ECHO_SECONDS

    @property
    def share_left(self):
        """How loud the sound is without Jarvis, from 0 to 1: near 0 if only Jarvis is talking.

        It's compared with all of the sound, or with Jarvis's usual loudness if that's more.
        Otherwise the ringing of an echoey room would count as you when Jarvis takes a breath.
        """
        before, after = np.mean(self._recent, axis=0) if self._recent else (0, 0)
        usual = self._usual if self._measured else 0
        return float(np.sqrt(after / max(before, usual, 1e-9)))

    def start_over(self):
        """The microphone calls this when it's turned on, because everything may have changed."""
        self._learned = self._usual = 0.0
        self.speakers_started()

    def speakers_started(self):
        """The speaker calls this before each answer and after each pause, to measure the delay again."""
        with self._lock:
            self._playing.clear()
        self._measured, self._last_measured, self._not_found = False, None, 0.0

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
        end = start + len(heard)
        self._heard.append((start, heard))
        with self._lock:
            for pieces in (self._heard, self._playing):
                while pieces and pieces[0][0] + len(pieces[0][1]) < end - WINDOW - LONGEST_DELAY:
                    pieces.popleft()
            playing = list(self._playing)
        if playing:
            self._measure_delay(playing, end, len(heard) / RATE)
        reference = _join(playing, start - self._delay + EARLY, len(heard))
        power = np.mean(heard**2)
        if self._measured and reference.any():
            self._learned += len(heard) / RATE
            self._usual += (power - self._usual) * (0.03 if self._usual else 1)

        frames = range(0, len(heard), FRAME)
        cleaned = [self._canceller.process(heard[i : i + FRAME], reference[i : i + FRAME]) for i in frames]
        cleaned = np.concatenate([np.asarray(frame, dtype=np.float32).ravel() for frame in cleaned])
        self._recent.append((power, np.mean(cleaned**2)))
        return cleaned

    def _measure_delay(self, playing, end, seconds):
        """Slide the two sounds along each other to find where they match best."""
        played = _join(playing, end - WINDOW - LONGEST_DELAY, WINDOW + LONGEST_DELAY)
        if np.count_nonzero(played) < WINDOW // 2:  # not enough to go by yet
            return
        size = 2 * WINDOW + LONGEST_DELAY
        heard = np.fft.rfft(_join(self._heard, end - WINDOW, WINDOW), size)
        match = heard * np.conj(np.fft.rfft(played, size))
        match = np.fft.irfft(match / (np.abs(match) + 1e-9), size)
        delay = int(np.argmax(match[-LONGEST_DELAY:]))
        if match[delay - LONGEST_DELAY] < SURE * np.std(match):
            self._not_found += seconds
            return
        # Only believe it once two measurements in a row agree.
        if self._last_measured is not None and abs(delay - self._last_measured) <= CLOSE:
            self._measured = True
            if abs(delay - self._delay) > CLOSE:
                self._delay = delay
                self._learned = min(self._learned, LEARNING_SECONDS - ADJUSTING_SECONDS)
        self._last_measured = delay


def _join(pieces, start, length):
    """Lay pieces of sound out on one stretch of time, with silence where there is none."""
    joined = np.zeros(length, dtype=np.float32)
    for place, sound in pieces:
        first, last = max(place, start), min(place + len(sound), start + length)
        if first < last:
            joined[first - start : last - start] = sound[first - place : last - place]
    return joined
