"""MC-041 Deterministic Environment Pin — EnvironmentFingerprint.

Captures a deterministic fingerprint of the runtime environment so runs are
reproducible and adapter/environment pinning is complete. Required for the
ScrapeAllowed realm.
"""
from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
from typing import Any

from pydantic import BaseModel, Field


def _deterministic_tz() -> str:
    """Return a stable timezone label regardless of platform clock format."""
    try:
        import datetime as _dt
        offset_min = _dt.datetime.now().astimezone().utcoffset()
        if offset_min is None:
            return "UTC"
        total_min = int(offset_min.total_seconds() // 60)
        sign = "+" if total_min >= 0 else "-"
        total_min = abs(total_min)
        return f"UTC{sign}{total_min // 60:02d}:{total_min % 60:02d}"
    except Exception:  # pragma: no cover - defensive
        return "UTC"


class EnvironmentFingerprint(BaseModel):
    """Deterministic snapshot of the executing environment.

    Attributes:
        runtime: A human-readable runtime label (language + version).
        os: Operating system label.
        lib_hashes: Ordered list of SHA-256 hashes of pinned libraries.
        timezone: IANA-style timezone label.
    """

    runtime: str = Field(..., min_length=1)
    os: str = Field(..., min_length=1)
    lib_hashes: list[str] = Field(default_factory=list)
    timezone: str = "UTC"

    @classmethod
    def capture(cls, lib_hashes: list[str] | None = None) -> "EnvironmentFingerprint":
        """Build a fingerprint from the current runtime in a deterministic order."""
        py_ver = (
            f"python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        )
        return cls(
            runtime=py_ver,
            os=platform.system().lower(),
            lib_hashes=list(lib_hashes or []),
            timezone=_deterministic_tz(),
        )

    def fingerprint_hash(self) -> str:
        """Canonical SHA-256 of the fingerprint (environment pin)."""
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def hash_library(name: str, version: str) -> str:
    """Deterministically hash a library name + version into a lib hash entry."""
    raw = f"{name}=={version}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

