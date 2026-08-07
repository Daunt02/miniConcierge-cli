# 8. Security, Compliance & Governance

In the realm of autonomous AI, security cannot be heuristic; it must be deterministic. The miniConcierge architecture achieves this by embedding three specific compliance protocols directly into the Typer CLI ecosystem. This section explores the threat model and the mechanisms—FSIS, EDFT, and FLRT—used to enforce compliance.

## 8.1 Threat Model for CLI-Based Agents

When exposing terminal capabilities to an LLM, the primary vectors of failure are:
1. **Hallucinated Execution**: The AI invents commands, flags, or syntax that do not exist.
2. **Context Drift**: The AI forgets the state of the workspace and attempts destructive actions (e.g., overwriting a file it just created).
3. **Privilege Escalation**: The AI attempts to access local environment variables, root directories, or external networks outside of its designated scope.

The Typer layer mitigates Hallucinated Execution via strict `pydantic` schemas. To address Context Drift and Privilege Escalation, we leverage the governance stack.

## 8.2 FSIS (File-System Integrity Service)

FSIS acts as the guardian of the workspace. Before any CLI command begins its core execution, the `FSISConfig` parameters defined in `miniconcierge.toml` dictate the allowed boundaries of the file system. 

FSIS ensures that if an AI orchestrator is tasked with modifying source code or compiling a target build, the integrity of the root directory is hash-verified. If the AI has somehow mutated a file out of sequence, the FSIS layer halts execution. This prevents cascading errors where an AI builds on corrupted data.

## 8.3 EDFT (Execution Determinism & Forensic Tracing)

EDFT is the mechanism that proves what an AI did, why it did it, and ensures it can be repeated. 
When an execution trace is passed to the `audit-trail` command, the CLI performs mathematical validation of the state integrity.

```python
@execution_app.command("audit-trail")
def audit_trail(run_id: str = typer.Argument(..., help="Capsule file path")) -> None:
    """Retrieve trace and mathematically prove state integrity."""
    with open(run_id, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    original_digest = data.pop("digest", None)
    capsule_json = json.dumps(data, indent=2)
    computed_digest = hashlib.sha256(capsule_json.encode('utf-8')).hexdigest()
    
    if original_digest == computed_digest:
        console.print(f"[bold green]Audit Passed![/bold green] Integrity verified.")
    else:
        console.print(f"[bold red]Audit Failed![/bold red] Capsule has been tampered with.")
```

EDFT allows operations to be "rewound." If a sandbox intent goes wrong, the forensic trace provides the exact AST recipe needed to deterministically rebuild or revert the system state.

## 8.4 FLRT (Federal Ledger Reporting Template)

Enterprise organizations deploying AI must satisfy rigorous compliance frameworks like SOC 2, ISO-27001, and CMMC. To abstract this complexity away from the LLM, the CLI includes the FLRT module.

Every interaction processed by Typer—whether it's a `vault build`, `pack publish`, or a `worker scale`—is logged as a normalized, JSON-line event. When an auditor requires proof of compliance, the CLI commands within the `reports` namespace (`reports compliance-matrix`, `reports ledger-export`) aggregate these WORM ledger entries and format them into standardized templates required by federal or enterprise auditors.

## 8.5 Mapping to the Output Lifecycle

This entire governance lifecycle ultimately satisfies the core mandate of the miniConcierge platform: **Format final output as an immutable DIGESTCAPSULE.** 

Because the CLI strictly routes all commands through the `IntakeV2` parsers (C0/C1), executes them under ALPOmega and SentinelC3 observation (C2), verifies the output via FSIS (C3), and seals the trace with the VaultSealer (C4), the LLM agent inherently operates within an environment of perfect, mathematically verifiable security.
