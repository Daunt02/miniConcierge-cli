import json
from pathlib import Path
from tubz.engine import TUBzVaultEngine

def run_tubz_dossier_generator():
    """Generates unique TUBz documents and hashed Digest files across all miniConcierge subsystems."""
    engine = TUBzVaultEngine()
    owner = "Benjamin Clark"
    
    subsystems = {
        "miniHDC": {
            "description": "Hardware-Aware Runtime, Diagnostics, CUDA Detection & GPU Scheduler",
            "files": ["hdc/diagnostics.py", "hdc/scheduler.py", "hdc/retry.py"],
            "details": "Governs CPU/GPU detection, resource queue scheduling, and retry backoff."
        },
        "miniTelemetry": {
            "description": "Privacy-First Telemetry Schema, CLI Hook, Daemon & CSV Exporter",
            "files": ["telemetry_schema.json", "telemetry/__init__.py", "telemetry/daemon.py"],
            "details": "Tracks anonymized CLI command events and handles real-time aggregation."
        },
        "miniBuild": {
            "description": "Incremental Hashing Build Engine, Cross-Platform Binary Cache & GraphML",
            "files": ["minibuild/build.py", "minibuild/cache.py", "minibuild/graph_export.py"],
            "details": "Optimizes compilation via SHA256 file hashes and OS/Arch keyed binary caches."
        },
        "miniTest": {
            "description": "Snapshot Harness, Coverage Runner, Parallel Executor & Flaky Detector",
            "files": ["minitest/snapshot.py", "minitest/runner.py", "minitest/parallel.py"],
            "details": "Executes testing suites, monitors output snapshots, and flags non-deterministic tests."
        },
        "miniSLM": {
            "description": "Model Loader with CPU Fallback & Model SHA Version Pinning",
            "files": ["miniSLM/loader.py", "miniSLM/config.toml"],
            "details": "Manages small language model invocation, SHA checks, and device fallback."
        },
        "miniEconomic": {
            "description": "Revenue-Grade Escrow Ledger & Signed Cost Proof Engine",
            "files": ["economic/sealing.py"],
            "details": "Tracks signed task costs, manages escrow locking/releasing, and exports audit reports."
        }
    }


    generated_records = []
    for subsystem_name, meta in subsystems.items():
        record = engine.generate_tubz_dossier(
            subsystem=subsystem_name,
            owner=owner,
            metadata=meta,
            markdown_details=meta["details"]
        )
        generated_records.append(record)
        print(f"[TUBz System] Generated {record['tubz_id']} -> Hash: {record['tubz_hash'][:16]}...")

    # Create Master DigestCapsule incorporating all TUBz cryptographic signatures
    master_sig_data = "".join(r["tubz_hash"] for r in generated_records)
    master_digest = engine._compute_content_hash(master_sig_data)

    master_capsule = {
        "system": "miniConcierge",
        "protocol": "ALPOmega",
        "owner": owner,
        "total_tubz_records": len(generated_records),
        "master_digest_hash": master_digest,
        "subsystem_tubz": generated_records
    }

    master_capsule_path = Path.home() / ".miniConcierge" / "tubz_vault" / "MasterDigestCapsule.json"
    with open(master_capsule_path, "w", encoding="utf-8") as f:
        json.dump(master_capsule, f, indent=2)

    print(f"\n[TUBz System] Master DigestCapsule Sealed at: {master_capsule_path}")
    print(f"[TUBz System] Master Digest Signature: {master_digest}")

if __name__ == "__main__":
    run_tubz_dossier_generator()
