"""
tubz_cmd.py — CabDriver Sub-commands for Binary TUBz Management
Exposes load-tubz, tubz-lookup, list-tubz, and seal-tubz subcommands.
"""

from __future__ import annotations

import json
import base64
import os
import uuid
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from miniHDC.tubz import write_tubz, read_tubz, MiniHDCStore, TubzHeader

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
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """
    Memory-map a binary .tubz file, validate payload hash and optional signature,
    and register the bundle in MiniHDCStore.
    """
    target_path = path_or_uuid

    # Resolve UUID alias via index file if applicable
    if not os.path.exists(target_path) and os.path.exists(index_file):
        try:
            with open(index_file, "r") as f:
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
        handle = read_tubz(target_path)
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
        }

        if json_output:
            print(json.dumps(result, indent=2))
        else:
            console.print(f"[bold green]Successfully loaded TUBz bundle[/bold green] [cyan]{bundle_uuid_str}[/cyan]")
            console.print(f"Vectors: [white]{handle.header.vector_count}[/white] | Dim: [white]{handle.header.vector_dim}[/white] | Tick: [white]{handle.header.tick}[/white]")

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
    table.add_column("Payload SHA-256 (Truncated)", style="dim")

    for b in bundles:
        table.add_row(
            b["uuid"],
            str(b["vector_count"]),
            str(b["tick"]),
            str(b["file_size"]),
            "✓ YES" if b["has_signature"] else "✗ NO",
            b["payload_hash"][:16] + "...",
        )

    console.print(table)


@app.command("seal-tubz")
def seal_tubz(
    out_path: str = typer.Option(..., "--out", "-o", help="Output path for .tubz file"),
    tick: int = typer.Option(1, "--tick", help="Logical clock tick"),
    bundle_uuid: Optional[str] = typer.Option(None, "--uuid", help="Custom UUID (default auto-gen)"),
    envelope_file: Optional[str] = typer.Option(None, "--envelope", help="Envelope JSON path to update tubz_refs"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
    key: Optional[str] = typer.Option(None, "--key", help="Path to PEM-encoded Ed25519 private key; signs the bundle. Without it the bundle is written UNSIGNED."),
) -> None:
    """
    Seal on-the-fly hypervector data into a binary .tubz file and update capsule envelope.
    """
    try:
        b_uuid = uuid.UUID(bundle_uuid) if bundle_uuid else uuid.uuid4()
        # Generate 1 sample 10240-dim vector (160 u64 words)
        sample_vector = [[42] * 160]

        private_key_pem: Optional[bytes] = None
        trusted_keys: Optional[list] = None
        if key:
            with open(key, "rb") as kf:
                private_key_pem = kf.read()
            # Derive the public key so the read-back below can verify the
            # signature we just produced (fail-closed read requires it).
            from cryptography.hazmat.primitives import serialization as _ser
            _priv = _ser.load_pem_private_key(private_key_pem, password=None)
            trusted_keys = [_priv.public_key().public_bytes(
                _ser.Encoding.PEM, _ser.PublicFormat.SubjectPublicKeyInfo)]

        written_path = write_tubz(
            bundle_uuid=b_uuid,
            tick=tick,
            vectors=sample_vector,
            out_path=out_path,
            private_key_pem=private_key_pem,
        )

        handle = read_tubz(written_path, trusted_keys=trusted_keys)
        store = MiniHDCStore.get_instance()
        store.add_bundle(str(b_uuid), handle)

        ref_entry = {
            "uuid": str(b_uuid),
            "relative_path": os.path.relpath(written_path),
            "payload_sha256": handle.header.payload_hash.hex(),
            "signature_fingerprint": handle.header.signature.hex() if handle.header.signature else None,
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
            if ref_entry["signature_fingerprint"]:
                console.print("[green]Bundle Ed25519 signature present.[/green]")
            else:
                console.print("[yellow]Note: bundle written UNSIGNED (no --key provided).[/yellow]")

    except Exception as e:
        err = _format_error("SEAL_TUBZ", "SEAL_FAILED", str(e), out_path)
        console.print(err if json_output else f"[bold red]{err}[/bold red]")
        raise typer.Exit(code=2)
