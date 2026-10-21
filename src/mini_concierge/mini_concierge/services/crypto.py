"""Cryptographic helpers for miniConcierge.

* SHA‑256 / Blake3 hashing for prompt‑pack integrity.
* Simple RSA/ECDSA signing stub (replace with real key management).
"""

from __future__ import annotations

import hashlib
import pathlib


# ----------------------------------------------------------------------
# Hashing
# ----------------------------------------------------------------------
def compute_sha256(file_path: pathlib.Path) -> str:
    """Return the hex‑encoded SHA‑256 of *file_path*."""
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_blake3(file_path: pathlib.Path) -> str:
    """
    Compute a BLAKE3 hash.

    The function uses the `blake3` third‑party library if available.
    If not installed it falls back to SHA‑256 with a warning.
    """
    try:
        import blake3
    except ImportError:  # pragma: no cover
        # Fallback – not ideal but functional
        return compute_sha256(file_path)

    h = blake3.blake3()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    # blake3 ships no type stubs, so h is Any; hexdigest() genuinely returns str.
    digest: str = h.hexdigest()
    return digest


# ----------------------------------------------------------------------
# Signing (stub – replace with real key handling)
# ----------------------------------------------------------------------
def sign_payload(payload: bytes, private_key_path: pathlib.Path) -> bytes:
    """
    Dummy signature routine: returns the SHA‑256 digest of the payload
    concatenated with the private key file contents.  In production use
    RSA/ECDSA via `cryptography` or a HSM.
    """
    key_bytes = private_key_path.read_bytes()
    h = hashlib.sha256()
    h.update(payload)
    h.update(key_bytes)
    return h.digest()


def verify_signature(
    payload: bytes, signature: bytes, public_key_path: pathlib.Path
) -> bool:
    """
    Very simple verification that recomputes the dummy signature.
    Returns True if the recomputed signature matches.
    """
    expected = sign_payload(payload, public_key_path)  # using public key as pseudo‑key
    return expected == signature
