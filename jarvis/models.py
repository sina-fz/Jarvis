"""Shared by every part that uses a downloaded model."""

import os
import threading
from pathlib import Path

# Outside OneDrive, so hundreds of megabytes don't get synced.
MODEL_FOLDER = Path(os.environ["LOCALAPPDATA"]) / "Jarvis" / "models"

# Hold this while loading. Taking turns is faster than everyone loading at once.
LOADING = threading.Lock()
