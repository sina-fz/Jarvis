"""Jarvis's ears. The microphone is only on between start() and stop().

While on, it is in one of four modes:
  WAKE   only checks whether the sound matches "Hey Jarvis"; older sound is thrown away
  TALK   collects what you say, and hands it over once you pause
  OVER   the same while Jarvis is talking, with Jarvis's own voice taken out
  PAUSE  ignores everything
"""

import queue
import shutil
import ssl
import threading
import time
import urllib.request
from collections import deque

import certifi
import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

from jarvis.models import LOADING, MODEL_FOLDER

WAKE, TALK, OVER, PAUSE = "wake", "talk", "over", "pause"

SAMPLE_RATE = 16000  # samples per second; what all the models expect
CHUNK = 1280  # samples handled at a time: 80 thousandths of a second
WAKE_STRICTNESS = 0.35  # 0 to 1. Raise it if Jarvis wakes by accident, lower it if it misses you
WAKE_EXTRA = 0.24  # seconds to keep listening after a match, so the end of "Jarvis" isn't cut off
WAKE_MEMORY = 2.5  # seconds of sound kept for double-checking "Hey Jarvis"

PAUSE_SECONDS = 1.2  # this much quiet means you finished your sentence
MIN_SPEECH_SECONDS = 0.25  # anything shorter is a cough or a click
MAX_SPEECH_SECONDS = 120

# While Jarvis is talking
INTERRUPT_SECONDS = 0.19  # this much speech makes Jarvis pause. Raise it if it pauses too easily
INTERRUPT_PAUSE_SECONDS = 0.7  # this much quiet, and Jarvis checks what you said
YOUR_SHARE = 0.5  # 0 to 1: how loud you have to be next to Jarvis. Raise it if Jarvis hears itself


class Listener(QObject):
    woke = Signal(object)  # the last few seconds of sound, to double-check
    heard = Signal(object)  # the sound of everything you just said
    interrupted = Signal()  # you started talking while Jarvis was
    failed = Signal(str)

    def __init__(self, echo):
        super().__init__()
        self.level = 0.0  # how loud you are right now, 0 to 1
        self.hearing_speech = False
        self._echo = echo
        self._stream = None
        self._clock = Clock()
        self._queue = queue.Queue()  # (sound, when it started) and mode changes, in order
        threading.Thread(target=self._work, daemon=True).start()

    def start(self):
        """Turn the microphone on. Raises an error if there isn't a usable one."""
        self._echo.start_over()
        self._clock = Clock()
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=CHUNK,
            callback=self._on_audio,
        )
        self._stream.start()

    def stop(self):
        """Turn the microphone completely off."""
        if self._stream:
            self._stream.close()
            self._stream = None
        self.set_mode(PAUSE)
        self.level = 0.0

    def set_mode(self, mode):
        self._queue.put(mode)

    def _on_audio(self, data, frames, _, status):
        # The sound library calls this from its own thread, so just pass the sound on.
        chunk = data[:, 0].copy()
        self.level = min(1.0, float(np.sqrt(np.mean(chunk**2))) * 12)
        self._queue.put((chunk, self._clock.start_of(len(chunk) / SAMPLE_RATE, time.monotonic())))

    def _work(self):
        """Runs on a second thread for as long as Jarvis does."""
        try:
            with LOADING:
                wake_word = WakeWord()
                speech = SpeechCollector()
        except Exception as error:
            self.failed.emit(f"I couldn't load my hearing: {error}")
            return

        mode = PAUSE
        extra = None  # after "Hey Jarvis": how many more chunks to collect
        yours = False  # whether the talking is loud enough to be you, and not a leftover of Jarvis
        told = False  # whether interrupted was sent already
        while True:
            item = self._queue.get()
            if isinstance(item, str):
                # If you're already talking when Jarvis finishes, keep what you've said so far.
                if not (mode == OVER and item == TALK and yours):
                    speech.reset()
                    self.hearing_speech = False
                yours = told = False
                mode, extra = item, None
                wake_word.reset()
                speech.patience = INTERRUPT_PAUSE_SECONDS if mode == OVER else PAUSE_SECONDS
                speech.shortest = INTERRUPT_SECONDS if mode == OVER else MIN_SPEECH_SECONDS
                continue

            chunk, when = item
            if mode == WAKE:
                matched = wake_word.matches(chunk)
                if extra is not None:
                    extra -= 1
                elif matched:
                    extra = round(WAKE_EXTRA * SAMPLE_RATE / CHUNK)
                if extra == 0:
                    mode = PAUSE  # wait to be told what's next
                    self.woke.emit(wake_word.recent_sound())
                continue
            cleaned = self._echo.clean(chunk, when)  # always, so it knows your room by the time it matters
            if mode == TALK:
                finished = speech.add(chunk)
                self.hearing_speech = speech.talking
                if finished is not None:
                    mode = PAUSE
                    self.heard.emit(finished)
            elif mode == OVER:
                finished = speech.add(cleaned)
                if finished is not None and told:
                    mode = PAUSE
                    self.heard.emit(finished)
                yours = speech.talking and (yours or self._echo.ready and self._echo.share_left >= YOUR_SHARE)
                if yours and not told and speech.seconds >= INTERRUPT_SECONDS:
                    told = True
                    self.interrupted.emit()


class Clock:
    """Works out when each piece of microphone sound was recorded.

    Pieces arrive a little early or late, so it goes by how much sound there has been. But Windows
    sometimes drops a bit, such as when Jarvis starts talking. Then every piece after that is late
    by the same amount, and it has to catch up at once, or echo.py stops recognizing Jarvis.
    """

    HICCUP = 0.03  # seconds: differences smaller than this are normal

    def __init__(self):
        self._until = None  # when the newest piece ended
        self._late = deque(maxlen=3)

    def start_of(self, length, now):
        """Returns when a piece that has just arrived started. Both are in seconds."""
        if self._until is None:
            self._until = now - length
        self._until += length
        self._late.append(now - self._until)
        same = len(self._late) == 3 and max(self._late) - min(self._late) < self.HICCUP
        missing = min(self._late, key=abs)
        if same and abs(missing) > self.HICCUP:
            self._until += missing
            self._late.clear()
        return self._until - length


def download(url, path):
    """Download a file, unless it's already here."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        # Download under another name, so a broken download is never used.
        partial = path.with_name(path.name + ".part")
        # Check websites against certifi's list, because Windows' own list can be out of date.
        trusted = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(url, timeout=30, context=trusted) as response:
            with open(partial, "wb") as file:
                shutil.copyfileobj(response, file)
            size = response.headers.get("Content-Length")
        if size and partial.stat().st_size != int(size):
            raise OSError(f"The download of {path.name} was cut off.")
        partial.replace(path)


def load_model(path):
    """Open a small model file, using a single processor core."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return onnxruntime.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )


class WakeWord:
    """Compares sound against the pattern of "Hey Jarvis", using openWakeWord's models.

    Sound goes through three small models: the first turns it into a picture of its
    pitches, the second describes that picture, and the third scores the description.
    """

    URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
    FILES = ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx")
    OVERLAP = 480  # samples from the previous chunk that the first model needs again

    def __init__(self):
        folder = MODEL_FOLDER / "wake"
        for name in self.FILES:
            download(self.URL + name, folder / name)
        self._pitches, self._describe, self._score = (load_model(folder / f) for f in self.FILES)

        # A deque with a maximum length drops its oldest sound by itself.
        self._recent = deque(maxlen=int(WAKE_MEMORY * SAMPLE_RATE / CHUNK))
        self._tail = np.zeros(self.OVERLAP, dtype=np.float32)
        self._picture = np.ones((76, 32), dtype=np.float32)
        self._descriptions = np.zeros((16, 96), dtype=np.float32)

        # Listen to faint noise first, and remember that as the fresh starting point.
        noise = np.random.default_rng(0).normal(0, 0.001, (30, CHUNK)).astype(np.float32)
        for chunk in noise:
            self._get_score(chunk)
        self._fresh = (self._tail, self._picture, self._descriptions)

    def reset(self):
        self._recent.clear()
        self._tail, self._picture, self._descriptions = self._fresh

    def matches(self, chunk):
        self._recent.append(chunk)
        return self._get_score(chunk) >= WAKE_STRICTNESS

    def recent_sound(self):
        return np.concatenate(self._recent)

    def _get_score(self, chunk):
        sound = np.concatenate([self._tail, np.trunc(chunk.clip(-1, 1) * 32767)])
        self._tail = sound[-self.OVERLAP :]
        rows = self._run(self._pitches, sound[None, :]).reshape(-1, 32) / 10 + 2
        self._picture = np.concatenate([self._picture, rows])[-76:]
        description = self._run(self._describe, self._picture[None, :, :, None]).reshape(1, 96)
        self._descriptions = np.concatenate([self._descriptions, description])[-16:]
        return float(self._run(self._score, self._descriptions[None]).ravel()[0])

    @staticmethod
    def _run(model, data):
        return model.run(None, {model.get_inputs()[0].name: data.astype(np.float32)})[0]


class SpeechCollector:
    """Works out when you start and stop talking, and keeps what you said."""

    # A small "is this speech?" model called Silero
    URL = "https://github.com/SYSTRAN/faster-whisper/raw/v1.2.1/faster_whisper/assets/silero_vad_v6.onnx"
    FRAME = 512  # the speech detector looks at this many samples at a time
    CONTEXT = 64  # plus a few from just before

    def __init__(self):
        path = MODEL_FOLDER / "speech" / "silero_vad_v6.onnx"
        download(self.URL, path)
        self._detector = load_model(path)
        self.patience = PAUSE_SECONDS  # this much quiet means you finished
        self.shortest = MIN_SPEECH_SECONDS
        self.reset()

    def reset(self):
        self.talking = False
        self._memory = [np.zeros((1, 1, 128), dtype=np.float32) for _ in range(2)]
        self._context = np.zeros(self.CONTEXT, dtype=np.float32)
        self._leftover = np.zeros(0, dtype=np.float32)
        self._before = deque(maxlen=int(0.5 * SAMPLE_RATE / self.FRAME))  # the half second before
        self._frames = []
        self._speech_frames = self._quiet_frames = 0

    @property
    def seconds(self):
        """How long you've been talking, without the pauses."""
        return self._speech_frames * self.FRAME / SAMPLE_RATE

    def add(self, chunk):
        """Take in more sound. Returns everything you said once you pause, otherwise None."""
        sound = np.concatenate([self._leftover, chunk])
        whole = len(sound) // self.FRAME * self.FRAME
        self._leftover = sound[whole:]
        for frame in sound[:whole].reshape(-1, self.FRAME):
            finished = self._add_frame(frame)
            if finished is not None:
                return finished
        return None

    def _add_frame(self, frame):
        chance = self._chance_of_speech(frame)
        if not self.talking:
            self._before.append(frame)
            if chance >= 0.5:
                self.talking = True
                self._frames = list(self._before)
                self._speech_frames, self._quiet_frames = 1, 0
            return None

        self._frames.append(frame)
        if chance >= 0.35:
            self._speech_frames += 1
            self._quiet_frames = 0
        else:
            self._quiet_frames += 1

        frames_per_second = SAMPLE_RATE / self.FRAME
        too_long = len(self._frames) >= MAX_SPEECH_SECONDS * frames_per_second
        if self._quiet_frames < self.patience * frames_per_second and not too_long:
            return None
        said = np.concatenate(self._frames)
        long_enough = self._speech_frames >= self.shortest * frames_per_second
        self.reset()
        return said if long_enough else None

    def _chance_of_speech(self, frame):
        window = np.concatenate([self._context, frame])[None, :]
        self._context = frame[-self.CONTEXT :]
        inputs = {"input": window, "h": self._memory[0], "c": self._memory[1]}
        chance, *self._memory = self._detector.run(None, inputs)
        return float(chance.ravel()[0])
