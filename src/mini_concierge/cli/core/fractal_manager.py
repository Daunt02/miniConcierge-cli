"""WORM Fractal Manager — sealing and extraction of TUBz capsules."""
from __future__ import annotations

import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mini_concierge.cli.exceptions import IntegrityError, SandboxError
from mini_concierge.cli.core.crypto import generate_geometry_hash, sign_payload, verify_payload
from mini_concierge.cli.core.adapter_manifest import AdapterManifest
from mini_concierge.cli.core.environment_fingerprint import EnvironmentFingerprint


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
                
    from mini_concierge.cli.core.tubz_encoder import encode_text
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

    # Load minibuild_manifest.json if available
    sentinel_config = {}
    manifest_file = Path("minibuild_manifest.json")
    if manifest_file.exists():
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)
                if "sentinel" in manifest_data:
                    sentinel_config = manifest_data["sentinel"]
        except Exception:
            pass

    geo_hash = generate_geometry_hash(source_dir)
    
    # ── Automatic Build DigestCapsule and Dossier Integration ──
    from mini_concierge.cli.core.dag_ir import ExecutionDag, DagNode
    from mini_concierge.cli.core.digestcapsule import DossierCapsule
    from mini_concierge.cli.core.dossier import Dossier
    
    node = DagNode(nodeId="build_node", type="SystemAction", action="minibuild:run")
    dag = ExecutionDag(dagId=f"DAG-BUILD-{version}", nodes=[node], edges=[])
    dag.intentHash = geo_hash
    
    digest_capsule = DossierCapsule.produce(
        dag=dag,
        execution_trace_hash=v_hash,
        c4_approval_token="AUTO-APPROVED-BUILD",
        adapter_manifest=AdapterManifest.seal("minibuild.system", "1.0.0").model_dump(mode="json"),
        environment_fingerprint=EnvironmentFingerprint.capture().model_dump(mode="json")
    )
    
    dossier_data = {
        "BaseCapsule": digest_capsule,
        "AnalysisEngineOutput": {
            "CurrentState": "Build completed and WORM sealed.",
            "Drivers": ["Continuous Integration", "Geometric Determinism"],
            "Risks": ["Source integrity drift", "Dependency update changes"],
            "Opportunities": ["100% build replayability", "Verifiable provenance"]
        },
        "FutureProjection": {
            "6M": "Periodic validation of sealed package status",
            "12M": "Replaying build in independent clean environment",
            "18M": "Deployment to trustless multi-agent clusters"
        },
        "ActionIntelligence": {
            "RecommendedActions": [
                "Deploy sealed package to sandbox",
                "Verify signature chain matches origin keys"
            ]
        },
        "provenance": {
            "E_Evidence": f"WORM sealed build output (Geometry hash: {geo_hash})",
            "I_Intent": f"Package executable code and configuration into version {version}",
            "H_Hypothesis": "Geometric layout is deterministic and has no unintended file anomalies."
        }
    }
    dossier = Dossier(dossier_data)
    dossier.sign()
    dossier_dict = dossier.to_dict()

    manifest: dict[str, Any] = {
        "version": version,
        "geometry_hash": geo_hash,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "seal_algorithm": "Ed25519",
        "status": "SEALED_WORM",
        "hypervector_dimension": 1024,
        "hypervector_hash": v_hash,
        "sentinel_telemetry": sentinel_config
    }

    manifest_bytes = json.dumps(manifest, sort_keys=True).encode("utf-8")
    manifest["signature"] = sign_payload(manifest_bytes)

    with zipfile.ZipFile(output_tubz_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        zipf.writestr("TUB_MANIFEST.json", json.dumps(manifest, indent=2))
        zipf.writestr("TUB_GEOMETRY.bin", bytes(v_bytes))
        zipf.writestr("TUB_DIGEST_CAPSULE.json", json.dumps(digest_capsule, indent=2))
        zipf.writestr("TUB_DOSSIER.json", json.dumps(dossier_dict, indent=2))
        file_list = sorted([p for p in src_path.rglob("*") if p.is_file()])
        for filepath in file_list:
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
