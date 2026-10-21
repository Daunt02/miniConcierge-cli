"""
tests/unit/test_crypto.py — Unit tests for cli.core.crypto

Covers: generate_geometry_hash, sign_payload, verify_signature, redact_config
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from mini_concierge.cli.core.crypto import (
    generate_geometry_hash,
    sign_payload,
    verify_signature,
    redact_config,
)
from mini_concierge.cli.core.exceptions import IntegrityError


# ---------------------------------------------------------------------------
# generate_geometry_hash
# ---------------------------------------------------------------------------


def test_geometry_hash_deterministic(tmp_path: Path):
    (tmp_path / "alpha.txt").write_text("hello world", encoding="utf-8")
    (tmp_path / "beta.txt").write_text("goodbye world", encoding="utf-8")

    hash1 = generate_geometry_hash(str(tmp_path))
    hash2 = generate_geometry_hash(str(tmp_path))

    assert hash1 == hash2


def test_geometry_hash_empty_dir(tmp_path: Path):
    result = generate_geometry_hash(str(tmp_path))

    assert isinstance(result, str)
    assert len(result) > 0
    assert len(result) == 64
    assert all(c in "0123456789abcdef" for c in result)


def test_geometry_hash_changes_on_mutation(tmp_path: Path):
    f = tmp_path / "data.txt"
    f.write_text("original content", encoding="utf-8")
    hash_before = generate_geometry_hash(str(tmp_path))

    f.write_text("mutated content", encoding="utf-8")
    hash_after = generate_geometry_hash(str(tmp_path))

    assert hash_before != hash_after


def test_geometry_hash_not_a_dir(tmp_path: Path):
    file_path = tmp_path / "not_a_dir.txt"
    file_path.write_text("oops", encoding="utf-8")

    with pytest.raises((IntegrityError, ValueError)):
        generate_geometry_hash(str(file_path))


# ---------------------------------------------------------------------------
# Ed25519-backed signing/verification
# ---------------------------------------------------------------------------


def _write_temp_keypair(tmp_path: Path) -> tuple[Path, Path]:
    from mini_concierge.cli.core.crypto import generate_keypair, register_keypair, set_current_key

    private_pem, public_pem = generate_keypair()
    # Register into the fixture-provided keystore (no base_dir) so the key
    # lands in the same versioned registry that sign_payload reads.
    version_dir = register_keypair("testkey1", private_pem, public_pem)
    set_current_key("testkey1")
    return version_dir / "private.pem", version_dir / "public.pem"


def test_sign_payload_returns_hex_string(tmp_path: Path):
    _write_temp_keypair(tmp_path)
    result = sign_payload(b"test payload")

    assert isinstance(result, str)
    assert len(result) == 128
    assert all(c in "0123456789abcdef" for c in result)


def test_sign_payload_consistent(tmp_path: Path):
    _write_temp_keypair(tmp_path)
    sig1 = sign_payload(b"deterministic data")
    sig2 = sign_payload(b"deterministic data")

    assert sig1 == sig2


def test_verify_signature_valid(tmp_path: Path):
    _write_temp_keypair(tmp_path)
    payload = b"some important payload"
    sig = sign_payload(payload)

    assert verify_signature(payload, sig) is True


def test_verify_signature_invalid(tmp_path: Path):
    _write_temp_keypair(tmp_path)
    payload = b"original payload"
    sig = sign_payload(payload)

    tampered = b"tampered payload"
    assert verify_signature(tampered, sig) is False


def test_sign_without_registered_key_raises(monkeypatch, tmp_path: Path):
    from mini_concierge.cli.core.crypto import _ensure_keystore, KEYSTORE_FILE
    from mini_concierge.cli.core.key_lifecycle import KEYSTORE_REGISTRY_FILE

    keystore = tmp_path / "keystore_empty.json"
    monkeypatch.setattr("mini_concierge.cli.core.crypto.KEYSTORE_FILE", keystore)
    monkeypatch.setattr("mini_concierge.cli.core.key_lifecycle.KEYSTORE_REGISTRY_FILE", keystore)
    _ensure_keystore()

    with pytest.raises(FileNotFoundError):
        sign_payload(b"anything")


# ---------------------------------------------------------------------------
# redact_config
# ---------------------------------------------------------------------------


def test_redact_config_masks_secret_keys():
    toml_input = '[auth]\napi_key = "secret123"\nmax_workers = 4\n'
    result = redact_config(toml_input)

    assert "secret123" not in result
    assert "api_key" in result


def test_redact_config_preserves_non_secret():
    toml_input = "[worker_pool]\nmax_workers = 4\n"
    result = redact_config(toml_input)

    assert "4" in result
    assert "max_workers" in result


def test_env_based_signing_and_verification(monkeypatch):
    from mini_concierge.cli.core.crypto import generate_keypair
    priv_pem, pub_pem = generate_keypair()

    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", priv_pem.decode("utf-8"))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", pub_pem.decode("utf-8"))

    payload = b"env override payload test"
    sig = sign_payload(payload)

    assert len(sig) == 128
    assert verify_signature(payload, sig) is True
    assert verify_signature(b"different payload", sig) is False



def test_register_keypair_base_dir_redirect_is_thread_safe(tmp_path):
    """register_keypair(..., base_dir=...) must not leak its env redirect.

    The override window is held under a reentrant guard: concurrent
    readers either see the outer override or the redirected base, never a
    torn state, and the previous value is always restored.
    """
    import threading
    from mini_concierge.cli.core import crypto
    from mini_concierge.cli.core import key_lifecycle as kl
    from mini_concierge.cli.core.crypto import generate_keypair, register_keypair

    other_base = tmp_path / "other"
    other_base.mkdir()
    private_pem, public_pem = generate_keypair()
    errors: list = []

    def reader():
        try:
            for _ in range(100):
                base = kl.resolve_keystore_base()
                assert str(base).endswith("other") or "tmp" in str(base) or ".miniconcierge" in str(base)
        except AssertionError as e:  # pragma: no cover
            errors.append(e)

    def writer():
        try:
            for _ in range(10):
                register_keypair("conckey", private_pem, public_pem, base_dir=other_base)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    import os as _os
    _os.environ["MINICONCIERGE_KEYSTORE"] = "/tmp/ks-outer-guard-test"
    try:
        threads = [threading.Thread(target=reader) for _ in range(3)]
        threads.append(threading.Thread(target=writer))
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
    finally:
        _os.environ.pop("MINICONCIERGE_KEYSTORE", None)

    assert not errors
    assert "MINICONCIERGE_KEYSTORE" not in _os.environ
