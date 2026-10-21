"""TPM wrapper truthfulness: real passphrase-derived software sealing.

The old ``SW_SEALED:`` v1 format stored the wrapping key inside the blob --
security theater, not a seal. These tests pin the corrected contract:
- v2 seals are real (passphrase-derived KEK; blob alone reveals nothing);
- sealing without a passphrase fails closed;
- legacy v1 blobs are rejected, not "unsealed";
- the backend degradation (software keygen) is observable.
"""
import os
import base64
import pytest
from pathlib import Path
from mini_concierge.cli.core.tpm_wrapper import TPMWrapper, get_tpm_wrapper
from mini_concierge.cli.core.vault_encryption import get_tpm_dek, get_vault_key, set_credential, get_credential

PW = "correct-horse-battery-staple"


@pytest.fixture()
def passphrase(monkeypatch):
    monkeypatch.setenv("MINICONCIERE_VAULT_PASSWORD", PW)
    return PW


def test_seal_v2_round_trip(passphrase):
    tpm = TPMWrapper()
    dek = os.urandom(32)
    sealed = tpm.seal_dek(dek)
    assert sealed.startswith(b"SW_SEALED_V2:")
    assert dek not in sealed  # the DEK must not appear in the blob
    assert tpm.unseal_dek(sealed) == dek


def test_seal_without_passphrase_fails_closed(monkeypatch):
    monkeypatch.delenv("MINICONCIERE_VAULT_PASSWORD", raising=False)
    tpm = TPMWrapper()
    with pytest.raises(RuntimeError, match="no passphrase"):
        tpm.seal_dek(os.urandom(32))


def test_unseal_with_wrong_passphrase_fails(monkeypatch):
    monkeypatch.setenv("MINICONCIERE_VAULT_PASSWORD", PW)
    tpm = TPMWrapper()
    sealed = tpm.seal_dek(os.urandom(32))
    monkeypatch.setenv("MINICONCIERE_VAULT_PASSWORD", "wrong-passphrase")
    from cryptography.exceptions import InvalidTag
    with pytest.raises(InvalidTag):
        tpm.unseal_dek(sealed)


def test_legacy_v1_blob_rejected():
    tpm = TPMWrapper()
    # A v1 blob: magic + 32-byte "master key" + 12-byte nonce + ciphertext.
    fake_v1 = b"SW_SEALED:" + b"K" * 32 + b"N" * 12 + b"C" * 48
    with pytest.raises(ValueError, match="Legacy SW_SEALED v1"):
        tpm.unseal_dek(fake_v1)


def test_keygen_backend_is_observable_software():
    tpm = TPMWrapper()
    assert tpm.keygen_backend == "software"
    report = tpm.backend_report
    assert report["keygen_backend"] == "software"
    assert report["seal_backend"] == "software-passphrase"
    priv, pub = tpm.generate_keypair()
    assert len(priv) == 32 and len(pub) == 32


def test_tpm_wrapper_signing():
    tpm = get_tpm_wrapper()
    priv, pub = tpm.generate_keypair()

    data = b"audit tape content"
    sig = tpm.sign(priv, data)
    assert tpm.verify(pub, sig, data) is True
    assert tpm.verify(pub, sig, b"tampered data") is False


def test_tpm_vault_integration(tmp_path, monkeypatch, passphrase):
    sealed_path = tmp_path / "tpm_dek.sealed"
    vault_file = tmp_path / "miniconcierge.vault"

    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_SEALED_DEK_PATH", sealed_path)
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_VAULT_PATH", vault_file)
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_KEY_PATH", tmp_path / "non_existent_key")

    # Generate and retrieve DEK key
    dek = get_tpm_dek(sealed_path=sealed_path)
    assert sealed_path.exists()
    assert sealed_path.read_bytes().startswith(b"SW_SEALED_V2:")

    key = get_vault_key()
    assert key == base64.urlsafe_b64encode(dek)

    # Store settings
    set_credential("api_key", "tpm-super-secret", vault_path=vault_file, key=key)
    assert get_credential("api_key", vault_path=vault_file, key=key) == "tpm-super-secret"


def test_get_tpm_dek_refuses_to_overwrite_unsealable_blob(tmp_path, monkeypatch, passphrase):
    """Fail-closed: an existing sealed blob that cannot be unsealed must
    raise, not be silently replaced with a new DEK (data-loss path)."""
    import pytest
    sealed_path = tmp_path / "tpm_dek.sealed"
    sealed_path.write_bytes(b"SW_SEALED_V2:" + b"\x00" * 48)  # corrupt blob
    before = sealed_path.read_bytes()

    with pytest.raises(RuntimeError, match="cannot be unsealed"):
        get_tpm_dek(sealed_path=sealed_path)

    # The original blob must be untouched.
    assert sealed_path.read_bytes() == before
