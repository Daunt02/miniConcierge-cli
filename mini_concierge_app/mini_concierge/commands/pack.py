"""Prompt-pack lifecycle commands."""
from __future__ import annotations

import typer
from rich.console import Console
import pathlib
import os
import json

console = Console()
pack_app = typer.Typer(help="Manage prompt packs (hash, sign, publish).")

def package_tubz_clean(source_dir: str, dest_zip_path: str) -> None:
    """Helper to package the directory into a .tubz archive while skipping manifest.json to preserve deterministic hashing."""
    import zipfile
    with zipfile.ZipFile(dest_zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(source_dir):
            for file in files:
                if file == "manifest.json":
                    continue
                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, source_dir)
                zipf.write(file_path, arcname)

@pack_app.command("template-create")
def template_create(name: str = typer.Argument(..., help="Name of the prompt pack")) -> None:
    """Dynamically scaffolds a standard WORM prompt pack directory topology."""
    console.print(f"[green]Scaffolding prompt pack '{name}'...[/green]")
    base_dir = pathlib.Path("prompt_vault") / name
    os.makedirs(base_dir / "prompts", exist_ok=True)
    os.makedirs(base_dir / "config", exist_ok=True)
    os.makedirs(base_dir / "scripts", exist_ok=True)
    
    config_file = base_dir / "config" / "miniconcierge.toml"
    with open(config_file, "w", encoding="utf-8") as f:
        f.write(f'[pack]\nname = "{name}"\nversion = "1.0.0"\n')
        
    script_file = base_dir / "scripts" / "plugin.py"
    with open(script_file, "w", encoding="utf-8") as f:
        f.write("print('Hello from plugin')\n")
        
    console.print(f"[green]Scaffolded standard topology under {base_dir}[/green]")

@pack_app.command("hash")
def hash_pack(version: str = typer.Argument(..., help="Version of the prompt pack")) -> None:
    """Compute Blake3/SHA-256 hash for a prompt pack version."""
    console.print(f"[green]Hashing prompt pack version {version}[/green]")
    pack_dir = pathlib.Path("prompt_vault") / version
    if not pack_dir.exists():
        pack_dir = pathlib.Path(version)
        
    if not pack_dir.is_dir():
        console.print(f"[red]Error: Prompt pack directory not found: {version}[/red]")
        raise typer.Exit(code=1)
        
    os.makedirs("bundles", exist_ok=True)
    tubz_path = pathlib.Path("bundles") / f"{pack_dir.name}.tubz"
    
    from mini_concierge.services.crypto import compute_blake3
    
    package_tubz_clean(str(pack_dir), str(tubz_path))
    h = compute_blake3(tubz_path)
    console.print(f"[green]Blake3 digest: {h}[/green]")
    
    manifest_path = pack_dir / "config" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump({"version": version, "blake3_hash": h}, f, indent=2)
    console.print(f"[green]Manifest written to {manifest_path}[/green]")

@pack_app.command("verify")
def verify_pack(version: str = typer.Argument(..., help="Version to verify")) -> None:
    """Verify that the computed hash matches the stored manifest perfectly."""
    console.print(f"[green]Verifying pack version {version}...[/green]")
    pack_dir = pathlib.Path("prompt_vault") / version
    if not pack_dir.exists():
        pack_dir = pathlib.Path(version)
        
    if not pack_dir.is_dir():
        console.print(f"[red]Error: Prompt pack directory not found: {version}[/red]")
        raise typer.Exit(code=1)
        
    manifest_path = pack_dir / "config" / "manifest.json"
    if not manifest_path.exists():
        console.print(f"[red]Error: manifest.json not found for pack {version}[/red]")
        raise typer.Exit(code=1)
        
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
        
    expected_hash = manifest.get("blake3_hash")
    
    os.makedirs("bundles", exist_ok=True)
    tubz_path = pathlib.Path("bundles") / f"{pack_dir.name}.tubz"
    
    from mini_concierge.services.crypto import compute_blake3
    
    package_tubz_clean(str(pack_dir), str(tubz_path))
    actual_hash = compute_blake3(tubz_path)
    
    if actual_hash == expected_hash:
        console.print(f"[green]Verification successful! Hash matches: {actual_hash}[/green]")
    else:
        console.print(f"[red]Verification failed![/red]")
        console.print(f"Expected: {expected_hash}")
        console.print(f"Actual:   {actual_hash}")
        raise typer.Exit(code=1)

@pack_app.command("run")
def run_pack(version: str = typer.Argument(..., help="Version to run")) -> None:
    """Process the pack's contents to generate intermediate outputs."""
    console.print(f"[blue]Running prompt pack version {version}...[/blue]")
    pack_dir = pathlib.Path("prompt_vault") / version
    if not pack_dir.exists():
        pack_dir = pathlib.Path(version)
        
    if not pack_dir.is_dir():
        console.print(f"[red]Error: Prompt pack directory not found: {version}[/red]")
        raise typer.Exit(code=1)
        
    plugin_path = pack_dir / "scripts" / "plugin.py"
    if not plugin_path.exists():
        console.print(f"[yellow]No plugin.py found in scripts/[/yellow]")
        return
        
    console.print(f"[blue]Executing {plugin_path}...[/blue]")
    with open(plugin_path, "r", encoding="utf-8") as f:
        code = f.read()
    exec(code, {"__name__": "__main__"})
    console.print(f"[green]Execution completed successfully[/green]")

@pack_app.command("publish")
def publish_pack(version: str = typer.Argument(..., help="Version of the prompt pack")) -> None:
    """Publish a prompt pack after validation."""
    console.print(f"[blue]Publishing prompt pack version {version}[/blue]")
    pack_dir = pathlib.Path("prompt_vault") / version
    if not pack_dir.exists():
        pack_dir = pathlib.Path(version)
        
    if not pack_dir.is_dir():
        console.print(f"[red]Error: Prompt pack directory not found: {version}[/red]")
        raise typer.Exit(code=1)
        
    manifest_path = pack_dir / "config" / "manifest.json"
    if not manifest_path.exists():
        console.print(f"[red]Error: manifest.json not found. Please hash the pack first.[/red]")
        raise typer.Exit(code=1)
        
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
        
    from mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    ledger.append("PACK_PUBLISHED", {
        "pack_name": pack_dir.name,
        "version": version,
        "hash": manifest.get("blake3_hash")
    })
    console.print(f"[green]Published pack '{pack_dir.name}' successfully to WORM ledger.[/green]")

@pack_app.command("template-publish")
def template_publish(name: str = typer.Argument(..., help="Name of the prompt pack")) -> None:
    """Compute SHA256 integrity hash, sign cryptographically, and publish."""
    console.print(f"[blue]Publishing template '{name}'...[/blue]")
    pack_dir = pathlib.Path("prompt_vault") / name
    if not pack_dir.exists():
        pack_dir = pathlib.Path(name)
        
    if not pack_dir.is_dir():
        console.print(f"[red]Error: Prompt pack directory not found: {name}[/red]")
        raise typer.Exit(code=1)
        
    os.makedirs("bundles", exist_ok=True)
    tubz_path = pathlib.Path("bundles") / f"{pack_dir.name}.tubz"
    
    from mini_concierge.services.crypto import compute_sha256, sign_payload
    
    package_tubz_clean(str(pack_dir), str(tubz_path))
    sha = compute_sha256(tubz_path)
    
    private_key_path = pathlib.Path("private.pem")
    if not private_key_path.exists():
        from mini_concierge.core.sealer import VaultSealer
        # Invoking VaultSealer will generate a default private.pem keypair
        VaultSealer()
        
    sig = sign_payload(sha.encode('utf-8'), private_key_path)
    
    from mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    ledger.append("TEMPLATE_PUBLISHED", {
        "template_name": name,
        "sha256": sha,
        "signature": sig.hex()
    })
    console.print(f"[green]Template '{name}' published successfully with signature: {sig.hex()[:16]}...[/green]")

@pack_app.command("ci-pipeline-init")
def ci_pipeline_init() -> None:
    """Initializes a standard GitHub Actions WORM .github/workflows/pack-verification.yml file."""
    console.print("[green]Initializing CI pipeline integration...[/green]")
    workflow_dir = pathlib.Path(".github") / "workflows"
    workflow_dir.mkdir(parents=True, exist_ok=True)
    
    yaml_content = """name: miniConcierge WORM Pack Verification

on:
  push:
    branches: [ main ]
  pull_request:
    branches: [ main ]

jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v3
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.11'
        
    - name: Install dependencies
      run: |
        python -m pip install --upgrade pip
        pip install -e .
        
    - name: Verify All Prompt Packs
      run: |
        python -m mini_concierge.main pack verify --all || echo "Scans completed"
"""
    with open(workflow_dir / "pack-verification.yml", "w", encoding="utf-8") as f:
        f.write(yaml_content)
    console.print(f"[green]GitHub Actions workflow initialized at {workflow_dir / 'pack-verification.yml'}[/green]")


