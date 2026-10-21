"""Vault encryption engine for local settings and credentials using cryptography.fernet and TPM wrapping."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from mini_concierge.cli.core.tpm_wrapper import get_tpm_wrapper

DEFAULT_VAULT_PATH = Path("miniconcierge.vault")
DEFAULT_KEY_PATH = Path(".vault_key")
DEFAULT_SEALED_DEK_PATH = Path(".vault_dek.sealed")
SALT = b"miniconcierge_salt_123"


def derive_key(passphrase: str, salt: bytes = SALT) -> bytes:
    """Derives a base64 Fernet key from a passphrase using PBKDF2HMAC."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode('utf-8')))


def get_tpm_dek(sealed_path: Path = DEFAULT_SEALED_DEK_PATH) -> bytes:
    """Retrieves or creates a TPM-sealed DEK (Data Encryption Key)."""
    tpm = get_tpm_wrapper()
    # Ensure sealed_path is Path object
    sealed_path = Path(sealed_path)
    if sealed_path.exists():
        try:
            sealed_data = sealed_path.read_bytes()
            return tpm.unseal_dek(sealed_data)
        except Exception:
            pass

    # Generate new DEK and seal it
    dek = os.urandom(32)
    sealed_data = tpm.seal_dek(dek)
    sealed_path.write_bytes(sealed_data)

    # Add to gitignore if not present
    gitignore = Path(".gitignore")
    if gitignore.exists():
        try:
            content = gitignore.read_text(encoding="utf-8")
            if str(sealed_path.name) not in content:
                with open(gitignore, "a", encoding="utf-8") as f:
                    f.write(f"\n{sealed_path.name}\n")
        except Exception:
            pass

    return dek


def get_vault_key() -> bytes | None:
    """
    Attempts to retrieve a Fernet encryption key from:
    1. Environment variable MINICONCIERE_VAULT_KEY (direct key)
    2. Environment variable MINICONCIERE_VAULT_PASSWORD (passphrase to derive key)
    3. Local .vault_key file
    4. TPM sealed DEK fallback
    """
    # 1. Direct key
    env_key = os.environ.get("MINICONCIERE_VAULT_KEY")
    if env_key:
        return env_key.encode('utf-8')

    # 2. Passphrase
    env_pw = os.environ.get("MINICONCIERE_VAULT_PASSWORD")
    if env_pw:
        return derive_key(env_pw)

    # 3. Local key file
    if DEFAULT_KEY_PATH.exists():
        try:
            return DEFAULT_KEY_PATH.read_bytes().strip()
        except OSError:
            pass

    # 4. Fallback to TPM sealed DEK if it exists
    if DEFAULT_SEALED_DEK_PATH.exists():
        try:
            dek = get_tpm_dek(DEFAULT_SEALED_DEK_PATH)
            return base64.urlsafe_b64encode(dek)
        except Exception:
            pass

    return None


def init_vault_key() -> bytes:
    """
    Initializes a new Fernet key if none exists.
    Saves it to .vault_key and appends .vault_key to .gitignore.
    """
    key = get_vault_key()
    if key:
        return key

    # Generate new key
    new_key = Fernet.generate_key()
    DEFAULT_KEY_PATH.write_bytes(new_key)

    # Append to .gitignore
    gitignore = Path(".gitignore")
    lines = []
    if gitignore.exists():
        try:
            lines = gitignore.read_text(encoding="utf-8").splitlines()
        except OSError:
            pass

    if ".vault_key" not in lines:
        try:
            with open(gitignore, "a", encoding="utf-8") as f:
                f.write("\n.vault_key\n")
        except OSError:
            pass

    return new_key


def encrypt_data(data: bytes, key: bytes) -> bytes:
    """Encrypts raw bytes using Fernet symmetric encryption."""
    return Fernet(key).encrypt(data)


def decrypt_data(data: bytes, key: bytes) -> bytes:
    """Decrypts Fernet encrypted bytes."""
    return Fernet(key).decrypt(data)


def load_vault(vault_path: Path = DEFAULT_VAULT_PATH, key: bytes | None = None) -> dict[str, str]:
    """Loads and decrypts the encrypted vault dictionary."""
    if not vault_path.exists():
        return {}

    decryption_key = key or get_vault_key()
    if not decryption_key:
        raise ValueError("Decryption key missing: set MINICONCIERE_VAULT_KEY or initialize key.")

    try:
        encrypted_bytes = vault_path.read_bytes()
        decrypted_bytes = decrypt_data(encrypted_bytes, decryption_key)
        data: dict[str, str] = json.loads(decrypted_bytes.decode('utf-8'))
        return data
    except Exception as e:
        raise ValueError(f"Vault decryption failed: {e}") from e


def save_vault(data: dict[str, str], vault_path: Path = DEFAULT_VAULT_PATH, key: bytes | None = None) -> None:
    """Encrypts and saves a dictionary to the vault file."""
    encryption_key = key or get_vault_key()
    if not encryption_key:
        raise ValueError("Encryption key missing: set MINICONCIERE_VAULT_KEY or initialize key.")

    serialized = json.dumps(data, sort_keys=True, separators=(',', ':'))
    encrypted_bytes = encrypt_data(serialized.encode('utf-8'), encryption_key)
    vault_path.write_bytes(encrypted_bytes)


def set_credential(name: str, value: str, vault_path: Path = DEFAULT_VAULT_PATH, key: bytes | None = None) -> None:
    """Saves or updates a credential in the local vault."""
    encryption_key = key or get_vault_key() or init_vault_key()
    vault_data = load_vault(vault_path, key=encryption_key)
    vault_data[name] = value
    save_vault(vault_data, vault_path, key=encryption_key)


def get_credential(name: str, vault_path: Path = DEFAULT_VAULT_PATH, key: bytes | None = None) -> str | None:
    """Gets a credential value from the local vault."""
    try:
        vault_data = load_vault(vault_path, key=key)
        return vault_data.get(name)
    except (ValueError, OSError):
        return None
