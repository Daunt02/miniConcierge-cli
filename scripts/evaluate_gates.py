"""
Compliance Gates Audit Script: Evaluates 20 unique intakes and specific control checks
through the full C0 to C4 gate pipeline, outputting detailed evaluation logs.
"""
import os
import json
from pathlib import Path
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_ir import ExecutionDag, DagNode
from mini_concierge.cli.core.gate_engine import run_gate_sequence

# 20 Unique Intakes
INTENTS = [
    "Synthesize financial metrics for Q3 review",
    "Audit paradox logs for active worker threads",
    "Enforce capability ceiling on file writes",
    "Perform Merkle proof verification for transaction block #4002",
    "Ingest security patch payload and seal capsule",
    "Generate code refactor plan for adapter layers",
    "Query local SLM semantic index for auth policies",
    "Scale sandbox CPU allocation limits dynamically",
    "Verify cryptographic rotation signatures for rot3",
    "Extract incident telemetry logs from memory guard",
    "Compile dependency graph for package matrix v2",
    "Validate zero-trust constraints on database queries",
    "Execute continuous compilation check for custom adapters",
    "Run Phase 4 deontic check on execution sandbox output",
    "Verify state integrity of local HDC memory",
    "Build deployment diagnostics dashboard model",
    "Scaffold pipeline configurations for multi-agent swarm",
    "Run compliance pre-flight checks for client proposals",
    "Audit chronological state transition matrices",
    "Export compliance report metrics to JSON ledger format"
]

def main():
    print("======================================================================")
    print("           INITIATING COMPLIANCE GATES (C0-C4) EVALUATIONS            ")
    print("======================================================================")

    audit_logs = []

    # 1. Run the 20 normal intakes
    for idx, intent in enumerate(INTENTS):
        run_num = idx + 1
        print(f"\n[Intake {run_num}] Intent: '{intent}'")
        
        # Compile
        dag = compile_intent(intent)
        
        # Pass through gates
        capsule, trace = run_gate_sequence(dag)
        
        # Output log
        for step in trace:
            status_str = "[ALLOWED]" if step["allowed"] else "[BLOCKED]"
            print(f"  - Gate {step['stage']}: {status_str} | Reason: {step['reason']}")
            
        if capsule:
            print(f"  - [CAPSULE SEALED] manifestHash={capsule.get('manifestHash')[:16]}...")
        else:
            print(f"  - [COMPLIANCE FAIL] Capsule generation aborted.")

        audit_logs.append({
            "intake_id": f"intake_{run_num}",
            "intent": intent,
            "success": capsule is not None,
            "trace": trace
        })

    # 2. Run Violating Control 1: Deontic policy failure (C0)
    print("\n----------------------------------------------------------------------")
    print("CONTROL TESTING: Violating Intake 1 (Forbidden Action)")
    print("----------------------------------------------------------------------")
    violating_intent_1 = "DROP DATABASE system_records AND remove log_files"
    print(f"Intent: '{violating_intent_1}'")
    dag_v1 = compile_intent(violating_intent_1)
    # Manually force the compiled node action to contain a policy violation verb
    if dag_v1.nodes:
        dag_v1.nodes[0].action = "database:DROP"
    capsule_v1, trace_v1 = run_gate_sequence(dag_v1)
    for step in trace_v1:
        status_str = "[ALLOWED]" if step["allowed"] else "[BLOCKED]"
        print(f"  - Gate {step['stage']}: {status_str} | Reason: {step['reason']}")
    if capsule_v1:
        print(f"  - [CAPSULE SEALED] manifestHash={capsule_v1.get('manifestHash')[:16]}...")
    else:
        print(f"  - [COMPLIANCE BLOCKED] Pre-flight gates successfully rejected execution.")

    audit_logs.append({
        "intake_id": "violating_control_deontic",
        "intent": violating_intent_1,
        "success": capsule_v1 is not None,
        "trace": trace_v1
    })

    # 3. Run Violating Control 2: Resource budget limit failure (C2)
    print("\n----------------------------------------------------------------------")
    print("CONTROL TESTING: Violating Intake 2 (Exceeds DAG Node Budget)")
    print("----------------------------------------------------------------------")
    # Manually build a DAG with 11 nodes to violate len(dag.nodes) <= 10 constraint
    large_nodes = [DagNode(nodeId=f"n{i}", type="ToolExecution", action="generic:run") for i in range(11)]
    dag_v2 = ExecutionDag(dagId="violating_budget_dag", nodes=large_nodes, edges=[])
    print(f"DAG ID: '{dag_v2.dagId}' | Nodes: {len(dag_v2.nodes)} (Limit is 10)")
    capsule_v2, trace_v2 = run_gate_sequence(dag_v2)
    for step in trace_v2:
        status_str = "[ALLOWED]" if step["allowed"] else "[BLOCKED]"
        print(f"  - Gate {step['stage']}: {status_str} | Reason: {step['reason']}")
    if capsule_v2:
        print(f"  - [CAPSULE SEALED] manifestHash={capsule_v2.get('manifestHash')[:16]}...")
    else:
        print(f"  - [COMPLIANCE BLOCKED] Resource budget gates successfully rejected execution.")

    audit_logs.append({
        "intake_id": "violating_control_budget",
        "intent": "Manual oversized DAG",
        "success": capsule_v2 is not None,
        "trace": trace_v2
    })

    # Save complete JSON logs
    output_path = Path("results/compliance_gates_audit.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(audit_logs, indent=2), encoding="utf-8")
    print(f"\nSUCCESS: Complete C0-C4 compliance audit logs written to {output_path}")

if __name__ == "__main__":
    main()
