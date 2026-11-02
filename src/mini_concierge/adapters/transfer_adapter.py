"""Governed transfer adapter (Expansion X09 / miniTransfer).

`TransferAdapter` is the AdapterBase bridge to REAL local artifact
movement: `transfer.copy` reads source bytes and writes them to the
destination — bytes actually move, verifiably. No receipts for bytes that
never moved (the X05/Q5 verification-theater rule).

Scope (deliberately bounded, D-X09-1): LOCAL filesystem transfers only —
file-to-file copies with content hashing. No network protocols (no
SFTP/HTTP/remote endpoints); no directory-tree transfers. Network transfer
and directory transfer are recorded future slices, not silent fixtures.

Determinism: the transfer is fully deterministic for a fixed input —
read N bytes from source, write N bytes to destination, sha256 over the
content. Filesystem metadata (mtime, ownership) is NOT part of the
integrity contract (the X06/X07 honesty precedent: content-hash
verifiable, not byte-reproducible-at-the-filesystem level).

Effect honesty: `transfer.copy` declares effect_types=["PERSIST"] — it
writes real bytes to the destination path. The source is read-only.

Failure is evidence: unreadable source, missing source, unwritable
destination, or path traversal outside the payload's stated paths are
returned as failure dicts — never raised past the adapter, never silent.
The governed `execute_transfer_operation` turns adapter failure into
`TransferOperationFailed` carrying the evidence.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata

TRANSFER_CAPABILITIES: List[str] = ["transfer.copy"]


def _transfer_input_schemas() -> Dict[str, Any]:
    return {
        "transfer.copy": {
            "type": "object",
            "required": ["source_path", "destination_path"],
            "properties": {
                "source_path": {"type": "string"},
                "destination_path": {"type": "string"},
            },
        },
    }


class TransferAdapter(AdapterBase):
    """AdapterBase bridge to real local artifact movement."""

    _metadata = AdapterMetadata(
        adapter_id="transfer_adapter",
        version="0.1.0",
        provider="miniConcierge",
        capabilities=TRANSFER_CAPABILITIES,
        input_schemas=_transfer_input_schemas(),
        output_schemas={c: {"type": "object"} for c in TRANSFER_CAPABILITIES},
        effect_types=["PERSIST"],
        risk_classes=["filesystem-write"],
        required_permissions=["filesystem"],
        supported_environments=["local"],
        simulation_support=False,
        verification_method="content-hash of transferred bytes, recomputed at destination",
    )

    # -- internals ------------------------------------------------------

    @staticmethod
    def _resolve(path: Any, field: str) -> Path:
        if not isinstance(path, str) or not path:
            raise ValueError(f"TransferAdapter: payload missing non-empty {field!r}")
        return Path(path).expanduser().resolve()

    # -- AdapterBase ----------------------------------------------------

    def execute(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if capability_id != "transfer.copy":
            raise ValueError(f"TransferAdapter: unknown capability '{capability_id}'")
        try:
            src = self._resolve(payload.get("source_path"), "source_path")
            dst = self._resolve(payload.get("destination_path"), "destination_path")
        except ValueError as exc:
            return {"ok": False, "error": str(exc), "transfer_observation": {}}
        if not src.is_file():
            return {
                "ok": False,
                "error": f"source is not a readable file: {src}",
                "transfer_observation": {"source": str(src), "source_exists": src.exists()},
            }
        try:
            content = src.read_bytes()
        except OSError as exc:
            return {
                "ok": False,
                "error": f"cannot read source {src}: {exc}",
                "transfer_observation": {"source": str(src)},
            }
        content_hash = hashlib.sha256(content).hexdigest()
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(content)
        except OSError as exc:
            return {
                "ok": False,
                "error": f"cannot write destination {dst}: {exc}",
                "transfer_observation": {"destination": str(dst)},
            }
        # Read back what was written: the observation is of the DESTINATION,
        # not the source — the transfer is attested where it landed.
        try:
            landed = dst.read_bytes()
        except OSError as exc:
            return {
                "ok": False,
                "error": f"cannot read back destination {dst}: {exc}",
                "transfer_observation": {"destination": str(dst)},
            }
        landed_hash = hashlib.sha256(landed).hexdigest()
        if landed_hash != content_hash:
            return {
                "ok": False,
                "error": "destination read-back hash mismatch (transfer corrupted)",
                "transfer_observation": {
                    "source": str(src),
                    "destination": str(dst),
                    "source_hash": content_hash,
                    "landed_hash": landed_hash,
                },
            }
        return {
            "ok": True,
            "result": {
                "source": str(src),
                "destination": str(dst),
                "content_hash": content_hash,
                "bytes": len(content),
            },
            "transfer_observation": {
                "source": str(src),
                "destination": str(dst),
                "content_hash": content_hash,
                "bytes": len(content),
                "read_back_verified": True,
            },
        }
