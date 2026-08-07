"""
miniTest Engine: Continuous Compliance and Testing Pipeline.
Runs integration tests across Vault, compliance gates, HVM/AEM and Merkle ledger,
backing execution with the compiled C# miniTest_kernel and hyperdimensional context arrays.
"""

from __future__ import annotations
import json
import time
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict

from cli.core.vault_encryption import set_credential, get_credential, get_tpm_dek
from cli.core.dag_ir import ExecutionDag, DagNode
from cli.core.gate_engine import run_gate_sequence
from cli.core.hvm_engine import AbstractExecutionMachine, ELet, EVal, EIntr, EVar
from cli.core.hdc import ChronologicalLedger
from cli.core.fractal_manager import seal_worm_capsule

def run_minitest_pipeline(version: str, target: str = "all") -> dict[str, Any]:
    """
    Executes the full miniConcierge integration pipeline tests
    by invoking the compiled C# miniTest_kernel, and records the result to the Merkle ledger.
    """
    # Define dll path
    dll_path = Path("miniTest_kernel/bin/Debug/net9.0/miniTest_kernel.dll")
    
    # 1. Invoke C# Zero-G Kernel
    csharp_report: dict[str, Any] = {}
    if dll_path.exists():
        try:
            res = subprocess.run(
                ["dotnet", str(dll_path), "run", "--dag-target", target],
                capture_output=True,
                text=True,
                check=True
            )
            csharp_report = json.loads(res.stdout)
        except Exception as e:
            csharp_report = {
                "error": f"C# Kernel Execution failed: {e}",
                "results": {
                    "kernel": {"status": "FAIL", "error": str(e)}
                }
            }
    else:
        csharp_report = {
            "error": "C# Kernel not compiled.",
            "results": {}
        }

    # Extract results from kernel
    results = csharp_report.get("results", {})
    
    # Ensure Python aspect verification is also populated
    # ── Vault Hardening Check ──
    try:
        test_key = f"minitest_key_{int(time.time())}"
        test_val = "secure_token_123"
        set_credential(test_key, test_val)
        retrieved = get_credential(test_key)
        
        tpm_active = False
        try:
            get_tpm_dek()
            tpm_active = True
        except Exception:
            pass
            
        results["vault"] = {
            "status": "PASS" if retrieved == test_val else "FAIL",
            "tpm_active": tpm_active,
            "verification": "Credentials write/read verified successfully."
        }
    except Exception as e:
        results["vault"] = { "status": "FAIL", "error": str(e) }

    # ── Compliance Gates Check ──
    try:
        nodes = [DagNode(nodeId="n1", type="ToolExecution", action="status:check")]
        dag_ok = ExecutionDag(dagId="d_ok", nodes=nodes, edges=[])
        capsule, trace = run_gate_sequence(dag_ok)
        
        nodes_bad = [DagNode(nodeId="n1", type="SystemAction", action="database:DROP")]
        dag_bad = ExecutionDag(dagId="d_bad", nodes=nodes_bad, edges=[])
        _, trace_bad = run_gate_sequence(dag_bad)
        
        results["gates"] = {
            "status": "PASS" if (capsule is not None and not trace_bad[0]["allowed"]) else "FAIL",
            "compliant_trace": trace,
            "non_compliant_trace": trace_bad
        }
    except Exception as e:
        results["gates"] = { "status": "FAIL", "error": str(e) }

    # ── Merkle Ledger & WORM Recording ──
    report = {
        "timestamp": time.time(),
        "version": version,
        "results": results
    }
    
    try:
        ledger = ChronologicalLedger()
        drifts = {"minitest_run.json": json.dumps(report)}
        ledger.record_execution(f"minitest_pipeline_v{version}", drifts)
        
        res_proof = ledger.get_proof(f"minitest_pipeline_v{version}")
        proof_verified = False
        if res_proof:
            root, proof = res_proof
            chain = ledger._read_ledger()
            if chain[-1]["merkle_root"] == root:
                proof_verified = True
                
        results["ledger"] = {
            "status": "PASS" if proof_verified else "FAIL",
            "merkle_root": root if res_proof else None,
            "proof_length": len(proof) if res_proof else 0
        }
    except Exception as e:
        results["ledger"] = { "status": "FAIL", "error": str(e) }
        
    return report


def compile_minitest_tub(report: dict[str, Any], version: str) -> str:
    """
    Packages the miniTest execution report and manifest into a sealed WORM TUBz.
    """
    output_path = Path(f"minitest_v{version}.tubz")
    
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        
        report_file = tdp / "minitest_report.json"
        report_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        
        seal_worm_capsule(str(tdp), str(output_path), version)
        
    return str(output_path)
