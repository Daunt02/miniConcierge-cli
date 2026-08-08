from __future__ import annotations

import os
from pathlib import Path


def data_root() -> Path:
    """Return the configured data root for miniConcierge.

    Uses the MINICONCIERGE_DATA_ROOT environment variable when set,
    otherwise falls back to the user's home directory under .miniconcierge.
    """
    env_path = os.environ.get("MINICONCIERGE_DATA_ROOT")
    if env_path:
        return Path(env_path).expanduser().resolve()
    return Path.home() / ".miniconcierge"


def ensure_data_root() -> Path:
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    return root
