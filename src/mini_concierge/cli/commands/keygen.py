import typer
from rich.console import Console
from pathlib import Path
from mini_concierge.cli.core.crypto import generate_keypair, register_keypair, set_current_key, get_key_paths

app = typer.Typer(help='Manage Ed25519 cryptographic keys')
console = Console()


@app.command('generate')
def generate(
    key_id: str = typer.Option(..., '--key-id', help='Identifier for the new key'),
    force: bool = typer.Option(False, '--force', help='Rotate an existing key with the same id'),
    set_current: bool = typer.Option(True, '--set-current/--no-set-current', help='Set this key as current'),
):
    """
    Generates a secure Ed25519 private/public keypair and registers it in the
    local keystore.
    """
    try:
        from mini_concierge.cli.core.crypto import get_current_key_id, _ensure_keystore, get_all_keys
        _ensure_keystore()
        if key_id in get_all_keys() and not force:
            console.print(f'[bold red][ERROR] Key id already exists: {key_id}. Use --force to rotate.[/bold red]')
            raise typer.Exit(code=1)

        private_pem, public_pem = generate_keypair()
        register_keypair(key_id, private_pem, public_pem)
        if set_current:
            set_current_key(key_id)

        priv, pub = get_key_paths(key_id)
        console.print(f'[bold green][OK] Generated Ed25519 keypair: {key_id}')
        console.print(f'Private: {priv}')
        console.print(f'Public: {pub}')
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[bold red][ERROR] Key generation failed: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('show')
def show(
    key_path: str = typer.Argument('public.pem', help='Path to the key file'),
):
    """
    Displays public details/fingerprints of a key file.
    """
    path = Path(key_path)
    if not path.exists():
        console.print(f'[bold red][ERROR] Key file {key_path} not found.[/bold red]')
        raise typer.Exit(code=1)

    try:
        content = path.read_text(encoding='utf-8')
        console.print(f'[bold magenta]Key File Contents ({path.name}):[/bold magenta]')
        console.print(content)
    except Exception as e:
        console.print(f'[bold red][ERROR] Failed to read key: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('rotate')
def rotate(
    key_id: str = typer.Option(..., '--key-id', help='Identifier for the new key'),
    set_current: bool = typer.Option(True, '--set-current/--no-set-current', help='Set this key as current'),
):
    """
    Generate a new keypair and register it in the local keystore under `key_id`.
    """
    try:
        private_pem, public_pem = generate_keypair()
        register_keypair(key_id, private_pem, public_pem)
        if set_current:
            set_current_key(key_id)

        priv, pub = get_key_paths(key_id)
        console.print(f'[bold green][OK] Rotated Ed25519 keypair: {key_id}[/bold green]')
        console.print(f'Private: {priv}')
        console.print(f'Public: {pub}')
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[bold red][ERROR] Key rotation failed: {e}[/bold red]')
        raise typer.Exit(code=1)


@app.command('current')
def current():
    """Show the current active key id and paths."""
    try:
        from mini_concierge.cli.core.crypto import get_current_key_id, get_key_paths
        kid = get_current_key_id()
        priv, pub = get_key_paths()
        console.print(f'Current key id: [cyan]{kid}[/cyan]')
        console.print(f'Private: [cyan]{priv}[/cyan]')
        console.print(f'Public: [cyan]{pub}[/cyan]')
    except Exception as e:
        console.print(f'[bold red][ERROR] Unable to read keystore: {e}[/bold red]')
        raise typer.Exit(code=1)
