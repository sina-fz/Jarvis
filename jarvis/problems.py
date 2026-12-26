"""Where error messages go: the terminal, or a small file when there isn't one.

Only errors go in the file, never what you or Jarvis said.
"""

import sys
from datetime import datetime

from jarvis.models import MODEL_FOLDER

FILE = MODEL_FOLDER.parent / "problems.txt"
LARGEST = 200_000  # bytes; start over after that


def use_file_without_terminal():
    if sys.stderr:
        return
    FILE.parent.mkdir(parents=True, exist_ok=True)
    too_large = FILE.exists() and FILE.stat().st_size > LARGEST
    # Python writes its own error messages to sys.stderr too, so this catches everything.
    sys.stderr = open(FILE, "w" if too_large else "a", encoding="utf-8", errors="replace", buffering=1)
    report("Jarvis started")


def report(message):
    print(f"{datetime.now():%Y-%m-%d %H:%M}  {message}", file=sys.stderr, flush=True)
