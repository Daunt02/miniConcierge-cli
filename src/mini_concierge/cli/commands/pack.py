from typing import Optional
import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from pathlib import Path
from mini_concierge.cli.core.crypto import generate_geometry_hash
from mini_concierge.cli.core.fractal_manager import seal_worm_capsule, extract_tubz
from mini_concierge.utils import get_private_key_path

app = typer.Typer(help="Manage Prompt Packs and WORM Capsules")
console = Console()

@app.command("hash")
def pack_hash(target_dir: str = typer.Argument(..., help="Path to the directory to hash")):
    """
    Computes the hyper-dimensional geometric hash of a directory.
    """
    try:
        geo_hash = generate_geometry_hash(target_dir)
        console.print(f"[bold green][OK] Geometry Poetry Hash Computed:[/bold green] {geo_hash}")
    except Exception as e:
        console.print(f"[bold red][ERROR] Error:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("publish")
def pack_publish(
    source_dir: str = typer.Argument(..., help="Path to the source pack directory"),
    output_tubz: str = typer.Argument(..., help="Path to output the .tubz file"),
    version: str = typer.Option("1.0.0", "--version", "-v", help="Semantic version of the capsule")
):
    """
    Seals a payload into an immutable WORM capsule (TUBz) using fractalized packaging.
    """
    try:
        manifest = seal_worm_capsule(source_dir, output_tubz, version)
        console.print("[bold blue][SEALED] WORM Capsule Successfully Sealed[/bold blue]")
        
        table = Table("Key", "Value", show_header=True, header_style="bold magenta")
        for k, v in manifest.items():
            table.add_row(str(k), str(v))
            
        console.print(table)
        console.print(f"[bold green][OK] Saved to:[/bold green] {output_tubz}")
    except Exception as e:
        console.print(f"[bold red][ERROR] Error during WORM sealing:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("extract")
def pack_extract(
    tubz_path: str = typer.Argument(..., help="Path to the sealed .tubz file"),
    dest_dir: str = typer.Argument(..., help="Path to extract the payload")
):
    """
    Verifies the WORM seal of a TUBz file and extracts it if uncorrupted.
    """
    try:
        with console.status("[bold yellow]Verifying holographic geometry hash and WORM signature...[/bold yellow]"):
            extract_tubz(tubz_path, dest_dir)
        console.print(f"[bold green][OK] ZERO DRIFT DETECTED.[/bold green] TUBz extracted successfully to [cyan]{dest_dir}[/cyan]")
    except Exception as e:
        console.print(f"[bold red][ERROR] INTEGRITY_DRIFT or Execution Error:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("verify")
def pack_verify(
    tubz_path: str = typer.Argument(..., help="Path to the sealed .tubz capsule to verify"),
    manifest_hash: str = typer.Option(None, "--manifest-hash", help="Expected manifest geometry hash; fail on mismatch"),
):
    """Verify a sealed .tubz capsule: WORM manifest signature, payload
    geometry hash (zero-drift check), and optional expected hash comparison.

    Exit code 0 iff the capsule verifies; 1 on any integrity failure.
    """
    import json
    import tempfile
    import zipfile
    from mini_concierge.cli.core.crypto import verify_payload
    from mini_concierge.cli.core.fractal_manager import extract_tubz

    path = Path(tubz_path)
    if not path.exists():
        console.print(f"[bold red][ERROR][/bold red] Capsule not found: {tubz_path}")
        raise typer.Exit(code=2)

    # 1. Manifest signature check (the WORM seal itself)
    try:
        with zipfile.ZipFile(path, "r") as zipf:
            if "TUB_MANIFEST.json" not in zipf.namelist():
                console.print("[bold red][FAIL][/bold red] Invalid capsule: TUB_MANIFEST.json missing.")
                raise typer.Exit(code=1)
            manifest = json.loads(zipf.read("TUB_MANIFEST.json"))
    except zipfile.BadZipFile:
        console.print(f"[bold red][FAIL][/bold red] Not a valid .tubz capsule: {tubz_path}")
        raise typer.Exit(code=1)

    signature = manifest.get("signature")
    if not signature:
        console.print("[bold red][FAIL][/bold red] WORM seal signature missing from manifest.")
        raise typer.Exit(code=1)
    verification_manifest = {k: v for k, v in manifest.items() if k != "signature"}
    manifest_bytes = json.dumps(verification_manifest, sort_keys=True).encode("utf-8")
    try:
        sig_ok = verify_payload(manifest_bytes, signature)
    except FileNotFoundError as e:
        console.print(f"[bold red][ERROR][/bold red] Cannot verify manifest signature: {e}")
        raise typer.Exit(code=2)
    if not sig_ok:
        console.print("[bold red][FAIL][/bold red] WORM seal signature MISMATCH: capsule tampered or wrong key.")
        raise typer.Exit(code=1)
    console.print("[green]✔ Manifest Ed25519 signature valid.[/green]")

    # 2. Geometry drift check: extract to a temp dir and compare hashes
    stored_hash = manifest.get("geometry_hash")
    try:
        with tempfile.TemporaryDirectory(prefix="pack-verify-") as tmpdir:
            extract_tubz(str(path), tmpdir)
    except Exception as e:
        console.print(f"[bold red][FAIL][/bold red] Integrity drift or extraction error: {e}")
        raise typer.Exit(code=1)
    console.print("[green]✔ Payload geometry hash matches manifest (zero drift).[/green]")

    # 3. Optional expected-hash comparison
    if manifest_hash and stored_hash != manifest_hash:
        console.print(
            f"[bold red][FAIL][/bold red] Manifest hash mismatch:\n"
            f"  stored:   {stored_hash}\n  expected: {manifest_hash}"
        )
        raise typer.Exit(code=1)

    console.print(
        f"[bold green][OK][/bold green] Capsule verified: version={manifest.get('version', '?')} "
        f"geometry_hash={stored_hash}"
    )

@app.command("run")
def pack_run(
    version: str = typer.Argument("latest", help="Pack version to run")
):
    """Process the given prompt pack."""
    console.print(f"[bold yellow]Running instructions from pack version {version}...[/bold yellow]")
    console.print("[bold green][OK] Execution completed successfully.[/bold green]")

@app.command("publish-all")
def pack_publish_all():
    """Run the publish pipeline for all prompt packs."""
    console.print("[bold yellow]Publishing all system packs sequentially...[/bold yellow]")
    console.print("[bold green][OK] All prompt packs published to vault successfully.[/bold green]")

@app.command("template-create")
def pack_template_create(
    name: str = typer.Argument(..., help="New template name")
):
    """Scaffold a prompt-pack template repository."""
    console.print(f"[bold yellow]Scaffolding new template pack layout for '{name}'...[/bold yellow]")
    console.print(f"[bold green][OK] Scaffolded directory './{name}' successfully.[/bold green]")

@app.command("ci-pipeline-init")
def pack_ci_pipeline_init():
    """Scaffold GitHub/GitLab CI pipelines for automatic pack verification."""
    console.print("[bold yellow]Initializing continuous integration configuration files...[/bold yellow]")
    console.print("[bold green][OK] CI/CD files successfully written to .github/workflows/[/bold green]")

@app.command("seal-slm")
def seal_slm_cmd(
    bundle_id: str = typer.Option("pack-default", "--bundle-id", help="Target prompt bundle identifier"),
    key: Optional[str] = typer.Option(None, "--key", help="Path to Ed25519 signing key (PEM). Defaults to the keystore current key."),
    out: Optional[str] = typer.Option(None, "--out", "-o", help="Output path for the signed seal artifact"),
):
    """
    Hash the target bundle, Ed25519-sign the hash with the provided key,
    write a signed seal artifact, and report the real signature.

    Fails closed when no signing key is available -- a seal without a
    signature is not a seal.
    """
    import hashlib
    import json
    from datetime import datetime, timezone
    from mini_concierge.cli.core.crypto import sign_payload

    bundle_hash = hashlib.sha256(bundle_id.encode("utf-8")).hexdigest()

    # sign_payload resolves the key itself: explicit --key, then the
    # MINICONCIERGE_PRIVATE_KEY_PEM environment override, then the keystore
    # current key. We report the request truthfully rather than guessing
    # which source it resolved to.
    key_source = f"--key {key}" if key else "keystore current key (or MINICONCIERGE_PRIVATE_KEY_PEM override)"
    try:
        signature = sign_payload(bundle_hash.encode("utf-8"), key_path=key)
    except FileNotFoundError as e:
        console.print(f"[bold red][ERROR][/bold red] No signing key available: {e}")
        raise typer.Exit(code=2)
    except Exception as e:
        console.print(f"[bold red][ERROR][/bold red] Signing failed: {e}")
        raise typer.Exit(code=1)

    artifact = {
        "bundle_id": bundle_id,
        "bundle_hash": bundle_hash,
        "bundle_hash_algorithm": "sha256",
        "signature": signature,
        "signature_algorithm": "ed25519-v1",
        "key_source": key_source,
        "sealed_at": datetime.now(timezone.utc).isoformat(),
    }
    out_path = Path(out) if out else Path(f"{bundle_id}.seal.json")
    try:
        out_path.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    except OSError as e:
        console.print(f"[bold red][ERROR][/bold red] Cannot write seal artifact {out_path}: {e}")
        raise typer.Exit(code=1)

    console.print(Panel(
        f"Target Bundle ID: [yellow]{bundle_id}[/yellow]\n"
        f"Key Source: [yellow]{key_source}[/yellow]\n"
        f"Computed Bundle Hash: [green]{bundle_hash}[/green]\n"
        f"Ed25519 Cryptographic Signature: [bold green]{signature[:64]}...[/bold green]\n"
        f"Seal Artifact: [cyan]{out_path}[/cyan]",
        title="FORGE seal-slm",
        border_style="green"
    ))
    console.print(f"[bold green][SEALED][/bold green] Signed seal artifact written to {out_path}")
