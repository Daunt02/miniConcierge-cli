"""MC-A1 Gemma3 Backend Detection & Context-Window Profile.

Detects the Gemma3 local-SLM backend and exposes the native context-window
length. The profile is frozen per model file so that ``slm health`` can report
``runtime=gemma3`` with an exact ``context_window`` matching the loaded model.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

# Known Gemma3 model variants and their native context windows.
# Keyed by canonical model identifier (as reported by the loader).
GEMMA3_CONTEXT_WINDOWS: Dict[str, int] = {
    "gemma-3-1b-it": 8192,
    "gemma-3-4b-it": 8192,
    "gemma-3-12b-it": 8192,
    "gemma-3-27b-it": 8192,
    "gemma3-1b": 8192,
    "gemma3-4b": 8192,
    "gemma3-12b": 8192,
    "gemma3-27b": 8192,
}

DEFAULT_CONTEXT_WINDOW = 8192


@dataclass(frozen=True)
class Gemma3Profile:
    """Resolved Gemma3 runtime profile.

    Attributes:
        runtime: Detected runtime name (``gemma3`` if a Gemma3 model is loaded).
        model_id: Canonical model identifier.
        context_window: Native context-window length in tokens.
        model_file_hash: SHA-256 of the model file (when available).
    """

    runtime: str = "unknown"
    model_id: str = ""
    context_window: int = DEFAULT_CONTEXT_WINDOW
    model_file_hash: str = ""

    def is_gemma3(self) -> bool:
        return self.runtime == "gemma3"

    def to_dict(self) -> Dict[str, object]:
        return {
            "runtime": self.runtime,
            "model_id": self.model_id,
            "context_window": self.context_window,
            "model_file_hash": self.model_file_hash,
        }


def _match_model_id(model_id: str) -> Optional[str]:
    """Return the canonical Gemma3 id if ``model_id`` references a Gemma3 model."""
    norm = model_id.strip().lower()
    for canonical in GEMMA3_CONTEXT_WINDOWS:
        if canonical in norm or norm in canonical:
            return canonical
    return None


def detect_gemma3_profile(
    model_id: str = "gemma3-1b",
    model_file: Optional[str] = None,
    loaded: bool = False,
) -> Gemma3Profile:
    """Detect the Gemma3 runtime profile from a model id and optional file path.

    Args:
        model_id: Model identifier reported by the SLM loader.
        model_file: Optional path to the model file for hash computation.
        loaded: Whether a model backend is actually loaded. ``runtime="gemma3"``
            is reported only when ``loaded`` is True; otherwise the profile
            honestly reports ``runtime="unknown"`` (the id string alone never
            establishes a loaded runtime).

    Returns:
        A :class:`Gemma3Profile`. If the model is Gemma3 and loaded,
        ``runtime`` is ``gemma3`` and ``context_window`` is the native window;
        otherwise the profile reports ``runtime=unknown``.
    """
    canonical = _match_model_id(model_id)
    if canonical is None or not loaded:
        return Gemma3Profile(runtime="unknown", model_id=model_id)

    file_hash = ""
    if model_file:
        file_hash = _file_sha256(model_file)

    return Gemma3Profile(
        runtime="gemma3",
        model_id=canonical,
        context_window=GEMMA3_CONTEXT_WINDOWS[canonical],
        model_file_hash=file_hash,
    )


def _file_sha256(path: str) -> str:
    """Compute the SHA-256 of a file (empty string on failure)."""
    try:
        import hashlib

        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def load_profile_from_config(path: str) -> Gemma3Profile:
    """Load a Gemma3 profile from a JSON config file (best-effort)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Gemma3Profile(runtime="unknown", model_id="")
    return detect_gemma3_profile(
        model_id=data.get("model_id", "unknown"),
        model_file=data.get("model_file"),
    )
