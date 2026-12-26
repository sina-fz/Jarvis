"""Turns recorded speech into text, on this computer."""

import gc
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QObject, Signal

from jarvis.models import LOADING, MODEL_FOLDER, download_from_hub

# NVIDIA's Parakeet, English only. The long number is the exact version to download.
MODEL = "istupakov/parakeet-tdt-0.6b-v2-onnx"
VERSION = "13288b36e8b7a7e90d46f10cae60d9c5ec7b1d45"
FILES = ["config.json", "vocab.txt", "encoder-model.int8.onnx", "decoder_joint-model.int8.onnx"]
SAMPLE_RATE = 16000
THREADS = 4  # processor cores to use
# Seconds of silence to add around the sound. Without it, the model can miss a lone "yes". If
# the first try hears nothing, the second one usually does.
PADDING = (0.25, 0.5)


class Transcriber(QObject):
    finished = Signal(str, str)  # what it was for, and the text
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._model = None
        # The work happens on a second thread, so the orb keeps moving meanwhile.
        self._worker = ThreadPoolExecutor(max_workers=1)

    def wake_up(self):
        """Load the model ahead of time, so the first request isn't slow."""
        self._worker.submit(self._warm_up)

    def rest(self):
        """Give the model's memory back. It loads again when it's needed."""
        self._worker.submit(self._unload)

    def transcribe(self, purpose, audio):
        """Start turning audio into text. The answer arrives through a signal."""
        self._worker.submit(self._run, purpose, audio)

    def _unload(self):
        self._model = None
        gc.collect()

    def _warm_up(self):
        try:
            with LOADING:
                self._load()
        except Exception as error:
            self.failed.emit(f"I couldn't load the speech model: {error}")

    def _load(self):
        if self._model:
            return
        # Slow to import, so not at the top
        import onnx_asr
        import onnxruntime

        folder = MODEL_FOLDER / "hearing"
        download_from_hub(MODEL, VERSION, FILES, folder)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        # Give memory and the processor back after each sentence. It's just as fast.
        options.enable_cpu_mem_arena = options.enable_mem_pattern = False
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self._model = onnx_asr.load_model(
            "nemo-conformer-tdt", folder, quantization="int8",
            sess_options=options, providers=["CPUExecutionProvider"],
        )

    def _run(self, purpose, audio):
        try:
            self._load()
            for seconds in PADDING:
                padded = np.pad(audio, int(seconds * SAMPLE_RATE))
                text = self._model.recognize(padded, sample_rate=SAMPLE_RATE).strip()
                if text:
                    break
        except Exception as error:
            self.failed.emit(f"I couldn't understand the audio: {error}")
        else:
            self.finished.emit(purpose, text)
