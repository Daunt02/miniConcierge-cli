import os
import json
import base64
import pytest
from pathlib import Path
from mini_concierge.cli.core.tpm_wrapper import get_tpm_wrapper
from mini_concierge.cli.core.vault_encryption import get_tpm_dek, get_vault_key, set_credential, get_credential

def test_tpm_wrapper_sealing():
    tpm = get_tpm_wrapper()
    dek = os.urandom(32)
    sealed = tpm.seal_dek(dek)
    
    assert sealed.startswith(b"SW_SEALED:")
    
    unsealed = tpm.unseal_dek(sealed)
    assert unsealed == dek

def test_tpm_wrapper_signing():
    tpm = get_tpm_wrapper()
    priv, pub = tpm.generate_keypair()
    
    data = b"audit tape content"
    sig = tpm.sign(priv, data)
    assert tpm.verify(pub, sig, data) is True
    assert tpm.verify(pub, sig, b"tampered data") is False

def test_tpm_vault_integration(tmp_path, monkeypatch):
    sealed_path = tmp_path / "tpm_dek.sealed"
    vault_file = tmp_path / "miniconcierge.vault"
    
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_SEALED_DEK_PATH", sealed_path)
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_VAULT_PATH", vault_file)
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_KEY_PATH", tmp_path / "non_existent_key")
    
    # Generate and retrieve DEK key
    dek = get_tpm_dek(sealed_path=sealed_path)
    assert sealed_path.exists()
    
    key = get_vault_key()
    assert key == base64.urlsafe_b64encode(dek)
    
    # Store settings
    set_credential("api_key", "tpm-super-secret", vault_path=vault_file, key=key)
    assert get_credential("api_key", vault_path=vault_file, key=key) == "tpm-super-secret"
