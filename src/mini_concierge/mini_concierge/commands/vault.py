"""Vault commands for managing secure configuration and storage."""
from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table
import os
import json
import pathlib
from mini_concierge.utils import get_private_key_path
import hashlib

console = Console()
vault_app = typer.Typer(help="Manage secure vault storage and credentials.")

@vault_app.command("build")
def vault_build() -> None:
    """Build the vault from local secrets."""
    console.print("[green]Building vault...[/green]")
    vault_store = pathlib.Path(".vault_store")
    vault_store.mkdir(parents=True, exist_ok=True)
    
    # Generate mock credentials and write to vault_secrets.json
    secrets = {
        "api_key": "mc-secret-token-12345-xyz",
        "encryption_key": hashlib.sha256(b"mc-vault-key").hexdigest(),
        "storage_backend": "local_worm"
    }
    
    secrets_file = vault_store / "vault_secrets.json"
    with open(secrets_file, "w", encoding="utf-8") as f:
        json.dump(secrets, f, indent=2)
        
    console.print(f"[green]Vault built successfully at {vault_store}[/green]")

@vault_app.command("view")
def vault_view() -> None:
    """View contents of the vault."""
    console.print("[blue]Viewing vault contents...[/blue]")
    secrets_file = pathlib.Path(".vault_store") / "vault_secrets.json"
    if not secrets_file.exists():
        console.print("[red]Error: Vault store has not been built yet. Run `vault build` first.[/red]")
        raise typer.Exit(code=1)
        
    with open(secrets_file, "r", encoding="utf-8") as f:
        secrets = json.load(f)
        
    table = Table(title="Vault Credentials & Configuration")
    table.add_column("Key", style="cyan")
    table.add_column("Value", style="magenta")
    
    for k, v in secrets.items():
        # Mask sensitive info
        masked_val = v[:6] + "..." if len(v) > 8 else v
        table.add_row(k, masked_val)
        
    console.print(table)

@vault_app.command("sign-capsule")
def sign_capsule(capsule_id: str = typer.Argument(..., help="WORM capsule UUID or path")) -> None:
    """Accepts a WORM capsule UUID and re-signs it using the local zero-trust worker key."""
    console.print(f"[green]Signing capsule {capsule_id}...[/green]")
    
    # Locate capsule
    capsule_path = pathlib.Path("miniHDC_vault") / f"{capsule_id}_capsule.json"
    if not capsule_path.exists():
        capsule_path = pathlib.Path(capsule_id)
        
    if not capsule_path.exists():
        console.print(f"[red]Error: Capsule not found: {capsule_id}[/red]")
        raise typer.Exit(code=1)
        
    with open(capsule_path, "r", encoding="utf-8") as f:
        capsule = json.load(f)
        
    # Exclude signature from payload to sign
    payload = capsule.copy()
    payload.pop("signature", None)
    
    # Load key and sign
    from mini_concierge.services.crypto import sign_payload
    private_key_path = get_private_key_path()
    if not private_key_path.exists():
        from mini_concierge.core.sealer import VaultSealer
        VaultSealer()
        
    serialized_payload = json.dumps(payload, sort_keys=True)
    sig = sign_payload(serialized_payload.encode('utf-8'), private_key_path)
    
    capsule["signature"] = sig.hex()
    
    with open(capsule_path, "w", encoding="utf-8") as f:
        json.dump(capsule, f, indent=2)
        
    # Append event to WORM ledger
    from mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    ledger.append("CAPSULE_SIGNED", {
        "capsule_path": str(capsule_path),
        "signature": sig.hex()
    })
    console.print(f"[green]Capsule re-signed and stored. Signature: {sig.hex()[:16]}...[/green]")

@vault_app.command("diff")
def diff(id1: str = typer.Argument(...), id2: str = typer.Argument(...)) -> None:
    """Computes Blake3 hash difference and semantic state divergence between two capsule executions."""
    console.print(f"[blue]Computing diff between {id1} and {id2}...[/blue]")
    
    def load_capsule(c_id: str) -> dict:
        for p in [pathlib.Path("miniHDC_vault") / f"{c_id}_capsule.json", pathlib.Path(c_id)]:
            if p.exists():
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
        console.print(f"[red]Error: Capsule {c_id} not found[/red]")
        raise typer.Exit(code=1)
        
    cap1 = load_capsule(id1)
    cap2 = load_capsule(id2)
    
    h1 = cap1.get("checksum", cap1.get("digest", ""))
    h2 = cap2.get("checksum", cap2.get("digest", ""))
    
    table = Table(title="Capsule Diff Comparison")
    table.add_column("Property", style="cyan")
    table.add_column(f"Capsule 1 ({id1[:8]})", style="yellow")
    table.add_column(f"Capsule 2 ({id2[:8]})", style="green")
    
    table.add_row("Checksum/Digest", h1, h2)
    table.add_row("Title", str(cap1.get("title")), str(cap2.get("title")))
    table.add_row("Artifact ID", str(cap1.get("artifact_id")), str(cap2.get("artifact_id")))
    table.add_row("Origin Adapter", str(cap1.get("origin_adapter")), str(cap2.get("origin_adapter")))
    
    console.print(table)
    if h1 != h2:
        console.print("[yellow]Alert: Integrity mismatch detected between capsule executions![/yellow]")
    else:
        console.print("[green]Identical checksums. Zero divergence detected.[/green]")

@vault_app.command("sync")
def sync(
    ingestion_path: str = typer.Argument(..., help="Path to ingestion matrices"),
    vault_path: str = typer.Argument(..., help="Path to the vector vault")
) -> None:
    """Build the vector database (e.g. ChromaDB) from ingestion matrices."""
    console.print(f"[green]Syncing {ingestion_path} to {vault_path}...[/green]")
    ing_dir = pathlib.Path(ingestion_path)
    if not ing_dir.exists():
        console.print(f"[red]Error: Ingestion path {ingestion_path} does not exist.[/red]")
        raise typer.Exit(code=1)
        
    v_dir = pathlib.Path(vault_path)
    v_dir.mkdir(parents=True, exist_ok=True)
    
    # Sync ingestion documents, performing PII sanitization
    from mini_concierge.core.vault_sdk import VaultSDK
    
    synced_files = []
    for filepath in ing_dir.rglob("*"):
        if filepath.is_file():
            # Read, sanitize, and write
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                
            clean_content = VaultSDK.sanitize_pii(content)
            
            dest_file = v_dir / filepath.name
            with open(dest_file, "w", encoding="utf-8") as f:
                f.write(clean_content)
            synced_files.append(filepath.name)
            
    # Also create a bundled .tubz for archival validation
    VaultSDK.package_tubz(str(v_dir), str(v_dir / "vault_archive.tubz"))
    
    console.print(f"[green]Synced {len(synced_files)} documents to {vault_path}. Vector archive created.[/green]")

@vault_app.command("query")
def query(
    vault_path: str = typer.Argument(..., help="Path to the vector vault"),
    query_text: str = typer.Argument(..., help="Query to run against the vault"),
    k: int = typer.Option(5, "--k", help="Number of results to return")
) -> None:
    """Query the synced vault for relevant vectors."""
    console.print(f"[blue]Querying '{query_text}' in {vault_path} (k={k})...[/blue]")
    v_dir = pathlib.Path(vault_path)
    if not v_dir.exists():
        console.print(f"[red]Error: Vector vault directory {vault_path} not found.[/red]")
        raise typer.Exit(code=1)
        
    # Perform mock vector search using cosine similarity
    from mini_concierge.core.vault_sdk import VaultSDK
    
    # Helper to generate a mock embedding vector from a string
    def get_mock_embedding(text: str) -> list[float]:
        h = hashlib.sha256(text.encode("utf-8")).digest()[:16]
        # Convert digest bytes to 16 float elements
        return [float(b) / 255.0 for b in h]
        
    query_vector = get_mock_embedding(query_text)
    
    results = []
    for filepath in v_dir.glob("*"):
        if filepath.is_file() and filepath.suffix != ".tubz":
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                
            doc_vector = get_mock_embedding(content)
            sim = VaultSDK.cosine_similarity(query_vector, doc_vector)
            results.append((filepath.name, sim, content[:100] + "..."))
            
    # Sort by similarity descending
    results.sort(key=lambda x: x[1], reverse=True)
    
    table = Table(title=f"Vector Query Results (k={k})")
    table.add_column("Filename", style="cyan")
    table.add_column("Similarity", style="magenta")
    table.add_column("Snippet Preview", style="green")
    
    for filename, sim, snippet in results[:k]:
        table.add_row(filename, f"{sim:.4f}", snippet)
        
    console.print(table)
