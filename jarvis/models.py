"""Shared by every part that uses a downloaded model."""

import os
import threading
from pathlib import Path

# Outside OneDrive, so hundreds of megabytes don't get synced.
MODEL_FOLDER = Path(os.environ["LOCALAPPDATA"]) / "Jarvis" / "models"

# Hold this while loading. Taking turns is faster than everyone loading at once.
LOADING = threading.Lock()


def download_from_hub(model, version, files, folder):
    """Download files from Hugging Face, where most free models live, unless they're here."""
    if all((folder / name).exists() for name in files):
        return
    from huggingface_hub import snapshot_download

    print(f"Downloading {model}. This only happens once.", flush=True)
    snapshot_download(model, revision=version, local_dir=folder, allow_patterns=files)
