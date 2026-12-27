"""Plays Jarvis's voice. Making the sound happens in voice.py."""

import gc
import queue
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

from jarvis.models import LOADING
from jarvis.voice import SAMPLE_RATE, Voice, split_opening

BLOCK = SAMPLE_RATE // 20  # sound is played in small pieces, so it can stop quickly
REWIND = SAMPLE_RATE // 2  # after a pause, go back half a second, so no words are lost

# This voice is made only a little faster than it's spoken, so if Jarvis started talking right
# away, it would run out in the middle of an answer. Instead it works out how long to hold back
# so that each sentence is ready in time.
LONGEST_HOLD = 4.0  # seconds: never hold back longer than this
MORE_COMING = 0.3  # seconds to wait for another sentence before talking
SHORT_PAUSE = 0.2  # seconds: a pause this short between sentences sounds natural
SPARE = 1.1  # allow for sentences taking a bit longer to make than expected


class Answer:
    """One thing Jarvis says. The two threads work on it together."""

    def __init__(self):
        self.sentences = queue.Queue()  # text that has arrived; None means that was all
        self.sounds = queue.Queue()  # (text, sound) that's ready to play; None means that was all
        self.start_at = 0.0  # don't play anything before this time
        self.played_until = 0.0  # when the sound that was handed to the speakers ends
        self.cancel = threading.Event()
        self.paused = threading.Event()


class Speaker(QObject):
    started = Signal()  # you can hear Jarvis now
    finished = Signal()
    failed = Signal(str)

    def __init__(self, echo):
        super().__init__()
        self.level = 0.0  # how loud Jarvis is right now, 0 to 1
        self.saying = ""  # the sentence you're hearing now
        self.said_before = ""  # and the one before it
        self._echo = echo
        self._voice = None
        self._ready = {}  # sounds made ahead of time, for the phrases Jarvis says a lot
        self._work = 0.06  # seconds it takes to make the sound of one letter; measured as it goes
        self._length = 0.07  # seconds one letter lasts when spoken; also measured
        self._answer = Answer()
        # One thread makes the sound while the other plays it, so there are no gaps.
        self._maker = ThreadPoolExecutor(max_workers=1)
        self._player = ThreadPoolExecutor(max_workers=1)

    def wake_up(self):
        """Load the voice ahead of time, so Jarvis can start talking sooner."""
        self._maker.submit(self._warm_up)

    def rest(self):
        """Give the voice's memory back. It loads again when it's needed."""
        self._maker.submit(self._unload)

    def prepare(self, phrases):
        """Make these ahead of time, so they can start right away."""
        self._maker.submit(self._prepare, phrases)

    def say(self, text):
        """Say one thing. The finished signal arrives at the end, unless stop() is called."""
        self.start()
        self.add(text)
        self.finish()

    def find_devices(self):
        """Look again for speakers and microphones, because you may have plugged in headphones.

        Only call this while the microphone is off: it would cut off anything that's using sound.
        """
        idle = self._player.submit(lambda: None)
        try:
            idle.result(timeout=1)
        except TimeoutError:  # still playing something, so keep what it knows
            return
        sd._terminate()
        sd._initialize()

    # For answers that arrive a sentence at a time: start(), add() as often as needed, finish()

    def start(self):
        self.stop()
        self._answer = Answer()
        self.saying = self.said_before = ""
        self._maker.submit(self._make, self._answer)
        self._player.submit(self._play, self._answer)

    def add(self, text):
        self._answer.sentences.put(text)

    def finish(self):
        self._answer.sentences.put(None)

    def stop(self):
        self._answer.cancel.set()
        self._answer.sentences.put(None)  # wakes it up if it was waiting for the next sentence
        voice = self._voice
        if voice:
            voice.cancel()

    def pause(self):
        """Go quiet, but remember where it was."""
        self._answer.paused.set()

    def resume(self):
        self._answer.paused.clear()

    # Everything below runs on the two other threads

    def _warm_up(self):
        try:
            with LOADING:
                self._load()
        except Exception as error:
            self.failed.emit(f"I couldn't load my voice: {error}")

    def _unload(self):
        self._voice = None
        gc.collect()

    def _load(self):
        if not self._voice:
            self._voice = Voice()

    def _prepare(self, waiting, tries=20):
        """Make one phrase, then get back in line for the rest, so real answers go first."""
        waiting = [text for text in waiting if text not in self._ready]
        if not waiting or not self._voice:
            return
        text, *waiting = waiting
        try:
            self._ready[text] = self._make_one(text)
        except Exception:  # Jarvis had something to say, so do this one later
            waiting.append(text)
        if waiting and tries:
            self._maker.submit(self._prepare, waiting, tries - 1)

    def _make(self, answer):
        """Turn sentences into sound as they arrive, until finish() adds a None."""
        waiting = deque()  # text that still has to be turned into sound
        ahead = 0.0  # seconds of sound made since Jarvis was last silent
        ready_since = 0.0  # when the first of that sound was ready
        more = True
        try:
            while True:
                # Take everything that has arrived, and only wait if there's nothing else to do.
                while more and not (waiting and answer.sentences.empty()):
                    text = answer.sentences.get()
                    if text is None:
                        more = False
                    elif text in self._ready or (ahead and time.monotonic() >= answer.start_at):
                        waiting.append(text)
                    else:  # not talking yet, and shorter pieces let Jarvis start sooner
                        waiting.extend(split_opening(text))
                    self._plan_start(answer, ahead, ready_since, waiting, more)
                if answer.cancel.is_set() or not waiting:
                    return

                text = waiting.popleft()
                sound = self._make_one(text)
                if not len(sound):  # nothing to say, such as a lone emoji
                    continue
                now = time.monotonic()
                if now > answer.start_at + ahead:  # Jarvis is silent, so hold back again
                    ahead, ready_since = 0.0, now
                    answer.start_at = float("inf")
                ahead += len(sound) / SAMPLE_RATE
                self._plan_start(answer, ahead, ready_since, waiting, more)
                answer.sounds.put((text, sound))
        except Exception as error:
            answer.start_at = 0.0
            answer.sounds.put(("", error))
        finally:
            answer.sounds.put(None)

    def _plan_start(self, answer, ahead, ready_since, waiting, more):
        """Decide when to start talking, so that each sentence is ready before it's needed."""
        now = time.monotonic()
        if not ahead or now >= answer.start_at:  # nothing to play yet, or already talking
            return
        hold = MORE_COMING if more and not waiting else 0.0
        ready_in = 0.0
        for text in waiting:
            ready_in += 0.0 if text in self._ready else len(text) * self._work * SPARE
            hold = max(hold, ready_in - ahead - SHORT_PAUSE)
            ahead += len(text) * self._length
        answer.start_at = min(now + hold, max(now, ready_since + LONGEST_HOLD))

    def _make_one(self, text):
        sound = self._ready.get(text)
        if sound is None:
            self._load()
            began = time.monotonic()
            sound = self._voice.speak(text)
            if len(text) > 10:  # very short ones say little about the speed
                self._work += 0.3 * ((time.monotonic() - began) / len(text) - self._work)
                self._length += 0.3 * (len(sound) / SAMPLE_RATE / len(text) - self._length)
        return sound

    def _play(self, answer):
        cancel = answer.cancel
        try:
            with sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
                self._settle(stream)
                self._echo.speakers_started()
                silent = True
                while (item := answer.sounds.get()) is not None:
                    text, sound = item
                    while time.monotonic() < answer.start_at and not cancel.is_set():
                        time.sleep(0.01)
                    if isinstance(sound, Exception):
                        raise sound
                    if cancel.is_set():
                        return
                    if silent:
                        self.started.emit()
                        silent = False
                    self.said_before, self.saying = self.saying, text
                    self._play_one(sound, stream, answer)
                    self.level = 0.0
        except Exception as error:
            if not cancel.is_set():
                self.failed.emit(f"I couldn't speak: {error}")
        else:
            self._wait_while_paused(answer)
            if not cancel.is_set():
                self.finished.emit()
        finally:
            self.level = 0.0

    def _play_one(self, sound, stream, answer):
        place = 0
        while place < len(sound):
            if answer.cancel.is_set() or answer.paused.is_set():
                stream.abort()  # throws away what's about to be played, so it's quiet at once
                self._echo.silenced()
                self.level = 0.0
                if answer.cancel.is_set():
                    return
                stream.start()
                self._settle(stream)
                self._wait_while_paused(answer)
                if answer.cancel.is_set():
                    return
                self._echo.speakers_started()
                answer.played_until = 0.0
                place = max(0, place - REWIND)
            piece = sound[place : place + BLOCK]
            self.level = min(1.0, float(np.sqrt(np.mean(piece**2))) * 5)
            when = max(answer.played_until, time.monotonic())
            answer.played_until = when + len(piece) / SAMPLE_RATE
            self._echo.played(piece, SAMPLE_RATE, when)
            stream.write(piece)
            place += BLOCK

    @staticmethod
    def _settle(stream):
        """Let the short silence pass that the speakers always start with.

        Without this, sound is sometimes heard 0.2 seconds later than other times, and then
        echo.py can't recognize it as Jarvis's own voice.
        """
        time.sleep(stream.latency + 0.06)

    def _wait_while_paused(self, answer):
        while answer.paused.is_set() and not answer.cancel.is_set():
            time.sleep(0.01)
