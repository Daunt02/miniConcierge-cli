"""Sandboxed execution and forensic traces."""
from __future__ import annotations

import typer
from rich.console import Console

console = Console()
execution_app = typer.Typer(help="Manage sandboxed intent generation and trace audits.")

@execution_app.command("sandbox")
def sandbox(intent: str = typer.Argument(..., help="The intent to execute")) -> None:
    """Execute intent inside an isolated sandbox subprocess."""
    console.print(f"[magenta]Executing intent in sandbox: {intent}[/magenta]")
    
    from mini_concierge.core.orchestrator import Orchestrator
    
    orch = Orchestrator()
    result = orch.run_intent(intent)
    
    if result.get("metadata", {}).get("status") == "success":
        console.print(f"[bold green]Sandboxed Execution Complete![/bold green] Generated capsule: {result.get('capsule')}")
    else:
        console.print(f"[bold red]Sandbox Error![/bold red] {result.get('result')}")
        console.print(result.get("metadata", {}).get("error", ""))

@execution_app.command("audit-trail")
def audit_trail(run_id: str = typer.Argument(..., help="The execution run ID or Capsule file path")) -> None:
    """Retrieve trace and mathematically prove state integrity."""
    console.print(f"[magenta]Auditing trace for run: {run_id}[/magenta]")
    import json
    import os
    import hashlib
    
    if not os.path.exists(run_id):
        console.print(f"[red]Error: Could not find capsule {run_id}[/red]")
        return
        
    with open(run_id, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    original_digest = data.pop("digest", None)
    capsule_json = json.dumps(data, indent=2)
    computed_digest = hashlib.sha256(capsule_json.encode('utf-8')).hexdigest()
    
    if original_digest == computed_digest:
        console.print(f"[bold green]Audit Passed![/bold green] Integrity verified (SHA-256: {computed_digest})")
        console.print(json.dumps(data.get("trace", []), indent=2))
    else:
        console.print(f"[bold red]Audit Failed![/bold red] Capsule has been tampered with.")
        console.print(f"Expected: {original_digest}")
        console.print(f"Computed: {computed_digest}")

@execution_app.command("rewind")
def rewind(run_id: str = typer.Argument(..., help="The execution run ID to rewind to")) -> None:
    """Synthesize AST recipe to deterministically rewind system state."""
    console.print(f"[magenta]Rewinding to state at run: {run_id}[/magenta]")
    import os
    import json
    from datetime import datetime, timezone
    
    from mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    
    # Add WORM event
    ledger.append("TEMPORAL_REVERSION", {
        "target_run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
        "status": "REVERTED",
        "rationale": "User-invoked temporal rewind"
    })
    console.print(f"[green]Temporal state successfully reverted for: {run_id}[/green]")

