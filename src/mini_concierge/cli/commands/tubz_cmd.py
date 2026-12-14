"""
tubz_cmd.py — CabDriver Sub-commands for Binary TUBz Management
Exposes load-tubz, tubz-lookup, list-tubz, and seal-tubz subcommands.
"""

from __future__ import annotations

import base64
import json
import os
import uuid
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from miniHDC.registry import DurableRegistry
from miniHDC.tubz import MiniHDCStore, read_tubz, reseal_tubz, write_tubz

app = typer.Typer(
    help="CabDriver Binary TUBz Asset Management (v2.36)",
    rich_markup_mode="rich",
)
console = Console()


def _format_error(stage: str, code: str, message: str, location: str) -> str:
    """Format structured JSON error object."""
    return json.dumps(
        {
            "error": True,
            "stage": stage,
            "code": code,
            "message": message,
            "location": location,
        },
        indent=2,
    )


@app.command("load-tubz")
def load_tubz(
    path_or_uuid: str = typer.Argument(..., help="Path to .tubz binary file or UUID in index"),
    index_file: str = typer.Option("tubz_index.json", "--index-file", help="Path to index map"),
    trusted_keys: Optional[str] = typer.Option(None, "--trusted-keys", help="Path to a trusted-keys TOML file (v2 verification)"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Read a binary .tubz file into a verified snapshot, validate the
    payload hash (integrity-only for v1; Ed25519 signature verification
    for v2 when --trusted-keys is supplied), and register the bundle in
    MiniHDCStore.
    """
    target_path = path_or_uuid

    # Resolve UUID alias via index file if applicable
    if not os.path.exists(target_path) and os.path.exists(index_file):
        try:
            with open(index_file) as f:
                index_map = json.load(f)
                if path_or_uuid in index_map:
                    target_path = index_map[path_or_uuid]
        except Exception:
            pass

    if not os.path.exists(target_path):
        err = _format_error("LOAD_TUBZ", "FILE_NOT_FOUND", f"Target file not found: {target_path}", "load-tubz")
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=1)

    try:
        handle = read_tubz(target_path, trusted_keys=trusted_keys)
        store = MiniHDCStore.get_instance()
        bundle_uuid_str = str(handle.header.bundle_uuid)
        store.add_bundle(bundle_uuid_str, handle)

        result = {
            "status": "LOADED",
            "uuid": bundle_uuid_str,
            "file_path": target_path,
            "vector_count": handle.header.vector_count,
            "dimension": handle.header.vector_dim,
            "tick": handle.header.tick,
            "payload_hash": handle.header.payload_hash.hex(),
            "has_signature": len(handle.header.signature) > 0,
            "authenticated": handle.authenticated,
            "key_version": handle.key_version,
            "signer": handle.signer,
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            console.print(f"[bold green]Successfully loaded TUBz bundle[/bold green] [cyan]{bundle_uuid_str}[/cyan]")
            console.print(f"Vectors: [white]{handle.header.vector_count}[/white] | Dim: [white]{handle.header.vector_dim}[/white] | Tick: [white]{handle.header.tick}[/white]")
            if handle.authenticated:
                console.print(f"Authenticated: [green]YES[/green] | Key: [white]{handle.key_version}[/white] | Signer: [white]{handle.signer}[/white]")
            else:
                console.print("Authenticated: [yellow]NO (integrity-only)[/yellow]")

    except Exception as e:
        err = _format_error("LOAD_TUBZ", "C5_TUBZ_INTEGRITY_VIOLATION", str(e), target_path)
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)


@app.command("tubz-lookup")
def tubz_lookup(
    bundle_uuid: str = typer.Argument(..., help="Bundle UUID"),
    index: int = typer.Option(..., "--index", "-i", help="0-indexed vector index"),
    encoding: str = typer.Option("hex", "--format", help="Representation format [hex|base64]"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Fetch the N-th vector from a loaded bundle in MiniHDCStore in O(1) time.
    """
    store = MiniHDCStore.get_instance()
    try:
        vec_u64_tuple = store.get_vector(bundle_uuid, index)

        # Convert u64 tuple into raw binary slice
        raw_bytes = bytearray()
        import struct
        for val in vec_u64_tuple:
            raw_bytes.extend(struct.pack("<Q", val))

        if encoding.lower() == "base64":
            encoded_str = base64.b64encode(raw_bytes).decode("ascii")
        else:
            encoded_str = raw_bytes.hex()

        result = {
            "uuid": bundle_uuid,
            "index": index,
            "format": encoding.lower(),
            "vector": encoded_str[:64] + "..." if not json_output else encoded_str,
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            console.print(f"[bold cyan]TUBz Vector Lookup[/bold cyan] [uuid={bundle_uuid}, index={index}]")
            console.print(f"Format ({encoding}): [green]{encoded_str[:80]}...[/green]")

    except KeyError:
        err = _format_error("TUBZ_LOOKUP", "TUBZ_NOT_LOADED", f"Bundle UUID {bundle_uuid} is not loaded", "tubz-lookup")
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=1)
    except IndexError as ie:
        err = _format_error("TUBZ_LOOKUP", "INDEX_OUT_OF_BOUNDS", str(ie), "tubz-lookup")
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)
    except Exception as e:
        err = _format_error("TUBZ_LOOKUP", "LOOKUP_ERROR", str(e), "tubz-lookup")
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=3)


@app.command("list-tubz")
def list_tubz(
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Enumerate all binary TUBz bundles currently loaded in the session registry.
    """
    store = MiniHDCStore.get_instance()
    bundles = store.list_bundles()

    if json_output:
        print(json.dumps(bundles, indent=2))
        return

    table = Table(title="Loaded Binary TUBz Session Bundles", header_style="bold magenta")
    table.add_column("UUID", style="cyan")
    table.add_column("Vectors", style="green")
    table.add_column("Tick", style="yellow")
    table.add_column("Size (bytes)", style="dim")
    table.add_column("Signed", style="bold white")
    table.add_column("Authenticated", style="bold white")
    table.add_column("Signer", style="cyan")
    table.add_column("Payload SHA-256 (Truncated)", style="dim")

    for b in bundles:
        table.add_row(
            b["uuid"],
            str(b["vector_count"]),
            str(b["tick"]),
            str(b["file_size"]),
            "✓ YES" if b["has_signature"] else "✗ NO",
            "✓ YES" if b.get("authenticated") else "✗ NO",
            str(b.get("signer") or "-"),
            b["payload_hash"][:16] + "...",
        )

    console.print(table)


@app.command("seal-tubz")
def seal_tubz(
    out_path: str = typer.Option(..., "--out", "-o", help="Output path for .tubz file"),
    tick: int = typer.Option(1, "--tick", help="Logical clock tick"),
    bundle_uuid: Optional[str] = typer.Option(None, "--uuid", help="Custom UUID (default auto-gen)"),
    envelope_file: Optional[str] = typer.Option(None, "--envelope", help="Envelope JSON path to update tubz_refs"),
    key_version: Optional[str] = typer.Option(None, "--key-version", help="Key version to sign with (v2 authenticated seal; omit for v1 integrity-only)"),
    tenant: Optional[str] = typer.Option(None, "--tenant", help="Tenant id registering the bundle (key_id IS the tenant; defaults to the signing key's family)"),
    registry_db: Optional[str] = typer.Option(None, "--registry-db", help="Durable registry DB path (default: <out stem>.db beside the output)"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger", help="Lineage ledger path (default: hdc_ledger.json beside the registry DB)"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Seal on-the-fly hypervector data into a binary .tubz file and update capsule envelope.
    With --key-version the seal is a v2 authenticated bundle (Ed25519 via
    sign_payload_with_version); without it the seal is v1 integrity-only.
    The bundle is registered in the durable registry (bundles row as the
    commit point) with a TUBZ_SEALED lineage block when a signing key is
    available.
    """
    try:
        b_uuid = uuid.UUID(bundle_uuid) if bundle_uuid else uuid.uuid4()
        # Generate 1 sample 10240-dim vector (160 u64 words)
        sample_vector = [[42] * 160]

        written_path = write_tubz(
            bundle_uuid=b_uuid,
            tick=tick,
            vectors=sample_vector,
            out_path=out_path,
            key_version=key_version,
        )

        keys = None
        if key_version is not None:
            from miniHDC.tubz import key_version_public_pem

            pem = key_version_public_pem(key_version)
            if pem is not None:
                keys = {key_version: {"public_key_pem": pem, "tenant": tenant}}
        handle = read_tubz(written_path, trusted_keys=keys)
        store = MiniHDCStore.get_instance()
        store.add_bundle(str(b_uuid), handle)

        # Durable registration (design G6): the bundles row is the commit
        # point; the lineage linkage follows (pending if no signing key).
        db_path = registry_db
        if db_path is None:
            base, _ext = os.path.splitext(written_path)
            db_path = base + ".db"
        registry = DurableRegistry.for_store(db_path, ledger_path=ledger_path)
        seal_tenant = tenant or handle.signer or "legacy"
        sealed = registry.seal_bundle(
            file_path=written_path, tenant=seal_tenant,
            key_version=key_version, ledger_path=ledger_path,
        )

        # os.path.relpath raises ValueError when the output and the CWD are
        # on different Windows drives; fall back to the absolute path (X3).
        try:
            relative_path = os.path.relpath(written_path)
        except ValueError:
            relative_path = written_path

        ref_entry = {
            "uuid": str(b_uuid),
            "relative_path": relative_path,
            "payload_sha256": handle.header.payload_hash.hex(),
            "signature_fingerprint": handle.header.signature.hex() if handle.header.signature else None,
            "authenticated": handle.authenticated,
            "key_version": handle.key_version,
            "signer": handle.signer,
            "lineage_status": sealed.get("lineage_status"),
            "lineage_block": sealed.get("lineage_block"),
        }

        # Update envelope.json if provided
        if envelope_file and os.path.exists(envelope_file):
            with open(envelope_file, "r+") as ef:
                env_data = json.load(ef)
                if "tubz_refs" not in env_data or not isinstance(env_data["tubz_refs"], list):
                    env_data["tubz_refs"] = []
                env_data["tubz_refs"].append(ref_entry)
                ef.seek(0)
                json.dump(env_data, ef, indent=2)
                ef.truncate()

        if json_output:
            print(json.dumps(ref_entry, indent=2))
        else:
            console.print(f"[bold green]Sealed binary bundle into[/bold green] [cyan]{written_path}[/cyan]")
            console.print(f"Recorded tubz_ref: [white]{ref_entry['uuid']}[/white] (SHA-256: {ref_entry['payload_sha256'][:12]}...)")
            if handle.authenticated:
                console.print(f"Authenticated: [green]YES[/green] (key {handle.key_version}, signer {handle.signer}) | Lineage: [white]{sealed.get('lineage_status')}[/white]")
            else:
                console.print("Authenticated: [yellow]NO (integrity-only v1)[/yellow]")

    except Exception as e:
        err = _format_error("SEAL_TUBZ", "SEAL_FAILED", str(e), out_path)
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)


@app.command("sweep")
def sweep_cmd(
    store_dir: str = typer.Option(".", "--store-dir", help="Directory holding .tubz files to reconcile"),
    registry_db: Optional[str] = typer.Option(None, "--registry-db", help="Durable registry DB path (default: <store-dir>/store.db)"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger", help="Lineage ledger path (default: hdc_ledger.json beside the registry DB)"),
    trusted_keys: Optional[str] = typer.Option(None, "--trusted-keys", help="Path to a trusted-keys TOML file (v2 verification)"),
    tenant: Optional[str] = typer.Option(None, "--tenant", help="Tenant for v1 orphans (v2 orphans use their signer's tenant)"),
    key_version: Optional[str] = typer.Option(None, "--key-version", help="Key version signing QUARANTINED blocks (default: the tenant's ACTIVE key)"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Reconcile orphaned .tubz files (design G6 sweep_orphans): files in
    the store directory with no bundles row are verified and registered,
    or moved to quarantine with a QUARANTINED ledger block. Never a
    silent delete.
    """
    try:
        db_path = registry_db or os.path.join(store_dir, "store.db")
        registry = DurableRegistry.for_store(db_path, ledger_path=ledger_path)
        report = registry.sweep_orphans(
            store_dir,
            ledger_path=ledger_path,
            trusted_keys=trusted_keys,
            tenant=tenant,
            key_version=key_version,
        )
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            console.print(
                f"[bold green]Sweep complete[/bold green] — registered: "
                f"[white]{report['registered']}[/white], quarantined: "
                f"[white]{report['quarantined']}[/white]"
            )
            for detail in report["details"]:
                console.print(f"  {detail['action']}: {detail['file']}")
    except Exception as e:
        err = _format_error("SWEEP", "SWEEP_FAILED", str(e), store_dir)
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)


@app.command("registry-status")
def registry_status_cmd(
    registry_db: str = typer.Option("store.db", "--registry-db", help="Durable registry DB path"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Show the durable registry's bundles: uuid, signer, tenant, lineage
    status, and whether the bundle file is still present.
    """
    try:
        registry = DurableRegistry.for_store(registry_db)
        rows = []
        for row in registry.list_bundles():
            status = registry.bundle_status(row["bundle_uuid"])
            rows.append({**row, "file_status": status["status"]})
        if json_output:
            print(json.dumps(rows, indent=2))
            return
        table = Table(title="Durable Registry Bundles", header_style="bold magenta")
        table.add_column("UUID", style="cyan")
        table.add_column("Signer", style="green")
        table.add_column("Tenant", style="yellow")
        table.add_column("Lineage", style="white")
        table.add_column("File", style="dim")
        for row in rows:
            table.add_row(
                row["bundle_uuid"],
                str(row.get("signer") or "-"),
                str(row.get("tenant") or "-"),
                str(row.get("lineage_status") or "-"),
                row["file_status"],
            )
        console.print(table)
    except Exception as e:
        err = _format_error("REGISTRY_STATUS", "REGISTRY_STATUS_FAILED", str(e), registry_db)
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)


@app.command("reseal")
def reseal_cmd(
    in_path: str = typer.Argument(..., help="Path to the v1 .tubz file to re-sign"),
    out_path: str = typer.Option(..., "--out", "-o", help="Output path for the v2 .tubz file"),
    key_version: str = typer.Option(..., "--key-version", help="Operator-held key version to sign with"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Re-sign a v1 bundle with an operator-held key (D-005-7 reseal): the
    same vectors, uuid, and tick become a valid v2 authenticated file.
    The input file is never modified in place.
    """
    try:
        written = reseal_tubz(in_path, key_version=key_version, out_path=out_path)
        result = {"status": "RESEALED", "input": in_path, "output": written, "key_version": key_version}
        if json_output:
            print(json.dumps(result, indent=2))
        else:
            console.print(f"[bold green]Re-sealed[/bold green] [cyan]{in_path}[/cyan] -> [cyan]{written}[/cyan] (key {key_version})")
    except Exception as e:
        err = _format_error("RESEAL", "RESEAL_FAILED", str(e), in_path)
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)
