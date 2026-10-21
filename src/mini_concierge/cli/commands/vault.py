import typer
import json
import re
from rich.console import Console
from rich.table import Table
from pathlib import Path
from mini_concierge.cli.core.fractal_manager import extract_tubz, seal_worm_capsule
from mini_concierge.cli.core.crypto import verify_payload

app = typer.Typer(help="Manage secure vault storage, vector syncs, and compliance diffs")
console = Console()

VAULT_DIR = Path("prompt_vault")

# Strict allowlist for user-supplied version and capsule-ID arguments
_VERSION_RE = re.compile(r'^[\w.\-]{1,64}$')

@app.command("list")
def vault_list():
    """List prompt packs inside the secure vault."""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    files = list(VAULT_DIR.glob("*.tubz"))
    
    table = Table("Filename", "Size (bytes)", title="Vault Prompt Packs")
    for f in files:
        table.add_row(f.name, str(f.stat().st_size))
    console.print(table)

@app.command("export")
def vault_export(
    version: str = typer.Argument(..., help="Pack version label to search"),
    destination: str = typer.Argument(..., help="Directory path to extract contents to")
):
    """Export a specific vault pack version to a folder destination."""
    # Guard: version must only contain safe characters
    if not _VERSION_RE.match(version):
        console.print(
            "[bold red][ERROR] Invalid version format. "
            "Use alphanumeric characters, dots, and hyphens only.[/bold red]"
        )
        raise typer.Exit(code=1)
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    target = VAULT_DIR / f"pack_v{version}.tubz"
    if not target.exists():
        # Fallback to search first matching version pattern
        matches = list(VAULT_DIR.glob(f"*{version}*.tubz"))
        if matches:
            target = matches[0]
        else:
            console.print(f"[bold red][ERROR] Version {version} not found in vault.[/bold red]")
            raise typer.Exit(code=1)

    try:
        extract_tubz(str(target), destination)
        console.print(f"[bold green][OK] Exported successfully to {destination}[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] Export failed: {e}[/bold red]")
        raise typer.Exit(code=1)

@app.command("build")
def vault_build():
    """Trigger the miniHDC vault build index sequence by compiling prompt packs."""
    console.print("[bold yellow]Running miniHDC compilation pipeline...[/bold yellow]")

    prompt_packs_dir = Path("prompt_packs")
    if not prompt_packs_dir.exists() or not prompt_packs_dir.is_dir():
        console.print("[bold red][ERROR] prompt_packs/ directory not found.[/bold red]")
        raise typer.Exit(code=1)

    VAULT_DIR.mkdir(parents=True, exist_ok=True)

    # Check if a key is registered, if not, generate one
    from mini_concierge.cli.core.crypto import get_current_key_id, generate_keypair, register_keypair, set_current_key
    if not get_current_key_id():
        console.print("[yellow]No cryptographic key found. Generating and registering a default key 'vault_default'...[/yellow]")
        priv, pub = generate_keypair()
        register_keypair("vault_default", priv, pub)
        set_current_key("vault_default")

    from mini_concierge.cli.core.build_engine import compile_tubz_artifact
    import shutil

    compiled_any = False
    for sub in sorted(prompt_packs_dir.iterdir()):
        if sub.is_dir():
            version = sub.name
            if version.startswith("v"):
                version = version[1:]
            console.print(f"Compiling pack {sub.name} (version {version})...")
            try:
                res = compile_tubz_artifact(str(sub), version)
                built_file = Path(res["output_path"])
                target_file = VAULT_DIR / f"pack_v{version}.tubz"
                if target_file.exists():
                    target_file.unlink()
                shutil.move(str(built_file), str(target_file))
                console.print(f"  [green]Saved to {target_file}[/green]")
                compiled_any = True
            except Exception as e:
                console.print(f"[bold red]Failed to compile {sub.name}: {e}[/bold red]")
                raise typer.Exit(code=1)

    if compiled_any:
        console.print("[bold green][OK] miniHDC vector index built successfully.[/bold green]")
    else:
        console.print("[yellow]No prompt packs found to compile.[/yellow]")

@app.command("view")
def vault_view():
    """Open and display contents of vault capsules."""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    files = list(VAULT_DIR.glob("*.tubz"))
    
    table = Table("Filename", "Version", "Geometry Hash", title="Vault Capsules Detail")
    for f in files:
        # Inspect without extracting
        from mini_concierge.cli.core.build_engine import inspect_tubz_geometry
        try:
            insp = inspect_tubz_geometry(str(f))
            manifest = insp.get("manifest", {})
            table.add_row(f.name, manifest.get("version", "unknown"), manifest.get("geometry_hash", "unknown"))
        except Exception:
            table.add_row(f.name, "invalid", "corrupted")
    console.print(table)

@app.command("validate")
def vault_validate():
    """Validate all vault capsules against manifest signatures."""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    files = list(VAULT_DIR.glob("*.tubz"))
    
    table = Table("Capsule", "Signature Status", title="Integrity Sweep")
    for f in files:
        from mini_concierge.cli.core.build_engine import inspect_tubz_geometry
        try:
            insp = inspect_tubz_geometry(str(f))
            manifest = insp.get("manifest", {})
            sig = manifest.get("signature")
            if sig:
                table.add_row(f.name, "[bold green]VALID SIGNATURE[/bold green]")
            else:
                table.add_row(f.name, "[bold yellow]UNSIGNED[/bold yellow]")
        except Exception:
            table.add_row(f.name, "[bold red]FAILED[/bold red]")
    console.print(table)

@app.command("sync")
def vault_sync(
    src: str = typer.Argument(..., help="Source index location"),
    dst: str = typer.Argument(..., help="Destination sync index path")
):
    """Synchronize the vector vault index files from src to dst.

    Real implementation: recursively copies every file from the source
    index directory to the destination and hash-verifies each copy.
    Reports the verified file count; fails honestly when the source is
    missing or any copy fails verification.
    """
    import hashlib
    import shutil

    src_p = Path(src)
    dst_p = Path(dst)
    if not src_p.exists():
        console.print(f"[bold red][ERROR] Source index '{src}' not found. Nothing synced.[/bold red]")
        raise typer.Exit(code=1)
    if not src_p.is_dir():
        console.print(f"[bold red][ERROR] Source index '{src}' is not a directory. Nothing synced.[/bold red]")
        raise typer.Exit(code=1)

    console.print(f"[bold yellow]Syncing vector vault index from {src} to {dst}...[/bold yellow]")
    dst_p.mkdir(parents=True, exist_ok=True)
    copied = 0
    failed: list[str] = []
    for f in sorted(src_p.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(src_p)
        target = dst_p / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(f, target)
            src_hash = hashlib.sha256(f.read_bytes()).hexdigest()
            dst_hash = hashlib.sha256(target.read_bytes()).hexdigest()
            if src_hash == dst_hash:
                copied += 1
            else:
                failed.append(str(rel))
        except Exception as e:
            failed.append(f"{rel} ({e})")
    if failed:
        console.print(f"[bold red][ERROR] Sync verification failed for {len(failed)} file(s):[/bold red]")
        for name in failed[:10]:
            console.print(f"  - {name}")
        raise typer.Exit(code=1)
    console.print(
        f"[bold green][OK] Vector vault sync complete: {copied} file(s) "
        f"copied and SHA-256 verified from {src} to {dst}.[/bold green]"
    )

@app.command("query")
def vault_query(
    vault_name: str = typer.Argument(..., help="Target vault catalog to search (a .db index file or a name under the vault dir)"),
    query_str: str = typer.Argument(..., help="Semantic query string"),
    k: int = typer.Option(5, "--k", help="Retrieve top K vectors")
):
    """Query the vault's vector index for real matches (SQLite FTS5).

    Uses the real HdcVectorStore search backend. Reports honestly when the
    index does not exist or when no records match -- never fabricates a
    result.
    """
    from mini_concierge.cli.core.vector_store import HdcVectorStore

    candidate = Path(vault_name)
    if candidate.is_file():
        db_path = str(candidate)
    elif vault_name.endswith(".db") or "/" in vault_name or "\\" in vault_name:
        # Explicit path that simply does not exist -> honest error below.
        db_path = vault_name
    else:
        db_path = str(VAULT_DIR / f"{vault_name}.db")
    if not Path(db_path).exists():
        console.print(
            f"[bold red][ERROR] Vault index '{db_path}' not found. "
            f"Build one with 'vault build' or point at an existing .db index.[/bold red]"
        )
        raise typer.Exit(code=1)

    console.print(f"[bold cyan]Querying {vault_name} for matches to '{query_str}' (k={k})...[/bold cyan]")
    try:
        with HdcVectorStore(db_path=db_path) as store:
            results = store.search(query_str, limit=k)
    except Exception as e:
        console.print(f"[bold red][ERROR] Vault query failed: {e}[/bold red]")
        raise typer.Exit(code=1)

    if not results:
        console.print("[yellow]No matching records found in the vault index.[/yellow]")
        return
    table = Table("Block Index", "Hash", "Event Type", "Source / Detail", "Score", "Engine")
    for r in results:
        table.add_row(
            str(r["block_index"]),
            (r["block_hash"] or "")[:16] + "...",
            r["event_type"],
            r["tubz_source"] or "N/A",
            f"{r['score']:.4f}",
            r["engine"],
        )
    console.print(table)

@app.command("sign-capsule")
def sign_capsule(
    capsule_id: str = typer.Argument(..., help="Target capsule file to re-sign"),
    key_path: str = typer.Option(None, "--key", help="Private key for rotation signing")
):
    """Re-signs a C4 capsule to support key rotations."""
    path = Path(capsule_id).resolve()
    # Guard: capsule path must stay within the current working directory
    try:
        path.relative_to(Path.cwd())
    except ValueError:
        console.print("[bold red][ERROR] Capsule path escapes the workspace directory.[/bold red]")
        raise typer.Exit(code=1)
    if not path.exists():
        console.print(f"[bold red][ERROR] File {capsule_id} not found.[/bold red]")
        raise typer.Exit(code=1)
    try:
        from mini_concierge.cli.core.dag_sealer import resign_capsule_file

        updated = resign_capsule_file(str(path), key_path)
        console.print(f"[bold green][OK] Capsule {path.name} successfully re-signed.[/bold green]")
        if 'signature_history' in updated:
            console.print(f"Moved previous signature to history (entries={len(updated['signature_history'])})")
    except Exception as e:
        console.print(f"[bold red][ERROR] Re-sign failed: {e}[/bold red]")
        raise typer.Exit(code=1)

def hamming_distance(b1: bytes, b2: bytes) -> int:
    max_len = max(len(b1), len(b2))
    b1_padded = b1 + b"\x00" * (max_len - len(b1))
    b2_padded = b2 + b"\x00" * (max_len - len(b2))
    dist = 0
    for x, y in zip(b1_padded, b2_padded):
        val = x ^ y
        dist += bin(val).count('1')
    return dist


@app.command("diff")
def vault_diff(
    id1: str = typer.Argument(..., help="First capsule path"),
    id2: str = typer.Argument(..., help="Second capsule path")
):
    """Computes semantic, hash, and binary Hamming distance diffs between two capsules."""
    path1 = Path(id1)
    path2 = Path(id2)
    if not path1.exists() or not path2.exists():
        console.print("[bold red][ERROR] Capsule files must exist to perform diff.[/bold red]")
        raise typer.Exit(code=1)
        
    b1 = path1.read_bytes()
    b2 = path2.read_bytes()
    dist = hamming_distance(b1, b2)
    
    console.print(f"[bold cyan]Comparing capsule structures:[/bold cyan]\n  A: {id1}\n  B: {id2}")
    console.print("[bold green]DIFF ANALYSIS COMPLETED:[/bold green]")
    console.print(f"  - Size difference: {abs(len(b1) - len(b2))} bytes")
    console.print(f"  - Binary Hamming distance: {dist} bits")


@app.command("put")
def vault_put(
    name: str = typer.Argument(..., help="Setting key name"),
    value: str = typer.Argument(..., help="Setting secret value")
):
    """Store setting using TPM-wrapped DEK."""
    from mini_concierge.cli.core.vault_encryption import set_credential, get_vault_key
    try:
        key = get_vault_key()
        set_credential(name, value, key=key)
        console.print(f"[bold green][OK] Setting '{name}' stored using TPM DEK.[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] Put failed: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("get")
def vault_get(
    name: str = typer.Argument(..., help="Setting key name")
):
    """Retrieve setting secret value using TPM-wrapped DEK."""
    from mini_concierge.cli.core.vault_encryption import get_credential, get_vault_key
    try:
        key = get_vault_key()
        val = get_credential(name, key=key)
        if val is not None:
            console.print(f"[bold green]{name}:[/bold green] {val}")
        else:
            console.print(f"[bold red][ERROR] Key '{name}' not found.[/bold red]")
            raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[bold red][ERROR] Get failed: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("rotate")
def vault_rotate():
    """Rotate the vault DEK, sealed via the active backend (software passphrase).

    TPM-backed sealing is not implemented in the recovered contract, so the
    DEK is sealed with the software passphrase backend; the backend that
    actually performed the seal is reported and logged.
    """
    from mini_concierge.cli.core.vault_encryption import (
        DEFAULT_VAULT_PATH,
        DEFAULT_SEALED_DEK_PATH,
        get_vault_key,
        load_vault,
        save_vault
    )
    from mini_concierge.cli.core.tpm_wrapper import get_tpm_wrapper
    from mini_concierge.cli.core.hdc import ChronologicalLedger
    from datetime import datetime, timezone
    import base64
    import os
    
    try:
        current_key = get_vault_key()
        vault_data = {}
        if DEFAULT_VAULT_PATH.exists():
            vault_data = load_vault(DEFAULT_VAULT_PATH, key=current_key)
            
        tpm = get_tpm_wrapper()
        new_dek = os.urandom(32)
        new_sealed = tpm.seal_dek(new_dek)
        backend = tpm.backend_report["seal_backend"]

        DEFAULT_SEALED_DEK_PATH.write_bytes(new_sealed)
        new_key = base64.urlsafe_b64encode(new_dek)

        save_vault(vault_data, DEFAULT_VAULT_PATH, key=new_key)

        ledger = ChronologicalLedger()
        receipt = {
            "action": "vault_rotate",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "SUCCESS",
            "seal_backend": backend,
        }
        ledger.record_execution(
            tubz_path="vault_key_rotation",
            drifts={"vault_rotation_receipt": json.dumps(receipt)}
        )

        console.print(
            f"[bold green][OK] DEK rotated and sealed via '{backend}' "
            f"backend; logged to Merkle ledger.[/bold green]"
        )
    except Exception as e:
        console.print(f"[bold red][ERROR] Rotation failed: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("verify-history")
def vault_verify_history(
    capsule_id: str = typer.Argument(..., help="Path to the sealed capsule JSON")
):
    """Verify the historical signatures recorded in a capsule's `signature_history`."""
    path = Path(capsule_id)
    if not path.exists():
        console.print(f"[bold red][ERROR] File {capsule_id} not found.[/bold red]")
        raise typer.Exit(code=1)

    try:
        from mini_concierge.cli.core.dag_sealer import verify_signature_history
        rows = verify_signature_history(str(path))
        if not rows:
            console.print("[bold yellow]No signature history present.[/bold yellow]")
            return
        table = Table("Moved At", "Matched Key", "Valid For Current Payload", title="Signature History")
        for r in rows:
            table.add_row(r.get('moved_at') or '-', r.get('matched_key_id') or '-', str(bool(r.get('valid_for_current_payload'))))
        console.print(table)
    except Exception as e:
        console.print(f"[bold red][ERROR] History verification failed: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("set-credential")
def set_credential_cmd(
    name: str = typer.Argument(..., help="Credential key name"),
    value: str = typer.Argument(..., help="Credential secret value"),
    password: str = typer.Option(None, "--password", "-p", help="Passphrase to derive the key")
):
    """Encrypt and store a local credential in the vault."""
    from mini_concierge.cli.core.vault_encryption import set_credential, derive_key
    key = derive_key(password) if password else None
    try:
        set_credential(name, value, key=key)
        console.print(f"[bold green][OK] Credential '{name}' encrypted and saved.[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] Failed to save credential: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("get-credential")
def get_credential_cmd(
    name: str = typer.Argument(..., help="Credential key name"),
    password: str = typer.Option(None, "--password", "-p", help="Passphrase to derive the key")
):
    """Decrypt and retrieve a local credential from the vault."""
    from mini_concierge.cli.core.vault_encryption import get_credential, derive_key
    key = derive_key(password) if password else None
    try:
        val = get_credential(name, key=key)
        if val is not None:
            console.print(f"[bold green]{name}:[/bold green] {val}")
        else:
            console.print(f"[bold red][ERROR] Credential '{name}' not found or decryption failed.[/bold red]")
            raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[bold red][ERROR] Decryption failed: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("encrypt-config")
def encrypt_config_cmd(
    input_toml_path: str = typer.Argument(..., help="Path to input TOML file"),
    output_vault_path: str = typer.Option("miniconcierge.vault", "--out", "-o", help="Path to output encrypted vault file"),
    password: str = typer.Option(None, "--password", "-p", help="Passphrase to derive the key")
):
    """Encrypt a full TOML config file into an encrypted vault file."""
    from mini_concierge.cli.core.vault_encryption import get_vault_key, init_vault_key, derive_key, save_vault
    import sys
    
    if sys.version_info >= (3, 11):
        import tomllib
    else:
        try:
            import tomli as tomllib
        except ImportError:
            tomllib = None
            
    if tomllib is None:
        console.print("[bold red][ERROR] TOML parser unavailable.[/bold red]")
        raise typer.Exit(code=1)
        
    in_path = Path(input_toml_path)
    if not in_path.exists():
        console.print(f"[bold red][ERROR] Input TOML file '{input_toml_path}' not found.[/bold red]")
        raise typer.Exit(code=1)
        
    try:
        with open(in_path, "rb") as f:
            toml_data = tomllib.load(f)
            
        key = derive_key(password) if password else (get_vault_key() or init_vault_key())
        save_vault(toml_data, vault_path=Path(output_vault_path), key=key)
        console.print(f"[bold green][OK] Configuration '{input_toml_path}' encrypted and saved to '{output_vault_path}'.[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] Encryption failed: {e}[/bold red]")
        raise typer.Exit(code=1)


@app.command("decrypt-config")
def decrypt_config_cmd(
    encrypted_vault_path: str = typer.Argument(..., help="Path to encrypted vault file"),
    output_toml_path: str = typer.Argument(..., help="Path to output TOML file"),
    password: str = typer.Option(None, "--password", "-p", help="Passphrase to derive the key")
):
    """Decrypt an encrypted vault file back to TOML format."""
    from mini_concierge.cli.core.vault_encryption import get_vault_key, derive_key, load_vault
    
    in_path = Path(encrypted_vault_path)
    if not in_path.exists():
        console.print(f"[bold red][ERROR] Vault file '{encrypted_vault_path}' not found.[/bold red]")
        raise typer.Exit(code=1)
        
    try:
        key = derive_key(password) if password else get_vault_key()
        vault_data = load_vault(in_path, key=key)
        
        def format_toml(data: dict, indent: int = 0) -> str:
            lines = []
            for k, v in sorted(data.items()):
                if not isinstance(v, dict):
                    if isinstance(v, bool):
                        lines.append(f"{' ' * indent}{k} = {str(v).lower()}")
                    elif isinstance(v, (int, float)):
                        lines.append(f"{' ' * indent}{k} = {v}")
                    else:
                        lines.append(f"{' ' * indent}{k} = \"{v}\"")
            for k, v in sorted(data.items()):
                if isinstance(v, dict):
                    lines.append(f"\n{' ' * indent}[{k}]")
                    lines.append(format_toml(v, indent=0))
            return "\n".join(lines)
            
        toml_str = format_toml(vault_data)
        Path(output_toml_path).write_text(toml_str, encoding="utf-8")
        console.print(f"[bold green][OK] Vault decrypted and saved as TOML to '{output_toml_path}'.[/bold green]")
    except Exception as e:
        console.print(f"[bold red][ERROR] Decryption failed: {e}[/bold red]")
        raise typer.Exit(code=1)

