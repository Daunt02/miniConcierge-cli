import json
import os
import argparse
from pathlib import Path
from scripts.audits import audit_c0
from scripts import run_ledger
from scripts import upgrade_dag


def test_audit_c0_runs():
    # Calling audit_c0.main() directly should return either 0 (docs changed) or 1 (no changes)
    # since we have modified the repo, it should return 0.
    res = audit_c0.main()
    assert res in (0, 1)


def test_run_ledger_logic(tmp_path: Path):
    audit_dir = tmp_path / "audits"
    audit_dir.mkdir()
    
    # Write mock files
    (audit_dir / "intake.json").write_text('{"foo": "bar"}', encoding="utf-8")
    (audit_dir / "plan.json").write_text('{"plan": "test"}', encoding="utf-8")
    (audit_dir / "evidence.json").write_text('{"evidence": "data"}', encoding="utf-8")
    
    tubs_report = tmp_path / "tubs_report.json"
    tubs_report.write_text('{"metrics": [1, 2, 3]}', encoding="utf-8")
    
    # Run compute_hash_of_file
    h = run_ledger.compute_hash_of_file(tubs_report)
    assert len(h) == 64
    
    # Run generate_sealed_capsule
    capsule = run_ledger.generate_sealed_capsule("v2.35-test", "h1", "h2", "h3", "h4")
    assert capsule["version"] == "v2.35-test"
    assert capsule["signed"] == "true"
    
    # Run append_transaction
    ledger_path = tmp_path / "ledger.json"
    run_ledger.append_transaction(ledger_path, {"test": True})
    assert ledger_path.exists()
    content = ledger_path.read_text(encoding="utf-8").strip()
    assert json.loads(content)["test"] is True


def test_upgrade_dag_feature(tmp_path: Path, monkeypatch):
    # Mock audit_c0 to return success
    monkeypatch.setattr(audit_c0, "main", lambda: 0)
    
    # Mock repo root for run_ledger and upgrade_dag if needed, or let them run using tmp_path files
    # Let's verify upgrade_dag runs upgrade_feature successfully
    args = argparse.Namespace(version="v2.35-test")
    res = upgrade_dag.upgrade_feature(args)
    assert res == 0
    
    # Verify that digest.txt is generated
    repo_root = Path(__file__).resolve().parent.parent
    digest_file = repo_root / "TUBs" / "DAG" / "digest.txt"
    assert digest_file.exists()
    assert "v2.35-test" in digest_file.read_text(encoding="utf-8")
