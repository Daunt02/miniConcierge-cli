"""Compliance and zero-drift checks."""
from __future__ import annotations

import typer
from rich.console import Console

from mini_concierge.utils import load_private_key

console = Console()
audit_app = typer.Typer(help="Auditing and compliance reports.")

@audit_app.command("run")
def run_audit() -> None:
    """Run compliance checks (FSIS, EDFT, FLRT)."""
    console.print("[magenta]Running full governance audit...[/magenta]")
    import json
    import os

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed448, ed25519

    if not os.path.exists("miniHDC_vault"):
        console.print("[yellow]No miniHDC_vault folder found. Nothing to audit.[/yellow]")
        return

    capsules = [f for f in os.listdir("miniHDC_vault") if f.endswith("_capsule.json")]

    passed = 0
    failed = 0
    for c in capsules:
        c_path = os.path.join("miniHDC_vault", c)
        with open(c_path, encoding="utf-8") as f:
            capsule = json.load(f)

        sig = capsule.get("signature")
        payload = capsule.copy()
        payload.pop("signature", None)

        try:
            private_pem = load_private_key()
            if private_pem is None:
                console.print("[red]Critical Error: private key not found![/red]")
                raise typer.Exit(code=1)
            priv = serialization.load_pem_private_key(private_pem, password=None)
            pub = priv.public_key()
            # Only Ed25519/Ed448 support verify(signature, data); other key
            # types raise TypeError here, which the handler below counts as FAIL.
            if not isinstance(pub, (ed25519.Ed25519PublicKey, ed448.Ed448PublicKey)):
                raise ValueError(f"Unsupported public key type for audit verification: {type(pub).__name__}")
            serialized = json.dumps(payload, sort_keys=True).encode('utf-8')
            pub.verify(bytes.fromhex(sig), serialized)
            console.print(f"  [green]PASS[/green]: {c} verified successfully.")
            passed += 1
        except Exception as e:
            console.print(f"  [red]FAIL[/red]: {c} failed verification: {e}")
            failed += 1

    console.print(f"[bold green]Audit Summary: {passed} passed, {failed} failed.[/bold green]")
    if failed > 0:
        raise typer.Exit(code=1)

@audit_app.command("zero-drift")
def zero_drift() -> None:
    """Scan WORM event sequence and guarantee mathematically bounded WORM state consistency."""
    console.print("[magenta]Running zero-drift integrity checks...[/magenta]")
    import hashlib
    import json
    import os

    ledger_path = "miniHDC_vault/ledger.json"
    if not os.path.exists(ledger_path):
        console.print("[yellow]No WORM ledger found at miniHDC_vault/ledger.json. Zero-drift check skipped.[/yellow]")
        return

    with open(ledger_path, encoding="utf-8") as f:
        ledger = json.load(f)

    prev_hash = "0" * 64
    drift_detected = False
    for idx, record in enumerate(ledger):
        entry = record.get("entry")
        entry_hash = record.get("entry_hash")
        chain_hash = record.get("chain_hash")

        computed_entry_hash = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
        if computed_entry_hash != entry_hash:
            console.print(f"  [red]Drift Detected![/red] Record {idx} entry hash mismatch.")
            drift_detected = True

        chain_hasher = hashlib.sha256()
        chain_hasher.update((prev_hash + entry_hash).encode())
        computed_chain_hash = chain_hasher.hexdigest()
        if computed_chain_hash != chain_hash:
            console.print(f"  [red]Drift Detected![/red] Record {idx} chain hash broken.")
            drift_detected = True

        prev_hash = chain_hash

    if drift_detected:
        console.print("[bold red]Zero-drift check failed! State sequence is corrupted.[/bold red]")
        raise typer.Exit(code=1)
    else:
        console.print("[bold green]Zero-drift check passed. Sequential chain-hash is 100% intact.[/bold green]")

