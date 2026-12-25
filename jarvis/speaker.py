"""Jarvis's voice. Turns text into speech on this computer and plays it."""

import queue
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

from jarvis.models import LOADING, MODEL_FOLDER

VOICE = "en_GB-alan-medium"  # more to try: https://rhasspy.github.io/piper-samples
BLOCK_SECONDS = 0.05  # sound is played in small pieces, so it can stop quickly


class Speaker(QObject):
    finished = Signal()
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.level = 0.0  # how loud Jarvis is right now, 0 to 1
        self._voice = None
        self._cancel = threading.Event()
        self._sentences = queue.Queue()
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._worker.submit(self._warm_up)

    def say(self, text):
        """Say one thing. The finished signal arrives at the end, unless stop() is called."""
        self.start()
        self.add(text)
        self.finish()

    # For answers that arrive a sentence at a time: start(), add() as often as needed, finish()

    def start(self):
        self.stop()
        self._cancel = threading.Event()
        self._sentences = queue.Queue()
        self._worker.submit(self._run, self._sentences, self._cancel)

    def add(self, text):
        self._sentences.put(text)

    def finish(self):
        self._sentences.put(None)

    def stop(self):
        self._cancel.set()
        self._sentences.put(None)  # wakes it up if it was waiting for the next sentence

    def _warm_up(self):
        try:
            with LOADING:
                self._load()
        except Exception as error:
            self.failed.emit(f"I couldn't load my voice: {error}")

    def _load(self):
        if self._voice:
            return
        from piper_tts import PiperVoice
        from piper_tts.download_voices import download_voice

        folder = MODEL_FOLDER / "voice"
        if not (folder / f"{VOICE}.onnx.json").exists():
            folder.mkdir(parents=True, exist_ok=True)
            download_voice(VOICE, folder)
        self._voice = PiperVoice.load(folder / f"{VOICE}.onnx")

    def _run(self, sentences, cancel):
        try:
            self._load()
            self._play(sentences, cancel)
        except Exception as error:
            if not cancel.is_set():
                self.failed.emit(f"I couldn't speak: {error}")
        else:
            if not cancel.is_set():
                self.finished.emit()
        finally:
            self.level = 0.0

    def _play(self, sentences, cancel):
        rate = self._voice.config.sample_rate
        block = int(rate * BLOCK_SECONDS)
        with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as stream:
            # Go through the sentences as they arrive, until finish() adds a None.
            for text in iter(sentences.get, None):
                for piece in self._make_sound(text, block):
                    if cancel.is_set():
                        stream.abort()
                        return
                    self.level = min(1.0, float(np.sqrt(np.mean(piece**2))) * 5)
                    stream.write(piece)
                self.level = 0.0

    def _make_sound(self, text, block):
        for part in self._voice.synthesize(text):
            sound = part.audio_float_array.astype(np.float32)
            for start in range(0, len(sound), block):
                yield sound[start : start + block]
