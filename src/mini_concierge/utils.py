from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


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

# ------------------------------------------------------------
# Signing key helpers – now read from environment variables or
# fallback file paths. This removes hard‑coded private.pem/public.pem
# references from the codebase.
# ------------------------------------------------------------

def get_private_key_path() -> Path:
    """Return the Path object for the private key file.

    The environment variable ``MINICONCIERGE_PRIVATE_KEY_PATH`` can be used
    to point to a custom location. If not set, the legacy ``private.pem``
    in the current working directory is used.
    """
    path = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PATH")
    return Path(path) if path else Path("private.pem")


def get_public_key_path() -> Path:
    """Return the Path object for the public key file.

    Uses ``MINICONCIERGE_PUBLIC_KEY_PATH`` env var or defaults to
    ``public.pem``.
    """
    path = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PATH")
    return Path(path) if path else Path("public.pem")


def load_private_key() -> Optional[bytes]:
    """Load the private key PEM.

    Returns ``None`` if the key cannot be found. The caller can decide how
    to handle the missing key (e.g., abort, generate a new one, or continue
    unsigned).
    """
    # Prefer raw PEM from environment variables for CI secrets.
    env_pem = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM") or os.environ.get("MINICONCIERGE_PRIVATE_KEY")
    if env_pem:
        return env_pem.encode("utf-8")
    try:
        return get_private_key_path().read_bytes()
    except FileNotFoundError:
        return None


def load_public_key() -> Optional[bytes]:
    """Load the public key PEM, similar to ``load_private_key``.
    """
    env_pem = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM") or os.environ.get("MINICONCIERGE_PUBLIC_KEY")
    if env_pem:
        return env_pem.encode("utf-8")
    try:
        return get_public_key_path().read_bytes()
    except FileNotFoundError:
        return None
