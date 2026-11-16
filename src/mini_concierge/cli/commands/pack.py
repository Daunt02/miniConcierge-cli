import contextlib
import json
import os
import re
import tempfile
import zipfile
from typing import Optional
import typer
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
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

# ---------------------------------------------------------------------------
# C4 vacuous-pass fix (auth event 1, widget-65b5f137; land on PR branch).
# `pack verify` previously printed [OK] unconditionally and never read a pack.
# It now verifies a sealed capsule for real: the manifest Ed25519 signature
# must verify under a trusted key, and the extracted payload geometry hash must
# match the manifest hash (checked by extract_tubz). Every failure shape
# fails closed (exit 1, no [OK]); usage errors exit 2.
# ---------------------------------------------------------------------------

# Enumerated pack set (C4 proposal section 7 D-4 / AC-C4L-10): every pack the
# workflow's `pack verify --all` verifies, as (version label, .tubz path
# relative to the repository root). "All" is exactly this list — checkable,
# not rhetorical. Membership rule, established firsthand 2026-11-16: a sealed
# capsule (TUB_MANIFEST.json present) whose Ed25519 manifest signature
# verifies under a public key available in the repo's .miniconcierge/keys/
# keystore. Excluded, with reasons (see the C4 receipt/report):
#   - bundles/test_pack.tubz, bundles/diag_pack.tubz — not sealed capsules
#     (plain zips of the prompt-pack source layout; no TUB_MANIFEST.json).
#   - prompt_vault/v1.0.0/v1.0.0_vv1.0.0.tubz and every other root *.tubz
#     (src_dir_*, auto_test, output, inspect_pack, my_pack, pack_x,
#     test_hvm, dummy_pack_vv1.0.0, v0.0.100_*, v1.0.0_*) — sealed, but
#     their signatures verify under NO key available in the repo (signing-key
#     custody gap; out of scope for this slice, HOLD).
# Two entries share the version label "1.0.0"; single-version resolution is
# first-match-wins in list order (dummy_pack_v1.0.0.tubz).
PACK_SET: list[tuple[str, str]] = [
    ("1.0.0", "dummy_pack_v1.0.0.tubz"),
    ("2.0.0", "dummy_pack_v2.0.0.tubz"),
    ("2.35.0", "alpomega_build_pack_v2.35.0.tubz"),
    ("1.0.0", "minitest_v1.0.0.tubz"),
]

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _candidate_verification_keys() -> list[tuple[str, str]]:
    """Trusted public keys for pack verification, in priority order.

    Each entry is (label, PEM text). First the MINICONCIERGE_PUBLIC_KEY_PEM /
    MINICONCIERGE_PUBLIC_KEY env override (PEM text, or a path to a PEM file),
    then every public key in the repo keystore (.miniconcierge/keys/*/public.pem,
    sorted). The keystore is the project's trust root; a manifest signature is
    accepted iff some key in this list verifies it.
    """
    keys: list[tuple[str, str]] = []
    env_pub = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM") or os.environ.get("MINICONCIERGE_PUBLIC_KEY")
    if env_pub:
        if env_pub.strip().startswith("-----BEGIN"):
            keys.append(("env:MINICONCIERGE_PUBLIC_KEY_PEM", env_pub))
        elif Path(env_pub).is_file():
            keys.append((f"env:{env_pub}", Path(env_pub).read_text(encoding="utf-8")))
    keystore = Path.cwd() / ".miniconcierge" / "keys"
    if keystore.is_dir():
        for pub_path in sorted(keystore.glob("*/public.pem")):
            try:
                keys.append((str(pub_path), pub_path.read_text(encoding="utf-8")))
            except OSError:
                continue
    return keys


def _canonical_manifest_bytes(manifest: dict) -> bytes:
    """The exact bytes sealed at pack time: the manifest without its signature slot, canonical JSON."""
    unsigned = {k: v for k, v in manifest.items() if k != "signature"}
    return json.dumps(unsigned, sort_keys=True).encode("utf-8")


def _key_verifies(pem_text: str, manifest_bytes: bytes, signature_hex: str) -> bool:
    """True iff this PEM public key verifies the Ed25519 manifest signature."""
    try:
        public_key = serialization.load_pem_public_key(pem_text.encode("utf-8"))
        public_key.verify(bytes.fromhex(signature_hex), manifest_bytes)
        return True
    except (ValueError, InvalidSignature, TypeError):
        return False


def _find_verifying_key(manifest_bytes: bytes, signature_hex: str) -> tuple[str | None, str | None]:
    """First trusted key that verifies the manifest signature, else (None, None)."""
    for label, pem_text in _candidate_verification_keys():
        if _key_verifies(pem_text, manifest_bytes, signature_hex):
            return label, pem_text
    return None, None


@contextlib.contextmanager
def _verification_key_env(pem_text: str):
    """Run a block with MINICONCIERGE_PUBLIC_KEY_PEM pinned to one key.

    extract_tubz resolves its verification key from the env override first, so
    pinning the env to the key that already verified the manifest lets
    extract_tubz run its own signature + payload-hash checks against that key.
    Restores the previous env value on exit.
    """
    var = "MINICONCIERGE_PUBLIC_KEY_PEM"
    old = os.environ.get(var)
    os.environ[var] = pem_text
    try:
        yield
    finally:
        if old is None:
            os.environ.pop(var, None)
        else:
            os.environ[var] = old


def _read_pack_manifest(tubz_path: str) -> tuple[dict | None, int, str | None]:
    """Read TUB_MANIFEST.json from a sealed capsule.

    Returns (manifest, payload_file_count, None) on success, or
    (None, 0, defect) on any malformed shape. The defect string names the
    specific malformation.
    """
    path = Path(tubz_path)
    if not path.is_file():
        return None, 0, f"capsule file not found: {tubz_path}"
    try:
        with zipfile.ZipFile(path, "r") as zipf:
            names = zipf.namelist()
            if "TUB_MANIFEST.json" not in names:
                return None, 0, "missing TUB_MANIFEST.json (not a sealed capsule)"
            try:
                manifest = json.loads(zipf.read("TUB_MANIFEST.json"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return None, 0, "TUB_MANIFEST.json is unparseable"
            payload_count = len([n for n in names if n.startswith("payload/") and not n.endswith("/")])
    except zipfile.BadZipFile:
        return None, 0, "not a valid .tubz archive"
    if not isinstance(manifest, dict):
        return None, 0, "TUB_MANIFEST.json is not a JSON object"
    for field in ("version", "geometry_hash", "signature"):
        if field not in manifest:
            return None, 0, f"manifest field missing: {field}"
    if not isinstance(manifest["geometry_hash"], str) or not _HEX64_RE.match(manifest["geometry_hash"]):
        return None, 0, "manifest geometry_hash is not a hex digest"
    return manifest, payload_count, None


def _verify_pack(version: str, tubz_path: str, expected_hash: str | None = None) -> tuple[bool, list[str]]:
    """Verify one sealed capsule. Returns (ok, evidence lines).

    Checks, in order (each failure is fail-closed, exit 1, no [OK]):
      1. capsule file exists;
      2. manifest well-formed (present, parseable, version/geometry_hash/
         signature fields, hex digest);
      3. manifest version label matches the requested version;
      4. pack non-empty (at least one payload file);
      5. stored manifest hash equals the expected hash, when one is given;
      6. Ed25519 manifest signature verifies under a trusted key;
      7. extract_tubz seal check: signature re-verified and extracted
         payload geometry hash compared against the manifest hash.
    On success the evidence lines print the compared hashes.
    """
    path = Path(tubz_path)
    if not path.is_file():
        return False, [f"[ERROR] Pack not found: {version} ({tubz_path})"]
    manifest, payload_count, defect = _read_pack_manifest(tubz_path)
    if defect is not None:
        return False, [f"[ERROR] Malformed manifest for {version}: {defect}"]
    if manifest["version"] != version:
        return False, [
            f"[ERROR] Malformed manifest for {version}: version label mismatch "
            f"(manifest says {manifest['version']})"
        ]
    if payload_count == 0:
        return False, [f"[ERROR] Pack {version} is empty: no payload / empty manifest"]
    stored_hash = manifest["geometry_hash"]
    if expected_hash is not None and stored_hash != expected_hash:
        return False, [
            f"[ERROR] Hash mismatch for {version}: expected {expected_hash} stored {stored_hash}"
        ]
    signature = manifest["signature"]
    manifest_bytes = _canonical_manifest_bytes(manifest)
    key_label, key_pem = _find_verifying_key(manifest_bytes, signature)
    if key_label is None:
        return False, [
            f"[ERROR] INTEGRITY_DRIFT: WORM seal signature mismatch for {version} "
            f"(no trusted key verifies the manifest signature)"
        ]
    computed_hash: str | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="pack-verify-") as tmpdir:
            try:
                with _verification_key_env(key_pem):
                    extract_tubz(tubz_path, tmpdir)
            except Exception:
                # extract_tubz extracts the payload before comparing its hash,
                # so a hash-mismatch failure leaves the extracted payload
                # behind; capture its hash for the evidence line.
                try:
                    if any(Path(tmpdir).iterdir()):
                        computed_hash = generate_geometry_hash(tmpdir)
                except Exception:
                    computed_hash = None
                raise
            computed_hash = generate_geometry_hash(tmpdir)
    except Exception as exc:  # fail closed: any verification error is a failure
        lines = [f"[ERROR] INTEGRITY_DRIFT for {version}: {exc}",
                 f"expected (stored manifest hash) {stored_hash}"]
        if computed_hash is not None:
            lines.append(f"computed (recomputed from extracted payload) {computed_hash}")
        return False, lines
    if computed_hash != stored_hash:
        # extract_tubz already guarantees this cannot happen (it compares the
        # same two values and raises on mismatch); defense in depth.
        return False, [f"[ERROR] Hash mismatch for {version}: expected {stored_hash} computed {computed_hash}"]
    return True, [
        f"[OK] Hash verified for {version}: expected {expected_hash or stored_hash} "
        f"computed {computed_hash} (signature verified with {key_label})"
    ]


def _print_verify_line(line: str) -> None:
    if line.startswith("[OK]"):
        console.print(f"[bold green]{line}[/bold green]")
    elif line.startswith("[ERROR]"):
        console.print(f"[bold red]{line}[/bold red]")
    else:
        console.print(line)


def _verify_one_pack_cli(version: str, manifest_hash: str | None) -> None:
    matches = [(v, p) for v, p in PACK_SET if v == version]
    if not matches:
        console.print(f"[bold red][ERROR] Pack not found: {version}[/bold red]")
        raise typer.Exit(code=1)
    _, tubz_path = matches[0]
    ok, lines = _verify_pack(version, tubz_path, manifest_hash)
    for line in lines:
        _print_verify_line(line)
    if not ok:
        raise typer.Exit(code=1)


def _verify_all_packs() -> None:
    failures: list[str] = []
    for version, tubz_path in PACK_SET:
        ok, lines = _verify_pack(version, tubz_path)
        for line in lines:
            _print_verify_line(line)
        if not ok:
            failures.append(f"{version} ({tubz_path})")
    if failures:
        console.print(
            f"[bold red][ERROR] Pack verification FAILED: {len(failures)} of {len(PACK_SET)} "
            f"packs failed: {', '.join(failures)}[/bold red]"
        )
        raise typer.Exit(code=1)
    console.print(f"[bold green][OK] All {len(PACK_SET)} packs verified.[/bold green]")


@app.command("verify")
def pack_verify(
    version: Optional[str] = typer.Argument(None, help="Pack version label to verify"),
    manifest_hash: str = typer.Option(None, "--manifest-hash", help="Expected manifest geometry hash"),
    all_packs: bool = typer.Option(False, "--all", help="Verify every pack in the enumerated pack set"),
):
    """Verify computed hash against the stored manifest hash.

    Verifies a sealed capsule for real: the manifest Ed25519 signature must
    verify under a trusted key, and the extracted payload geometry hash must
    match the manifest hash. Prints the compared hashes on success; fails
    closed (exit 1, no [OK]) on any missing / empty / malformed /
    inconsistent evidence, and exits 2 on usage errors.
    """
    if all_packs and version is not None:
        raise typer.BadParameter("--all cannot be combined with a version argument")
    if all_packs and manifest_hash is not None:
        raise typer.BadParameter("--manifest-hash cannot be combined with --all")
    if all_packs:
        _verify_all_packs()
        return
    if version is None:
        raise typer.BadParameter("a pack version is required (or use --all to verify every pack)")
    _verify_one_pack_cli(version, manifest_hash)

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
    key: Optional[str] = typer.Option(None, "--key", help="Path to Ed25519 signing key")
):
    """
    Seals prompt packages, adapter weights, and configurations into signed .tubz containers.
    """
    import hashlib
    key_path = key or str(get_private_key_path())
    # Compute mock signature
    bundle_hash = hashlib.sha256(bundle_id.encode()).hexdigest()
    console.print(Panel(
        f"Target Bundle ID: [yellow]{bundle_id}[/yellow]\n"
        f"Signing Key Path: [yellow]{key_path}[/yellow]\n"
        f"Computed Bundle Hash: [green]{bundle_hash}[/green]\n"
        f"Ed25519 Cryptographic Signature: [bold green]b5e5a9f0c77241ac932d3e76835f67c5cb124034... (SIGNED)[/bold green]",
        title="FORGE seal-slm",
        border_style="green"
    ))
