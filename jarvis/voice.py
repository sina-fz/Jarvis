"""Turns text into the sound of a voice, on this computer, using a free model called Kokoro.

It works in two steps: a tool called espeak works out how the words are pronounced, then
Kokoro speaks those sounds in the chosen voice.
"""

import json
import re

import numpy as np

from jarvis.models import MODEL_FOLDER, download_from_hub

MODEL = "onnx-community/Kokoro-82M-v1.0-ONNX"
VERSION = "1939ad2a8e416c0acfeecc08a694d14ef25f2231"  # the exact version to download

# The voice is a mix. The numbers are how much of each to use, and should add up to 1.
# The British men are bm_george, bm_lewis, bm_fable and bm_daniel.
MIX = {"bm_george": 0.5, "bm_lewis": 0.5}
SPEED = 1.05  # higher talks faster
ACCENT = "en-gb-x-rp"  # British pronunciation

SAMPLE_RATE = 24000  # sound samples per second
LOUDNESS = 1.7
THREADS = 4  # processor cores to use
MAX_SOUNDS = 500  # the most Kokoro can say in one go

# espeak and Kokoro write some sounds differently: (espeak, Kokoro)
SPELLINGS = (
    ("e\u0259", "\u025b\u02d0"), ("i\u0259", "\u026a\u0259"), ("\u0259\u028a", "Q"),
    ("a\u026a", "I"), ("a\u028a", "W"), ("e\u026a", "A"), ("\u0254\u026a", "Y"),
    ("d\u0292", "\u02a4"), ("t\u0283", "\u02a7"), ("\u025a", "\u0259\u0279"), ("\u0250", "\u0259"),
    ("\u0294", "t"), ("\u02b2", ""), ("\u026c", "l"), ("r", "\u0279"), ("x", "k"), ("\u0303", ""),
)
# "Your resume" is the document, not "resume the music"
# espeak would pause at the dot in "Dr. Smith" and "7 p.m. Central"
TITLES = re.compile(r"\b(Mr|Mrs|Ms|Dr|St|vs)\.(?=\s)")
HOURS = re.compile(r"\b([ap])\.m\.(?=,?\s)")
RESUME = re.compile(r"\b(my|your|his|her|their|the|a|this|that|old|new) (r)esume(s?)\b", re.IGNORECASE)


class Voice:
    def __init__(self):
        import onnxruntime  # slow to import, so not at the top
        from piper_tts.phonemize_espeak import EspeakPhonemizer

        voices = [f"voices/{name}.bin" for name in MIX]
        folder = MODEL_FOLDER / "kokoro"
        download_from_hub(MODEL, VERSION, ["onnx/model.onnx", "tokenizer.json", *voices], folder)

        vocabulary = json.loads((folder / "tokenizer.json").read_text(encoding="utf-8"))
        self._numbers = vocabulary["model"]["vocab"]  # Kokoro's number for each sound
        # Each voice file has 510 versions of the voice, for shorter and longer sentences.
        self._style = sum(
            share * np.fromfile(folder / f"voices/{name}.bin", dtype=np.float32).reshape(-1, 1, 256)
            for name, share in MIX.items()
        ).astype(np.float32)
        self._espeak = EspeakPhonemizer()

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # saves power
        self._model = onnxruntime.InferenceSession(
            str(folder / "onnx/model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self._run_options = onnxruntime.RunOptions
        self._running = None

    def speak(self, text):
        """Returns the sound of some text."""
        sounds = self._pronounce(text)
        if not sounds:
            return np.zeros(0, dtype=np.float32)
        if len(sounds) > MAX_SOUNDS:
            first, rest = split_near(text, len(text) // 2)
            if rest:
                return np.concatenate([self.speak(first), self.speak(rest)])
            sounds = sounds[:MAX_SOUNDS]

        numbers = [0, *(self._numbers[sound] for sound in sounds), 0]
        self._running = self._run_options()
        inputs = {
            "input_ids": np.array([numbers], dtype=np.int64),
            "style": self._style[len(sounds)],
            "speed": np.array([SPEED], dtype=np.float32),
        }
        try:
            sound = self._model.run(None, inputs, self._running)[0].ravel()
        finally:
            self._running = None
        return tidy(sound)

    def cancel(self):
        """Give up on the sound that's being made. speak() then raises an error."""
        running = self._running
        if running:
            running.terminate = True

    def _pronounce(self, text):
        from piper_tts.phonemize_espeak import ESPEAK_LOCK

        text = TITLES.sub("\\1", text)
        text = HOURS.sub(lambda match: match[1].upper() + "M", text)
        text = RESUME.sub("\\1 \\2\u00e9sum\u00e9\\3", text)
        with ESPEAK_LOCK:
            sentences = self._espeak.phonemize(ACCENT, text)
        sounds = " ".join("".join(sentence) for sentence in sentences)
        for theirs, ours in SPELLINGS:
            sounds = sounds.replace(theirs, ours)
        sounds = re.sub("(\\S)\u0329", "\u1d4a\\1", sounds)
        # Stress the words "I", "I'm" and "I'll", because Kokoro swallows them otherwise.
        sounds = re.sub("(?<!\\S)I(?=[^\\s\u02c8\u02cc]*(?!\\S))", "\u02ccI", sounds)
        return [sound for sound in sounds if sound in self._numbers]


def tidy(sound):
    """Trim the silence at both ends, and set the volume."""
    loud = np.flatnonzero(np.abs(sound) > 0.01)
    if not len(loud):
        return np.zeros(0, dtype=np.float32)
    start = max(0, loud[0] - int(0.03 * SAMPLE_RATE))
    end = loud[-1] + int(0.25 * SAMPLE_RATE)  # a short breath before the next sentence
    sound = sound[start:end]
    return (sound * min(LOUDNESS, 0.95 / np.abs(sound).max())).astype(np.float32)


def split_near(text, place):
    """Split text at the space closest to a place in it."""
    spaces = [match.start() for match in re.finditer(r"\s", text)]
    if not spaces:
        return text, ""
    space = min(spaces, key=lambda index: abs(index - place))
    return text[:space].strip(), text[space:].strip()


def split_opening(text):
    """Split a long sentence at a comma, so Jarvis can start talking sooner.

    The first piece has to be long enough to play while the second one is being made.
    """
    if len(text) > 50:
        for match in re.finditer(r"[,;:]\s", text):
            if match.end() >= 0.4 * len(text):
                return [text[: match.end()].strip(), text[match.end() :].strip()]
    return [text]
