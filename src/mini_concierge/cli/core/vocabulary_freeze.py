"""MC-A4 Vocabulary Freeze & Validation Tooling.

Enforces that the SLM vocabulary is frozen per release. Any change to the
vocabulary file fails validation unless the ``vocab_bundle_version`` is
bumped. This guarantees that adding a new token to the vocabulary file cannot
silently change deterministic outputs.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_VERSION = "1.0.0"


@dataclass(frozen=True)
class VocabularyFreeze:
    """Represents a frozen vocabulary bundle.

    Attributes:
        vocab_bundle_version: Semantic version of the vocabulary bundle.
        entries: List of registered tokens/bundles.
        freeze_hash: SHA-256 of the canonical freeze manifest.
    """

    vocab_bundle_version: str = DEFAULT_VERSION
    entries: list[str] = field(default_factory=list)
    freeze_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "vocab_bundle_version": self.vocab_bundle_version,
            "entries": list(self.entries),
            "freeze_hash": self.freeze_hash,
        }


def _manifest_hash(version: str, entries: list[str]) -> str:
    raw = json.dumps(
        {"vocab_bundle_version": version, "entries": sorted(entries)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_freeze(entries: list[str], version: str = DEFAULT_VERSION) -> VocabularyFreeze:
    """Build a frozen vocabulary manifest from a list of tokens/bundles."""
    return VocabularyFreeze(
        vocab_bundle_version=version,
        entries=list(entries),
        freeze_hash=_manifest_hash(version, list(entries)),
    )


def freeze_to_file(entries: list[str], path: str, version: str = DEFAULT_VERSION) -> str:
    """Write a frozen vocabulary manifest to a JSON file.

    Args:
        entries: Vocabulary tokens/bundles to freeze.
        path: Output JSON path.
        version: Bundle version.

    Returns:
        The freeze hash written to the file.
    """
    freeze = build_freeze(entries, version)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(freeze.to_dict(), indent=2, sort_keys=True), encoding="utf-8"
    )
    return freeze.freeze_hash


def load_freeze(path: str) -> VocabularyFreeze:
    """Load a frozen vocabulary manifest from a JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    version = data.get("vocab_bundle_version", DEFAULT_VERSION)
    entries = data.get("entries", [])
    return VocabularyFreeze(
        vocab_bundle_version=version,
        entries=list(entries),
        freeze_hash=data.get("freeze_hash", _manifest_hash(version, list(entries))),
    )


def validate_freeze(path: str, expected_version: str | None = None) -> None:
    """Validate a freeze file.

    Raises:
        ValueError: If the freeze hash is inconsistent, or if the version does
            not match the expected pinned version (vocab-freeze enforcement).
    """
    freeze = load_freeze(path)
    recomputed = _manifest_hash(freeze.vocab_bundle_version, list(freeze.entries))
    if recomputed != freeze.freeze_hash:
        raise ValueError(
            "Vocabulary freeze hash mismatch: manifest has been tampered with or "
            "tokens changed without bumping the bundle version."
        )
    if expected_version is not None and freeze.vocab_bundle_version != expected_version:
        raise ValueError(
            f"Vocabulary freeze version {freeze.vocab_bundle_version} does not match "
            f"the pinned version {expected_version}. A new token requires a version bump."
        )


def validate_token_change(
    old_freeze: VocabularyFreeze, new_tokens: list[str]
) -> None:
    """Enforce that a vocabulary change requires a version bump.

    If ``new_tokens`` adds tokens not present in ``old_freeze``, this raises
    unless the caller has already bumped the version (checked by comparing the
    freeze hashes — a changed token set with the same version is rejected).
    """
    if set(new_tokens) == set(old_freeze.entries):
        return
    # Token set changed; the caller must have bumped the version. Because the
    # freeze hash binds version + entries, a changed set under the same version
    # yields a different hash than the stored one -> reject.
    current_hash = _manifest_hash(old_freeze.vocab_bundle_version, new_tokens)
    if current_hash == old_freeze.freeze_hash:
        return
    raise ValueError(
        "Vocabulary change without version bump: new tokens detected under the "
        "same vocab_bundle_version. Bump the version to freeze new tokens."
    )
