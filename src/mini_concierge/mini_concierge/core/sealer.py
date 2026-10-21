"""Sealer C4 Checkpoint - Cryptographic Evidence Sealing for Vault."""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from mini_concierge.utils import get_private_key_path, load_private_key

VAULT_DIR = "miniHDC_vault"

PRIVATE_KEY_PATH = str(get_private_key_path())
LEDGER_PATH = "miniHDC_vault/ledger.json"

class VaultSealer:
    """C4 Check: Seals content-addressed evidence (Items 9 & 11)."""

    def __init__(self) -> None:
        os.makedirs(VAULT_DIR, exist_ok=True)
        self._ensure_keys()

    def _ensure_keys(self) -> None:
        """Ensure Ed25519 keypair exists in the workspace root."""
        if not os.path.exists(PRIVATE_KEY_PATH):
            private_key = ed25519.Ed25519PrivateKey.generate()
            private_pem = private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption()
            )
            with open(PRIVATE_KEY_PATH, "wb") as f:
                f.write(private_pem)

    def _load_private_key(self) -> ed25519.Ed25519PrivateKey:
        private_pem = load_private_key()
        if private_pem is None:
            raise FileNotFoundError("Private key not found")
        key = serialization.load_pem_private_key(private_pem, password=None)
        # The sealer contract requires an Ed25519 key; a key file of any other
        # type previously fell through the declared return type and failed later
        # at sign() time. Fail here with a precise error instead.
        if not isinstance(key, ed25519.Ed25519PrivateKey):
            raise ValueError(f"Expected Ed25519 private key, got {type(key).__name__}")
        return key

    def seal_evidence(self, artifact_id: str, title: str, content: bytes, origin_adapter: str = "SCRAPE_ALLOWED_V1.1", current_state: Any = None) -> dict[str, Any]:
        """Calculates checksum and writes to the Vault. Enforces Invariant I4 (Item 8)."""
        from mini_concierge.core.sandbox import SecurityViolationException
        from mini_concierge.core.state_guard import State

        if current_state is not None:
            if current_state in {State.IntentReceived, State.CompilingDAG, State.DAGCompiled, State.ExecutionStarted, State.NodeExecuting}:
                raise SecurityViolationException("Invariant I4 Violation: Memory writes are strictly prohibited during planning or compilation phases.")

        # Calculate SHA-256 Checksum of content
        hasher = hashlib.sha256()
        hasher.update(content)
        checksum_hex = hasher.hexdigest()
        checksum_formatted = f"sha256:{checksum_hex}"

        # Write binary/content to Vault
        content_path = os.path.join(VAULT_DIR, f"{artifact_id}.bin")
        with open(content_path, "wb") as f:
            f.write(content)

        size_kb = len(content) / 1024.0

        # Construct Manifest / DigestCapsule
        manifest = {
            "artifact_id": artifact_id,
            "type": "SRC",
            "runId": "RUN-SCRP-001",
            "title": title,
            "checksum": checksum_formatted,
            "size_kb": round(size_kb, 2),
            "schema_version": "2.35.0",
            "origin_adapter": origin_adapter
        }

        # Cryptographic sealing with Ed25519 (Item 9)
        serialized_manifest = json.dumps(manifest, sort_keys=True)
        priv_key = self._load_private_key()
        sig = priv_key.sign(serialized_manifest.encode('utf-8'))
        manifest["signature"] = sig.hex()

        # Write Sealed Capsule JSON
        manifest_path = os.path.join(VAULT_DIR, f"{artifact_id}_capsule.json")
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, indent=2)

        # Log to ledger and update sequential chain hash (Item 11)
        self._write_ledger_entry(manifest)

        return manifest

    def _write_ledger_entry(self, entry: dict[str, Any]) -> None:
        """Write entry to ledger database file and maintain chain-hash sequence."""
        ledger = []
        if os.path.exists(LEDGER_PATH):
            try:
                with open(LEDGER_PATH) as f:
                    ledger = json.load(f)
            except Exception:
                ledger = []

        prev_hash = "0" * 64
        if ledger:
            prev_hash = ledger[-1].get("chain_hash", "0" * 64)

        entry_hash = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()

        # Compute chain-hash: SHA256(prevChainHash + entryHash)
        chain_hasher = hashlib.sha256()
        chain_hasher.update((prev_hash + entry_hash).encode())
        chain_hash = chain_hasher.hexdigest()

        ledger_record = {
            "entry": entry,
            "entry_hash": entry_hash,
            "chain_hash": chain_hash
        }
        ledger.append(ledger_record)

        with open(LEDGER_PATH, "w") as f:
            json.dump(ledger, f, indent=2)
