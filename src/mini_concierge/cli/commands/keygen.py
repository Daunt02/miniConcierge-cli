import typer
from rich.console import Console
from pathlib import Path
from mini_concierge.cli.core.crypto import generate_keypair, register_keypair, set_current_key, get_key_paths
from mini_concierge.cli.core.key_lifecycle import (
    generate_versioned_keypair,
    register_versioned_keypair,
    get_current_key_paths,
    get_current_key_id,
    get_current_version_id,
    set_active_key_version,
    retire_key_version,
    revoke_key_version,
    list_key_versions,
    verify_key_material_integrity,
)

app = typer.Typer(help='Manage Ed25519 cryptographic keys (P0-5: Immutable Key Lineage)')
console = Console()


@app.command('generate')
def generate(
    key_id: str = typer.Option(..., '--key-id', help='Logical identifier for the key family (e.g., "production")'),
    force: bool = typer.Option(False, '--force', help='Allow overwriting the current key (use with caution)'),
    set_current: bool = typer.Option(True, '--set-current/--no-set-current', help='Set this key as current'),
):
    """
    Generates a secure Ed25519 private/public keypair and registers it in the
    immutable versioned keystore.
    
    P0-5: Each key generation creates a new IMMUTABLE version. Existing keys
    are NEVER overwritten. Key material is always recoverable for historical verification.
    """
    try:
        from mini_concierge.cli.core.key_lifecycle import load_registry
        
        registry = load_registry()
        existing_versions = registry.get_versions_for_key_id(key_id)
        
        if existing_versions and not force:
            active = next((v for v in existing_versions if v.is_usable_for_signing()), None)
            console.print(
                f'[bold red][ERROR] Key id "{key_id}" already has {len(existing_versions)} version(s). '
                f'Use --force to create a new version (rotation).[/bold red]'
            )
            raise typer.Exit(code=1)

        # Generate keypair
        private_pem, public_pem = generate_versioned_keypair()
        
        # Auto-increment version number
        next_version = len(existing_versions) + 1
        version_id = f"{key_id}-v{next_version}"
        
        # Register with immutable versioning
        version_dir = register_versioned_keypair(
            key_id=key_id,
            version_id=version_id,
            private_pem=private_pem,
            public_pem=public_pem,
            rotation_reason=None,
        )
        
        if set_current:
            # Already set by register_versioned_keypair
            pass

        priv, pub = Path(version_dir) / 'private.pem', Path(version_dir) / 'public.pem'
        console.print(f'[bold green][OK] Generated Ed25519 keypair: {version_id}[/bold green]')
        console.print(f'Key ID: [cyan]{key_id}[/cyan]')
        console.print(f'Version: [cyan]{version_id}[/cyan]')
        console.print(f'Private: {priv}')
        console.print(f'Public: {pub}')
        console.print(
            '[dim]P0-5: This version is immutable. Previous versions remain usable for '
            'historical signature verification.[/dim]'
        )
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[bold red][ERROR] Key generation failed: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('show')
def show(
    key_path: str = typer.Argument('public.pem', help='Path to the PUBLIC key file only'),
    show_private: bool = typer.Option(False, '--show-private', help='⚠️  Show private key (requires explicit flag)'),
):
    """
    Displays contents of a PUBLIC key file.
    
    P0-5 SAFEGUARD: Private keys are NOT shown by default. Use --show-private
    only if explicitly needed, and be aware this may log access.
    """
    path = Path(key_path)
    if not path.exists():
        console.print(f'[bold red][ERROR] Key file {key_path} not found.[/bold red]')
        raise typer.Exit(code=1)

    # Safety check: refuse to show private keys without explicit flag
    if ('private' in path.name.lower() or path.name == 'private.pem') and not show_private:
        console.print(
            f'[bold red][ERROR] Refusing to display private key without --show-private flag.[/bold red]'
        )
        console.print(
            '[yellow]For security, use --show-private if you intentionally want to view '
            'the private key file. This action may be logged.[/yellow]'
        )
        raise typer.Exit(code=1)

    try:
        content = path.read_text(encoding='utf-8')
        console.print(f'[bold magenta]Key File Contents ({path.name}):[/bold magenta]')
        console.print(content)
        if 'private' in path.name.lower():
            console.print(
                '[bold red]⚠️  WARNING: You are viewing a private key. Protect this file carefully![/bold red]'
            )
    except Exception as e:
        console.print(f'[bold red][ERROR] Failed to read key: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('rotate')
def rotate(
    key_id: str = typer.Option(..., '--key-id', help='Logical key family to rotate'),
    reason: str = typer.Option('', '--reason', help='Reason for rotation (e.g., "scheduled-maintenance")'),
    set_current: bool = typer.Option(True, '--set-current/--no-set-current', help='Set this key as current'),
):
    """
    Performs non-destructive key rotation.
    
    P0-5: Rotation creates a NEW IMMUTABLE version and marks the previous
    version as RETIRED. Old key material is never destroyed. Historical
    signatures remain verifiable.
    """
    try:
        from mini_concierge.cli.core.key_lifecycle import load_registry
        
        registry = load_registry()
        existing_versions = registry.get_versions_for_key_id(key_id)
        
        if not existing_versions:
            console.print(
                f'[bold red][ERROR] No existing key "{key_id}". '
                f'Use "keygen generate --key-id {key_id}" first.[/bold red]'
            )
            raise typer.Exit(code=1)

        # Generate new keypair
        private_pem, public_pem = generate_versioned_keypair()
        
        # Create new version ID
        next_version = len(existing_versions) + 1
        version_id = f"{key_id}-v{next_version}"
        
        # Register (this marks previous ACTIVE as RETIRED)
        version_dir = register_versioned_keypair(
            key_id=key_id,
            version_id=version_id,
            private_pem=private_pem,
            public_pem=public_pem,
            rotation_reason=reason or None,
        )

        priv, pub = Path(version_dir) / 'private.pem', Path(version_dir) / 'public.pem'
        console.print(f'[bold green][OK] Rotated Ed25519 keypair: {version_id}[/bold green]')
        console.print(f'Key ID: [cyan]{key_id}[/cyan]')
        console.print(f'New version: [cyan]{version_id}[/cyan]')
        if reason:
            console.print(f'Reason: [yellow]{reason}[/yellow]')
        console.print(f'Private: {priv}')
        console.print(f'Public: {pub}')
        console.print(
            '[dim]P0-5: Previous version marked RETIRED (still usable for '
            'historical signature verification).[/dim]'
        )
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[bold red][ERROR] Key rotation failed: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('current')
def current():
    """Show the current active key version and paths."""
    try:
        from mini_concierge.cli.core.key_lifecycle import load_registry
        
        registry = load_registry()
        current_version = registry.get_current_version()
        
        if not current_version:
            console.print('[bold yellow]No active key version set.[/bold yellow]')
            raise typer.Exit(code=1)
        
        priv, pub = get_current_key_paths()
        
        console.print(f'[bold cyan]Current Key Version:[/bold cyan]')
        console.print(f'  Key ID: {current_version.key_id}')
        console.print(f'  Version: {current_version.version_id}')
        console.print(f'  State: [bold green]{current_version.state.value}[/bold green]')
        console.print(f'  Created: {current_version.created_at}')
        if priv and pub:
            console.print(f'  Private: {priv}')
            console.print(f'  Public: {pub}')
    except Exception as e:
        console.print(f'[bold red][ERROR] Unable to read current key: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('list-versions')
def list_versions(
    key_id: str = typer.Option(None, '--key-id', help='Filter by key family'),
):
    """List all key versions and their states.
    
    P0-5: Shows the complete immutable history of all key versions,
    including RETIRED and REVOKED versions.
    """
    try:
        from rich.table import Table
        
        versions = list_key_versions(key_id)
        
        if not versions:
            if key_id:
                console.print(f'[yellow]No versions found for key family "{key_id}"[/yellow]')
            else:
                console.print('[yellow]No keys registered yet.[/yellow]')
            return
        
        table = Table(
            'Key ID',
            'Version ID',
            'State',
            'Created',
            'Algorithm',
            title='[bold cyan]Key Lineage (P0-5: Immutable History)[/bold cyan]'
        )
        
        for v in sorted(versions, key=lambda x: x.created_at):
            state_style = {
                'ACTIVE': 'bold green',
                'RETIRED': 'yellow',
                'REVOKED': 'bold red',
            }.get(v.state.value, 'white')
            
            table.add_row(
                v.key_id,
                v.version_id,
                f'[{state_style}]{v.state.value}[/{state_style}]',
                v.created_at[:19],  # ISO date without seconds
                v.algorithm,
            )
        
        console.print(table)
    except Exception as e:
        console.print(f'[bold red][ERROR] Failed to list versions: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('retire')
def retire(
    version_id: str = typer.Option(..., '--version-id', help='Version to retire (e.g., "production-v1")'),
):
    """Retire a key version (marks as RETIRED but does not delete).
    
    RETIRED keys cannot sign new content but remain usable for
    historical signature verification.
    """
    try:
        retire_key_version(version_id)
        console.print(f'[bold green][OK] Retired key version: {version_id}[/bold green]')
        console.print(
            '[dim]Version remains available for historical signature verification.[/dim]'
        )
    except Exception as e:
        console.print(f'[bold red][ERROR] Failed to retire key: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('revoke')
def revoke(
    version_id: str = typer.Option(..., '--version-id', help='Version to revoke'),
    reason: str = typer.Option('', '--reason', help='Reason for revocation'),
):
    """Revoke a key version (terminal state, marks as compromised).
    
    REVOKED keys cannot sign new content. Historical signature verification
    depends on security policy (may still be allowed).
    """
    try:
        revoke_key_version(version_id, reason)
        console.print(f'[bold red][OK] Revoked key version: {version_id}[/bold red]')
        if reason:
            console.print(f'[yellow]Reason:[/yellow] {reason}')
        console.print(
            '[dim]Revocation is permanent. Version material is preserved for forensics.[/dim]'
        )
    except Exception as e:
        console.print(f'[bold red][ERROR] Failed to revoke key: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('verify-integrity')
def verify_integrity(
    version_id: str = typer.Option(None, '--version-id', help='Version to verify (default: current)'),
):
    """Verify that key material has not been tampered with.
    
    Compares current file hashes against registry hashes to detect
    unauthorized modifications.
    """
    try:
        from mini_concierge.cli.core.key_lifecycle import load_registry
        
        check_version = version_id
        if not check_version:
            current = load_registry().get_current_version()
            if not current:
                console.print('[bold yellow]No active key to verify.[/bold yellow]')
                raise typer.Exit(code=1)
            check_version = current.version_id
        
        if verify_key_material_integrity(check_version):
            console.print(f'[bold green][OK] Key material integrity verified: {check_version}[/bold green]')
        else:
            console.print(
                f'[bold red][ERROR] Key material integrity check FAILED: {check_version}[/bold red]'
            )
            console.print(
                '[bold red]This may indicate tampering or corruption.[/bold red]'
            )
            raise typer.Exit(code=1)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[bold red][ERROR] Integrity check failed: {e}[/bold red]')
        raise typer.Exit(code=1)

