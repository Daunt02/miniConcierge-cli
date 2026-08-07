"""WORM Fractal Manager — sealing and extraction of TUBz capsules."""
from __future__ import annotations

import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cli.exceptions import IntegrityError, SandboxError
from cli.core.crypto import generate_geometry_hash, sign_payload, verify_payload


def seal_worm_capsule(source_dir: str, output_tubz_path: str, version: str) -> dict[str, Any]:
    """Seal a directory into an immutable TUBz WORM capsule."""
    src_path = Path(source_dir)
    if not src_path.exists():
        raise SandboxError(f"Source directory {source_dir} not found.")

    # Compute text hypervector representing semantic content of the capsule
    combined_text = ""
    for filepath in src_path.rglob("*"):
        if filepath.is_file():
            try:
                # Read text files only
                with open(filepath, 'r', encoding='utf-8') as f:
                    combined_text += f.read() + "\n"
            except Exception:
                pass
                
    from cli.core.tubz_encoder import encode_text
    doc_vec = encode_text(combined_text, n=3, d=1024)
    
    # Compress 1024-dimension bipolar vector into 128 bytes (1 bit per dimension)
    v_bytes = bytearray()
    for i in range(0, 1024, 8):
        byte_val = 0
        for bit_idx in range(8):
            val = doc_vec[i + bit_idx]
            bit = 1 if val == 1 else 0
            byte_val |= (bit << bit_idx)
        v_bytes.append(byte_val)
        
    import hashlib
    v_hash = hashlib.sha256(v_bytes).hexdigest()

    geo_hash = generate_geometry_hash(source_dir)
    manifest: dict[str, Any] = {
        "version": version,
        "geometry_hash": geo_hash,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "seal_algorithm": "Ed25519",
        "status": "SEALED_WORM",
        "hypervector_dimension": 1024,
        "hypervector_hash": v_hash
    }

    manifest_bytes = json.dumps(manifest, sort_keys=True).encode("utf-8")
    manifest["signature"] = sign_payload(manifest_bytes)

    with zipfile.ZipFile(output_tubz_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        zipf.writestr("TUB_MANIFEST.json", json.dumps(manifest, indent=2))
        zipf.writestr("TUB_GEOMETRY.bin", bytes(v_bytes))
        for filepath in src_path.rglob("*"):
            if filepath.is_file():
                arcname = f"payload/{filepath.relative_to(src_path).as_posix()}"
                zipf.write(filepath, arcname)

    return manifest


def extract_tubz(tubz_path: str, dest_dir: str) -> bool:
    """
    Verify the WORM seal of a TUBz archive. If the signature matches and
    the geometry hash is unchanged, extract the payload to the destination directory.
    """
    tubz_file = Path(tubz_path)
    if not tubz_file.exists():
        raise SandboxError(f"TUBz capsule {tubz_path} not found.")

    with zipfile.ZipFile(tubz_file, "r") as zipf:
        if "TUB_MANIFEST.json" not in zipf.namelist():
            raise IntegrityError("Invalid TUBz capsule: Missing TUB_MANIFEST.json")

        manifest_encoded = zipf.read("TUB_MANIFEST.json")
        manifest_data: dict[str, Any] = json.loads(manifest_encoded)

        signature = manifest_data.get("signature")
        if not signature:
            raise IntegrityError("INTEGRITY_DRIFT: WORM seal signature missing!")

        # Build a canonical verification payload from the original manifest,
        # restoring the detached signature slot so the signed payload matches
        # exactly what was serialized during sealing.
        verification_manifest = {k: v for k, v in manifest_data.items() if k != "signature"}
        manifest_bytes = json.dumps(verification_manifest, sort_keys=True).encode("utf-8")
        if not verify_payload(manifest_bytes, signature):
            raise IntegrityError("INTEGRITY_DRIFT: WORM seal signature mismatch!")

        dest_path = Path(dest_dir)
        dest_path.mkdir(parents=True, exist_ok=True)

        for member in zipf.namelist():
            if member.startswith("payload/"):
                target_path = dest_path / member[len("payload/"):]
                target_path.parent.mkdir(parents=True, exist_ok=True)
                if not member.endswith("/"):
                    with zipf.open(member) as source, open(target_path, "wb") as target:
                        shutil.copyfileobj(source, target)

        extracted_hash = generate_geometry_hash(str(dest_path))
        if extracted_hash != manifest_data["geometry_hash"]:
            raise IntegrityError(
                "INTEGRITY_DRIFT: Extracted payload geometry does not match manifest hash!"
            )

    return True
