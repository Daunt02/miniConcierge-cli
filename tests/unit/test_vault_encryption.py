"""
tests/unit/test_vault_encryption.py — Unit tests for vault encryption engine
and its integration into the config loader context.
"""
from __future__ import annotations

import os
import json
import pytest
from pathlib import Path

from mini_concierge.cli.core.vault_encryption import (
    derive_key,
    encrypt_data,
    decrypt_data,
    init_vault_key,
    get_vault_key,
    load_vault,
    save_vault,
    set_credential,
    get_credential,
)
from mini_concierge.cli.core.config_loader import load_config, get_config_value


def test_key_derivation():
    """Verify that key derivation is consistent for the same passphrase."""
    key1 = derive_key("my_passphrase_123")
    key2 = derive_key("my_passphrase_123")
    key3 = derive_key("other_passphrase")

    assert key1 == key2
    assert key1 != key3
    assert len(key1) == 44  # Base64 Fernet key size representation


def test_symmetric_encryption_decryption():
    """Verify data encryption and decryption yields original bytes."""
    key = derive_key("passphrase")
    original = b"sensitive credentials payload"

    encrypted = encrypt_data(original, key)
    assert encrypted != original

    decrypted = decrypt_data(encrypted, key)
    assert decrypted == original


def test_init_and_get_vault_key(tmp_path, monkeypatch):
    """Verify loading, generating, and caching of vault keys locally."""
    key_file = tmp_path / ".vault_key"
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_KEY_PATH", key_file)
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_SEALED_DEK_PATH", tmp_path / "non_existent_dek")

    # 1. Initially no key
    assert get_vault_key() is None

    # 2. Initialize key
    key = init_vault_key()
    assert key_file.exists()
    assert len(key) == 44

    # 3. Retrieve initialized key
    assert get_vault_key() == key


def test_vault_read_write(tmp_path):
    """Verify saving and loading structured dicts to/from encrypted vault."""
    vault_file = tmp_path / "miniconcierge.vault"
    key = derive_key("secret")

    data = {"api_key": "xyz-987", "max_workers": "15"}
    save_vault(data, vault_path=vault_file, key=key)

    # File should be binary encrypted
    assert vault_file.exists()
    with pytest.raises(Exception):
        # Plain json parsing should fail
        with open(vault_file, "r") as f:
            json.load(f)

    # Decrypted load
    loaded = load_vault(vault_path=vault_file, key=key)
    assert loaded == data


def test_credential_helpers(tmp_path, monkeypatch):
    """Verify setting and getting individual credentials."""
    vault_file = tmp_path / "miniconcierge.vault"
    key = derive_key("secret")

    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_VAULT_PATH", vault_file)

    # Set credentials
    set_credential("db_password", "super_secure_pass", vault_path=vault_file, key=key)
    set_credential("api_token", "jwt-token-val", vault_path=vault_file, key=key)

    # Get credentials
    assert get_credential("db_password", vault_path=vault_file, key=key) == "super_secure_pass"
    assert get_credential("api_token", vault_path=vault_file, key=key) == "jwt-token-val"
    assert get_credential("nonexistent", vault_path=vault_file, key=key) is None


def test_config_loader_vault_overlay(tmp_path, monkeypatch):
    """Verify config loader automatically decrypts and merges vault data."""
    vault_file = tmp_path / "miniconcierge.vault"
    key = derive_key("secret")

    # Patch paths in both modules
    monkeypatch.setattr("mini_concierge.cli.core.vault_encryption.DEFAULT_VAULT_PATH", vault_file)
    monkeypatch.setattr("mini_concierge.cli.core.config_loader.DEFAULT_CONFIG_PATH", tmp_path / "miniconcierge.toml")

    # Write dummy toml config
    toml_file = tmp_path / "miniconcierge.toml"
    toml_file.write_text("[worker_pool]\nmax_workers = 4\n", encoding="utf-8")

    # Set a credential and configuration override in vault
    set_credential("secret_token", "token-value-123", vault_path=vault_file, key=key)
    set_credential("max_workers", "18", vault_path=vault_file, key=key)

    # Expose the key via env var overlay
    monkeypatch.setenv("MINICONCIERE_VAULT_KEY", key.decode('utf-8'))

    # Load config
    config = load_config(config_path=toml_file)

    # Vault credentials should be merged under "vault" namespace
    assert "vault" in config
    assert config["vault"]["secret_token"] == "token-value-123"

    # Configuration overlay should update max_workers limit from 4 to 18
    assert config["worker_pool"]["max_workers"] == 18

    # Query helper should find vault credentials
    assert get_config_value("secret_token", config) == "token-value-123"
