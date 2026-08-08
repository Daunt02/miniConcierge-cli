"""Cryptographic ledger validation."""
from __future__ import annotations

import typer
from rich.console import Console

console = Console()
ledger_app = typer.Typer(help="Cryptographic ledger validation and execution.")

@ledger_app.command("validate")
def validate() -> None:
    """Validate ledger integrity cryptographically."""
    console.print("[magenta]Validating WORM ledger...[/magenta]")
    import os
    import json
    import hashlib
    
    # Check WORM ledger in miniHDC_vault
    ledger_path = "miniHDC_vault/ledger.json"
    if not os.path.exists(ledger_path):
        console.print("[yellow]Warning: No miniHDC_vault/ledger.json found to validate.[/yellow]")
        return
        
    with open(ledger_path, "r", encoding="utf-8") as f:
        ledger = json.load(f)
        
    prev_hash = "0" * 64
    for idx, record in enumerate(ledger):
        entry = record.get("entry")
        entry_hash = record.get("entry_hash")
        chain_hash = record.get("chain_hash")
        
        computed_entry_hash = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
        if computed_entry_hash != entry_hash:
            console.print(f"[red]Error: Record {idx} entry hash is invalid.[/red]")
            raise typer.Exit(code=1)
            
        chain_hasher = hashlib.sha256()
        chain_hasher.update((prev_hash + entry_hash).encode())
        computed_chain_hash = chain_hasher.hexdigest()
        if computed_chain_hash != chain_hash:
            console.print(f"[red]Error: Record {idx} sequential chain hash is broken.[/red]")
            raise typer.Exit(code=1)
            
        prev_hash = chain_hash
        
    console.print(f"[green]Ledger validation successful! Verified {len(ledger)} sequential blocks.[/green]")

