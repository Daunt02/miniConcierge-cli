"""MC-D2 TUB Config-Hash — Canonical Deterministic Configuration Digest.

The TUB config hash uniquely identifies the hardening configuration under
which a Token-Unit-Box (TUB) hypervector was produced. Changing any hardening
field (Gemma version, prompt-template version, vocabulary hash, temperature
flag, overflow-decay constants) MUST change the config hash, and therefore the
resulting vector for the same input.

This module provides a *canonical* serialization (sorted keys, compact
separators) so that the same configuration always yields the same hash across
OS, CPU architecture, and build hash.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, asdict, field
from typing import Any, Dict


@dataclass(frozen=True)
class TubConfig:
    """Immutable hardening configuration snapshot for a TUB write.

    Attributes:
        gemma_version: Gemma backend version, e.g. ``gemma3-1b``.
        prompt_template_version: Version of the frozen prompt template used.
        vocabulary_hash: SHA-256 of the frozen vocabulary file.
        temperature: Sampling temperature (must be 0.00 for determinism).
        top_p: Nucleus sampling mass (must be 1.0 for determinism).
        overflow_gamma: Exponential decay constant γ for context overflow.
        context_window: Native context-window length in tokens.
    """

    gemma_version: str = "gemma3-1b"
    prompt_template_version: str = "1.0.0"
    vocabulary_hash: str = ""
    temperature: float = 0.0
    top_p: float = 1.0
    overflow_gamma: float = 0.1
    context_window: int = 8192

    def canonical_dict(self) -> Dict[str, Any]:
        """Return a canonical, sorted dict for hashing."""
        return dict(sorted(asdict(self).items()))

    def config_hash(self) -> str:
        """Canonical SHA-256 of the TUB hardening configuration."""
        raw = json.dumps(
            self.canonical_dict(), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def canonical_config_hash(config: Dict[str, Any]) -> str:
    """Compute a canonical SHA-256 from an arbitrary config mapping.

    Accepts a plain dict (eg. from a CLI or config file) and produces the same
    hash as :class:`TubConfig` for equivalent field sets.
    """
    raw = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def default_tub_config() -> TubConfig:
    """Return the default hardening configuration for TUB writes."""
    return TubConfig()


def config_hash_from_dict(config: Dict[str, Any]) -> str:
    """Build a :class:`TubConfig` from a partial dict and hash it.

    Unknown or missing keys fall back to the dataclass defaults, ensuring the
    canonical hash is stable regardless of which fields a caller supplies.
    """
    base = asdict(default_tub_config())
    base.update({k: v for k, v in config.items() if k in base})
    return TubConfig(**base).config_hash()
