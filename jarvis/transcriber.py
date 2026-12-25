"""Turns recorded speech into text, on this computer."""

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from jarvis.models import LOADING, MODEL_FOLDER

MODEL = "base.en"  # "small.en" copes better with noise or accents, but is about 3x slower


class Transcriber(QObject):
    finished = Signal(str, str)  # what it was for, and the text
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._model = None
        # The work happens on a second thread, so the orb keeps moving meanwhile.
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._worker.submit(self._warm_up)

    def transcribe(self, purpose, audio):
        """Start turning audio into text. The answer arrives through a signal."""
        self._worker.submit(self._run, purpose, audio)

    def _warm_up(self):
        """Load the model at startup, so the first request isn't slow."""
        try:
            with LOADING:
                self._load()
        except Exception as error:
            self.failed.emit(f"I couldn't load the speech model: {error}")

    def _load(self):
        if self._model:
            return
        from faster_whisper import WhisperModel  # slow to import, so not at the top

        options = dict(device="cpu", compute_type="int8", cpu_threads=4, download_root=str(MODEL_FOLDER))
        try:
            # Use the copy on disk, so this works without internet.
            self._model = WhisperModel(MODEL, local_files_only=True, **options)
        except Exception:
            self._model = WhisperModel(MODEL, **options)  # first run: download it

    def _run(self, purpose, audio):
        try:
            self._load()
            # The voice filter skips silence, which the model can mistake for words.
            parts, _ = self._model.transcribe(audio, language="en", beam_size=1, vad_filter=True)
            text = " ".join(part.text.strip() for part in parts).strip()
        except Exception as error:
            self.failed.emit(f"I couldn't understand the audio: {error}")
        else:
            self.finished.emit(purpose, text)
