"""Tamper-evidence helpers for miniConcierge forensic ledger records."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

from mini_concierge.cli.core.crypto import sign_payload, verify_payload
from mini_concierge.cli.core.event_log import EventLog, EventType

_INTEGRITY_FIELDS = {"trace_hash", "trace_signature", "integrity_algorithm"}

# ---------------------------------------------------------------------------
# Algorithm registry
# ---------------------------------------------------------------------------
# Maps algorithm label → (compute_hash_fn, sign_fn, verify_fn).
# Adding a new algorithm here automatically makes it available for both
# sealing and verifying — old records sealed under previous labels remain
# auditable as long as their entry stays in this registry.
#
# Signature of each callable:
#   compute_hash_fn(record: dict) -> str (hex digest)
#   sign_fn(hash_hex: str) -> str (hex signature)
#   verify_fn(hash_hex: str, sig_hex: str) -> bool

_AlgoEntry = tuple[
    Callable[[dict[str, Any]], str],   # compute hash
    Callable[[str], str],              # sign
    Callable[[str, str], bool],        # verify
]


def _compute_sha256(record: dict[str, Any]) -> str:
    payload = {k: v for k, v in record.items() if k not in _INTEGRITY_FIELDS}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _sign_v1(hash_hex: str) -> str:
    return sign_payload(hash_hex.encode("utf-8"))


def _verify_v1(hash_hex: str, sig_hex: str) -> bool:
    return verify_payload(hash_hex.encode("utf-8"), sig_hex)


ALGORITHM_REGISTRY: dict[str, _AlgoEntry] = {
    # Current algorithm (as of 2026-09-03): SHA-256 hash + Ed25519 signature.
    # This corrects the previous misleading identifier "sha256+hmac-v1" which claimed HMAC
    # but actually used Ed25519. For backward compatibility, we keep the legacy entry pointing
    # to the same verifier, ensuring old records remain auditable.
    # See: CRYPTOGRAPHIC_PROTOCOL.md for full specification.
    "sha256+ed25519-v1": (_compute_sha256, _sign_v1, _verify_v1),
    
    # Legacy identifier (deprecated, inaccurate): Claimed HMAC but actually used Ed25519.
    # Kept for backward compatibility with records sealed before 2026-09-03.
    # New records MUST NOT use this identifier.
    "sha256+hmac-v1": (_compute_sha256, _sign_v1, _verify_v1),
    
    # Future algorithms can be registered here without touching seal/verify logic:
    # "sha3-256+ed25519-v2": (_compute_sha3, _sign_v2, _verify_v2),
}

# The algorithm used when sealing new records.
# Changed from "sha256+hmac-v1" to "sha256+ed25519-v1" on 2026-09-03
# to accurately reflect the Ed25519 signatures actually used.
CURRENT_INTEGRITY_ALGORITHM = "sha256+ed25519-v1"

# Public alias kept for backward compat with code that imported INTEGRITY_ALGORITHM directly.
INTEGRITY_ALGORITHM = CURRENT_INTEGRITY_ALGORITHM


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def canonical_ledger_bytes(record: dict[str, Any]) -> bytes:
    """Return deterministic JSON bytes excluding mutable integrity metadata."""
    payload = {k: v for k, v in record.items() if k not in _INTEGRITY_FIELDS}
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def compute_ledger_hash(record: dict[str, Any]) -> str:
    """Compute the canonical SHA-256 hash for a ledger record (v1 algorithm)."""
    return hashlib.sha256(canonical_ledger_bytes(record)).hexdigest()


def seal_ledger_record(record: dict[str, Any], event_log_hash: str | None = None) -> dict[str, Any]:
    """Attach tamper-evident hash and signature metadata to a ledger record."""
    if event_log_hash:
        record["event_log_hash"] = event_log_hash
    algo = CURRENT_INTEGRITY_ALGORITHM
    compute_hash, sign_fn, _ = ALGORITHM_REGISTRY[algo]
    sealed = dict(record)
    trace_hash = compute_hash(sealed)
    sealed["trace_hash"] = trace_hash
    sealed["trace_signature"] = sign_fn(trace_hash)
    sealed["integrity_algorithm"] = algo
    return sealed


def verify_ledger_record(record: dict[str, Any]) -> bool:
    """Verify hash/signature metadata when present.

    Dispatches through ALGORITHM_REGISTRY so records sealed under any
    registered algorithm version are auditable.

    Legacy records without integrity metadata return True so older ledgers
    remain readable during migration.
    """
    has_any_integrity = any(field in record for field in _INTEGRITY_FIELDS)
    if not has_any_integrity:
        return True  # legacy record — passthrough

    algo = record.get("integrity_algorithm", "")
    if algo not in ALGORITHM_REGISTRY:
        return False  # unknown / future algorithm — reject

    compute_hash, _, verify_fn = ALGORITHM_REGISTRY[algo]

    expected_hash = compute_hash(record)
    trace_hash = record.get("trace_hash")
    signature = record.get("trace_signature")
    if not isinstance(trace_hash, str) or not isinstance(signature, str):
        return False

    if trace_hash != expected_hash:
        return False

    return verify_fn(trace_hash, signature)

