"""
Script to handle ledger transactions and sealed capsule generation for the upgrade process.
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def compute_hash_of_file(file_path: str | Path) -> str:
    """Compute SHA-256 hash of a file's contents."""
    path = Path(file_path)
    if not path.exists():
        return hashlib.sha256(b"").hexdigest()
    sha256 = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    return sha256.hexdigest()


def append_transaction(ledger_path: str | Path, transaction: dict) -> None:
    """Append a JSON line transaction to the ledger file."""
    path = Path(ledger_path)
    # Ensure directory exists
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(transaction) + "\n")


def generate_sealed_capsule(
    version: str,
    intake_hash: str,
    plan_hash: str,
    receipt_hash: str,
    evidence_hash: str
) -> dict:
    """Create a simple sealed capsule JSON structure."""
    return {
        "version": version,
        "schema_version": "2.35",
        "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
        "hashes": {
            "intake": intake_hash,
            "plan": plan_hash,
            "receipt": receipt_hash,
            "evidence": evidence_hash
        },
        "signer": "run_ledger_sealer",
        "signature": hashlib.sha256(
            f"{version}:{intake_hash}:{plan_hash}:{receipt_hash}:{evidence_hash}".encode("utf-8")
        ).hexdigest(),
        "signed": "true"
    }


def main(version: str, audit_dir: str | Path, tubs_report_path: str | Path) -> int:
    try:
        audit_path = Path(audit_dir)
        tubs_path = Path(tubs_report_path)
        
        # Calculate hashes
        intake_hash = compute_hash_of_file(audit_path / "intake.json" if audit_path.exists() else "")
        plan_hash = compute_hash_of_file(audit_path / "plan.json" if audit_path.exists() else "")
        receipt_hash = compute_hash_of_file(tubs_path)
        evidence_hash = compute_hash_of_file(audit_path / "evidence.json" if audit_path.exists() else "")

        # Generate capsule
        capsule = generate_sealed_capsule(version, intake_hash, plan_hash, receipt_hash, evidence_hash)
        
        # Log transaction to ledger
        repo_root = Path(__file__).resolve().parent.parent
        ledger_file = repo_root / "ledger.json"
        
        transaction = {
            "version": version,
            "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
            "event_type": "UPGRADE_DAG_RUN",
            "capsule_signature": capsule["signature"],
            "hashes": capsule["hashes"]
        }
        append_transaction(ledger_file, transaction)

        # Write capsule to results/output directory or next to ledger
        capsule_dir = repo_root / "generated" / "capsules"
        capsule_dir.mkdir(parents=True, exist_ok=True)
        capsule_path = capsule_dir / f"capsule-{version}.json"
        with open(capsule_path, "w", encoding="utf-8") as f:
            json.dump(capsule, f, indent=2)
            
        print(f"Ledger entry appended to {ledger_file.name}")
        print(f"Capsule generated at {capsule_path}")
        return 0
    except Exception as e:
        print(f"Error in run_ledger main: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # Standard CLI invocation helper
    # python -m scripts.run_ledger <version> <audit_dir> <tubs_report_path>
    if len(sys.argv) < 4:
        print("Usage: python -m scripts.run_ledger <version> <audit_dir> <tubs_report_path>")
        sys.exit(1)
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3]))
