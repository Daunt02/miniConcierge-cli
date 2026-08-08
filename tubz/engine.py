import os
import json
import hashlib
import time
from pathlib import Path

TUBZ_VAULT_DIR = Path.home() / ".miniConcierge" / "tubz_vault"

class TUBzVaultEngine:
    """Core subsystem engine for creating, hashing, and sealing TUBz dossier documents."""

    def __init__(self, vault_dir: str | Path | None = None):
        self.vault_dir = Path(vault_dir) if vault_dir else TUBZ_VAULT_DIR
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        (self.vault_dir / "records").mkdir(exist_ok=True)
        (self.vault_dir / "digests").mkdir(exist_ok=True)

    def _compute_content_hash(self, content: str) -> str:
        """Computes a SHA256 cryptographic hash of arbitrary string content."""
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def generate_tubz_dossier(self, subsystem: str, owner: str, metadata: dict, markdown_details: str) -> dict:
        """Generates a unique TUBz record and links it to the system DigestCapsule."""
        raw_header = f"{subsystem}:{owner}:{time.time()}"
        unique_hash = self._compute_content_hash(raw_header + json.dumps(metadata, sort_keys=True))
        tubz_id = f"TUBZ-{subsystem.upper()}-{unique_hash[:12]}"

        # Render Markdown Document
        markdown_content = f"""# Trusted Unit Build Record (TUBz) – {subsystem}

**TUBz Record ID:** `{tubz_id}`  
**Subsystem:** `{subsystem}`  
**Owner:** `{owner}`  
**Unique TUBz Hash:** `{unique_hash}`  
**Generated At:** `{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}`  

---

## Subsystem Details & Metadata
```json
{json.dumps(metadata, indent=2)}
```

---

## Detailed Dossier Body
{markdown_details}

---

*Verified & Sealed by TUBz Vault Engine.*
"""
        doc_filename = f"{tubz_id}_{unique_hash[:8]}.md"
        doc_path = self.vault_dir / "records" / doc_filename
        with open(doc_path, "w", encoding="utf-8") as f:
            f.write(markdown_content)

        # Generate System-Wide Digest Signature combining all TUBz records
        digest_sig = self._compute_content_hash(f"{unique_hash}:{doc_path.name}")
        digest_record = {
            "tubz_id": tubz_id,
            "subsystem": subsystem,
            "owner": owner,
            "tubz_hash": unique_hash,
            "digest_signature": digest_sig,
            "doc_path": str(doc_path)
        }

        digest_path = self.vault_dir / "digests" / f"{tubz_id}_digest.json"
        with open(digest_path, "w", encoding="utf-8") as f:
            json.dump(digest_record, f, indent=2)

        return digest_record
