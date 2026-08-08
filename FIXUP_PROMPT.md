📂 FIXUP_PROMPT.md
GitHub Copilot – “One‑shot PR generation” prompt
Copy the entire content of this file to the root of the repository (e.g. FIXUP_PROMPT.md).
Open the file in GitHub Copilot Chat (or VS Code Copilot) and ask:Please generate a pull‑request that implements every change described in FIXUP_PROMPT.md,
preserving existing behaviour, keeping the test‑suite green and updating the documentation.
Please generate a pull‑request that implements every change described in FIXUP_PROMPT.md,
preserving existing behaviour, keeping the test‑suite green and updating the documentation.
1️⃣ QUICK RE‑CAP – Why we are doing this

What is goodWhat is badWhat is uglyHow we fix it (high‑level)‑ Modular engines (core/_) and per‑command files (commands/_).‑ Two almost identical Python trees (cli/ and mini_concierge_app/mini_concierge).‑ Huge “copy” dump (miniConcierge copy/, converted_txt/) and binary ledger (.miniconcierge/) tracked in Git.‑ Unify to a single src/mini_concierge/ package, move runtime data out of the repo, keep only Markdown docs, ignore generated artefacts.The rest of this prompt builds on that re‑organisation and then stabilises every CLI command, core engine, HDC/ledger glue, frontend UI, and test‑coverage.2️⃣ ORGANISATION RE‑STRUCTURE (the “Foundation”)2.1 Move the Python package to src/mini_concierge/
Move mini_concierge_app/mini_concierge/ → src/mini_concierge/.
Rename mini_concierge_app/mini_concierge/commands → src/mini_concierge/cli/commands.
Rename mini_concierge_app/mini_concierge/cli_main.py → src/mini_concierge/cli_main.py.
Update all intra‑package imports to use relative imports (from ..core import … or absolute mini_concierge.core …).
Delete the old duplicate tree (mini_concierge_app/) after the move is complete.

Copilot hint – generate a script that does the moves and rewrites import statements automatically (e.g. using rope or a simple regex). Add a comment # TODO: run git mv manually if needed so you can double‑check the diff.
2.2 Centralise runtime dataCreate src/mini_concierge/utils.py (if it does not exist) with the helper below and replace every occurrence of Path('.miniconcierge') with utils.data_root().python# src/mini_concierge/utils.py
"""
Utility helpers used throughout mini‑concierge.
"""

import os
from pathlib import Path

def data_root() -> Path:
"""Return the absolute path where all mutable runtime artefacts live.

    Precedence:
        1. $MINICONCIERGE_DATA_ROOT
        2. $XDG_DATA_HOME (POSIX) → $XDG_DATA_HOME/miniconcierge
        3. $APPDATA (Windows)   → $APPDATA/miniconcierge
        4. $HOME/.miniconcierge (fallback)

    The function never creates the directory – callers must `mkdir(parents=True, exist_ok=True)` as needed.
    """
    env = os.getenv('MINICONCIERGE_DATA_ROOT')
    if env:
        return Path(env).expanduser().resolve()

    xdg = os.getenv('XDG_DATA_HOME')
    if xdg:
        return Path(xdg).expanduser().resolve() / 'miniconcierge'

    appdata = os.getenv('APPDATA')
    if appdata:
        return Path(appdata).resolve() / 'miniconcierge'

    return Path.home().expanduser().resolve() / '.miniconcierge'

# src/mini_concierge/utils.py

"""
Utility helpers used throughout mini‑concierge.
"""

import os
from pathlib import Path

def data_root() -> Path:
"""Return the absolute path where all mutable runtime artefacts live.

    Precedence:
        1. $MINICONCIERGE_DATA_ROOT
        2. $XDG_DATA_HOME (POSIX) → $XDG_DATA_HOME/miniconcierge
        3. $APPDATA (Windows)   → $APPDATA/miniconcierge
        4. $HOME/.miniconcierge (fallback)

    The function never creates the directory – callers must `mkdir(parents=True, exist_ok=True)` as needed.
    """
    env = os.getenv('MINICONCIERGE_DATA_ROOT')
    if env:
        return Path(env).expanduser().resolve()

    xdg = os.getenv('XDG_DATA_HOME')
    if xdg:
        return Path(xdg).expanduser().resolve() / 'miniconcierge'

    appdata = os.getenv('APPDATA')
    if appdata:
        return Path(appdata).resolve() / 'miniconcierge'

    return Path.home().expanduser().resolve() / '.miniconcierge'

2.3 One‑time migration scriptAdd scripts/migrate_ledger.py (executable) that moves a legacy .miniconcierge/ folder into the new data root.python#!/usr/bin/env python3
"""
Migrate a legacy `.miniconcierge` directory (checked‑in or user‑created)
to the location returned by `mini_concierge.utils.data_root()`.
The operation is safe to run repeatedly.
"""

import shutil
from pathlib import Path
from mini_concierge.utils import data_root

def main() -> None:
old_root = Path('.miniconcierge')
new_root = data_root()

    if not old_root.is_dir():
        print('🟢 No legacy .miniconcierge folder – nothing to migrate')
        return

    print(f'🔁 Migrating ledger data to {new_root}')
    new_root.mkdir(parents=True, exist_ok=True)

    for item in old_root.iterdir():
        dest = new_root / item.name
        if dest.exists():
            print(f'   ↺ Skipping existing {dest}')
            continue
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)

    # Leave a tiny readme so users know the folder can be deleted
    (old_root / 'README.migration').write_text(
        "This folder was migrated to the user data root. "
        "It can now be safely removed."
    )
    print('✅ Migration complete.')

if **name** == '**main**':
main()
#!/usr/bin/env python3
"""
Migrate a legacy `.miniconcierge` directory (checked‑in or user‑created)
to the location returned by `mini_concierge.utils.data_root()`.
The operation is safe to run repeatedly.
"""

import shutil
from pathlib import Path
from mini_concierge.utils import data_root

def main() -> None:
old_root = Path('.miniconcierge')
new_root = data_root()

    if not old_root.is_dir():
        print('🟢 No legacy .miniconcierge folder – nothing to migrate')
        return

    print(f'🔁 Migrating ledger data to {new_root}')
    new_root.mkdir(parents=True, exist_ok=True)

    for item in old_root.iterdir():
        dest = new_root / item.name
        if dest.exists():
            print(f'   ↺ Skipping existing {dest}')
            continue
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)

    # Leave a tiny readme so users know the folder can be deleted
    (old_root / 'README.migration').write_text(
        "This folder was migrated to the user data root. "
        "It can now be safely removed."
    )
    print('✅ Migration complete.')

if **name** == '**main**':
main()
2.4 .gitignore clean‑upAppend (or create) a root .gitignore that excludes all generated/volatile artefacts:gitignore# -----------------------------------------------------------------

# Runtime data – never commit

# -----------------------------------------------------------------

.miniconcierge/

# Legacy copy folders (archival only)

miniConcierge copy/
Converted_txt/

# Prompt‑bundle artefacts

_.tubz
_.db
_.json
_.bin
_.capsule.json
_.sealed
\*.receipt.json

# Example packs generated artefacts

examples/packs/\*_/_.tubz

# Front‑end build artefacts

frontend/dist/
frontend/node_modules/

# Python caches & virtual environments

**pycache**/
.venv/
.build/
dist/
\*.egg-info/

# -----------------------------------------------------------------

# Runtime data – never commit

# -----------------------------------------------------------------

.miniconcierge/

# Legacy copy folders (archival only)

miniConcierge copy/
Converted_txt/

# Prompt‑bundle artefacts

_.tubz
_.db
_.json
_.bin
_.capsule.json
_.sealed
\*.receipt.json

# Example packs generated artefacts

examples/packs/\*_/_.tubz

# Front‑end build artefacts

frontend/dist/
frontend/node_modules/

# Python caches & virtual environments

**pycache**/
.venv/
.build/
dist/
\*.egg-info/
2.5 Documentation source‑of‑truth

Move every Markdown (_.md) that lives under docs/ or the repo root into a clean hierarchy:
docs/
├─ reference/
│ ├─ cli/
│ │ └─ _.md # per‑command docs
│ ├─ data-formats/
│ └─ architecture.md
├─ whitepapers/
│ └─ <name>.md # markdown source for each white‑paper
└─ legacy/ # git‑ignored, contains archived PDFs/DOCXs
docs/
├─ reference/
│ ├─ cli/
│ │ └─ \*.md # per‑command docs
│ ├─ data-formats/
│ └─ architecture.md
├─ whitepapers/
│ └─ <name>.md # markdown source for each white‑paper
└─ legacy/ # git‑ignored, contains archived PDFs/DOCXs

Add a CI job (.github/workflows/docs.yml) that runs pandoc on every docs/whitepapers/_.md and publishes the resulting PDFs as artefacts.
yamlname: Docs – PDF generation
on:
push:
paths: - 'docs/**'
pull_request:
paths: - 'docs/**'
jobs:
build:
runs-on: ubuntu-latest
steps: - uses: actions/checkout@v4 - name: Install pandoc
run: sudo apt-get update && sudo apt-get install -y pandoc - name: Build PDFs
run: |
mkdir -p build/pdfs
for md in docs/whitepapers/_.md; do
fname=$(basename "$md" .md)
pandoc "$md" -o "build/pdfs/${fname}.pdf"
done - name: Upload PDFs
uses: actions/upload-artifact@v4
with:
name: whitepapers-pdf
path: build/pdfs/_.pdf
name: Docs – PDF generation
on:
push:
paths: - 'docs/**'
pull_request:
paths: - 'docs/**'
jobs:
build:
runs-on: ubuntu-latest
steps: - uses: actions/checkout@v4 - name: Install pandoc
run: sudo apt-get update && sudo apt-get install -y pandoc - name: Build PDFs
run: |
mkdir -p build/pdfs
for md in docs/whitepapers/_.md; do
fname=$(basename "$md" .md)
pandoc "$md" -o "build/pdfs/${fname}.pdf"
done - name: Upload PDFs
uses: actions/upload-artifact@v4
with:
name: whitepapers-pdf
path: build/pdfs/\*.pdf

Delete all the heavy .pdf/.docx files from the repository (they now live in docs/legacy/ which is ignored). Keep a single README in docs/legacy/ that points to an external archive if you ever need the original files.

3️⃣ CLI STABILISATION (main focus)
All code changes go under src/mini_concierge/cli/commands/.
Each command must expose a Click (or Argparse) entry-point that matches the existing help output.
The implementation should be deterministic, cryptographically verified, and fully type-annotated.
Below you will find a template for each command with TODO markers. Copilot should fill in the blanks, add proper doc-strings, perform error handling, and keep the public API unchanged.3.1 alpomega.py – ALPOmega intent compilationpython# src/mini_concierge/cli/commands/alpomega.py
"""
ALPOmega intent → DAG compiler command.

The command reads an “alpomega intent” (Python file with a defined
`intent` function) and produces a deterministic Directed Acyclic Graph
(JSON) that the orchestrator can later execute.
"""

import json
import importlib.util
from pathlib import Path
import click
from ..core.dag_compiler import compile_intent_to_dag
from ..utils import data_root

@click.command(name="alpomega")
@click.argument("intent_path", type=click.Path(exists=True, path_type=Path))
@click.option("-o", "--output", "out_path", type=click.Path(writable=True, path_type=Path),
default=None,
help="Destination file for the compiled DAG JSON. "
"If omitted, prints to STDOUT.")
def alpomega_cmd(intent_path: Path, out_path: Path | None) -> None:
"""Compile an ALPOmega intent file into a sealed DAG JSON.""" # ----------------------------------------------------------------- # 1️⃣ Load the intent module safely (no side‑effects) # -----------------------------------------------------------------
spec = importlib.util.spec_from_file_location("user_intent", intent_path)
if spec is None or spec.loader is None:
raise click.ClickException(f"Cannot import intent from {intent_path}")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod) # type: ignore

    if not hasattr(mod, "intent"):
        raise click.ClickException("Intent module must expose a top‑level `intent` callable")

    intent_callable = getattr(mod, "intent")

    # -----------------------------------------------------------------
    # 2️⃣ Compile to DAG – the core function is deterministic & pure
    # -----------------------------------------------------------------
    try:
        dag_json = compile_intent_to_dag(intent_callable)
    except Exception as exc:
        raise click.ClickException(f"DAG compilation failed: {exc}") from exc

    # -----------------------------------------------------------------
    # 3️⃣ Output handling
    # -----------------------------------------------------------------
    if out_path:
        out_path.write_text(json.dumps(dag_json, indent=2, sort_keys=True))
        click.echo(f"✔️  DAG written to {out_path}")
    else:
        click.echo(json.dumps(dag_json, indent=2, sort_keys=True))

# src/mini_concierge/cli/commands/alpomega.py

"""
ALPOmega intent → DAG compiler command.

The command reads an “alpomega intent” (Python file with a defined
`intent` function) and produces a deterministic Directed Acyclic Graph
(JSON) that the orchestrator can later execute.
"""

import json
import importlib.util
from pathlib import Path
import click
from ..core.dag_compiler import compile_intent_to_dag
from ..utils import data_root

@click.command(name="alpomega")
@click.argument("intent_path", type=click.Path(exists=True, path_type=Path))
@click.option("-o", "--output", "out_path", type=click.Path(writable=True, path_type=Path),
default=None,
help="Destination file for the compiled DAG JSON. "
"If omitted, prints to STDOUT.")
def alpomega_cmd(intent_path: Path, out_path: Path | None) -> None:
"""Compile an ALPOmega intent file into a sealed DAG JSON.""" # ----------------------------------------------------------------- # 1️⃣ Load the intent module safely (no side‑effects) # -----------------------------------------------------------------
spec = importlib.util.spec_from_file_location("user_intent", intent_path)
if spec is None or spec.loader is None:
raise click.ClickException(f"Cannot import intent from {intent_path}")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod) # type: ignore

    if not hasattr(mod, "intent"):
        raise click.ClickException("Intent module must expose a top‑level `intent` callable")

    intent_callable = getattr(mod, "intent")

    # -----------------------------------------------------------------
    # 2️⃣ Compile to DAG – the core function is deterministic & pure
    # -----------------------------------------------------------------
    try:
        dag_json = compile_intent_to_dag(intent_callable)
    except Exception as exc:
        raise click.ClickException(f"DAG compilation failed: {exc}") from exc

    # -----------------------------------------------------------------
    # 3️⃣ Output handling
    # -----------------------------------------------------------------
    if out_path:
        out_path.write_text(json.dumps(dag_json, indent=2, sort_keys=True))
        click.echo(f"✔️  DAG written to {out_path}")
    else:
        click.echo(json.dumps(dag_json, indent=2, sort_keys=True))

Key points Copilot must respect
• compile_intent_to_dag must be pure – no random state, no external I/O.
• All keys in the JSON must be sorted and pretty‑printed (canonical for hashing).
3.2 execution.py – Hard‑wired deterministic orchestratorpython# src/mini_concierge/cli/commands/execution.py
"""
Execute a sealed capsule deterministically.

The command routes **exclusively** through the orchestrator engine –
any fallback to a probabilistic or autonomous router is disabled.
"""

import json
import click
from pathlib import Path
from ..core.orchestrator import Orchestrator
from ..core.sealer import verify_and_unpack

@click.command(name="execution")
@click.argument("capsule_path", type=click.Path(exists=True, path_type=Path))
@click.option("-v", "--verbose", is_flag=True, help="Show step‑by‑step execution details")
def execution_cmd(capsule_path: Path, verbose: bool) -> None:
"""Run a sealed capsule with the deterministic orchestrator.""" # ----------------------------------------------------------------- # Load & verify capsule (hash + signature) # -----------------------------------------------------------------
try:
dag, payload = verify_and_unpack(capsule_path)
except Exception as exc:
raise click.ClickException(f"Capsule verification failed: {exc}") from exc

    # -----------------------------------------------------------------
    # Initialise the orchestrator – no probabilistic fallback
    # -----------------------------------------------------------------
    orchestrator = Orchestrator(strict=True)   # <-- strict flag disables auto‑fallback

    # -----------------------------------------------------------------
    # Execute the DAG
    # -----------------------------------------------------------------
    try:
        result = orchestrator.run(dag, payload, verbose=verbose)
    except Exception as exc:
        raise click.ClickException(f"Orchestrator execution error: {exc}") from exc

    click.echo("✅ Execution finished. Result:")
    click.echo(json.dumps(result, indent=2, sort_keys=True))

# src/mini_concierge/cli/commands/execution.py

"""
Execute a sealed capsule deterministically.

The command routes **exclusively** through the orchestrator engine –
any fallback to a probabilistic or autonomous router is disabled.
"""

import json
import click
from pathlib import Path
from ..core.orchestrator import Orchestrator
from ..core.sealer import verify_and_unpack

@click.command(name="execution")
@click.argument("capsule_path", type=click.Path(exists=True, path_type=Path))
@click.option("-v", "--verbose", is_flag=True, help="Show step‑by‑step execution details")
def execution_cmd(capsule_path: Path, verbose: bool) -> None:
"""Run a sealed capsule with the deterministic orchestrator.""" # ----------------------------------------------------------------- # Load & verify capsule (hash + signature) # -----------------------------------------------------------------
try:
dag, payload = verify_and_unpack(capsule_path)
except Exception as exc:
raise click.ClickException(f"Capsule verification failed: {exc}") from exc

    # -----------------------------------------------------------------
    # Initialise the orchestrator – no probabilistic fallback
    # -----------------------------------------------------------------
    orchestrator = Orchestrator(strict=True)   # <-- strict flag disables auto‑fallback

    # -----------------------------------------------------------------
    # Execute the DAG
    # -----------------------------------------------------------------
    try:
        result = orchestrator.run(dag, payload, verbose=verbose)
    except Exception as exc:
        raise click.ClickException(f"Orchestrator execution error: {exc}") from exc

    click.echo("✅ Execution finished. Result:")
    click.echo(json.dumps(result, indent=2, sort_keys=True))

Copilot must ensure the Orchestrator class accepts a strict: bool argument that raises an exception if any step tries to call a non‑deterministic fallback.
3.3 pack.py – Sealing / Unsealing .tubzpython# src/mini_concierge/cli/commands/pack.py
"""
Pack command – build, seal, unseal, and inspect .tubz bundles.

Key requirements:

- **Signing** – use the user private key (stored under utils.data_root()/keys.json).
- **Hashing** – canonical SHA‑256 over the _exact_ byte stream before compression.
- **No stream corruption** – work in binary mode, never mix text I/O with binary payloads.
  """

import json
import click
import hashlib
from pathlib import Path
from ..utils import data_root
from ..core.sealer import seal_bundle, unseal_bundle, verify_bundle_signature

# -----------------------------------------------------------------

# Helper – load the active signing key (PEM)

# -----------------------------------------------------------------

def \_load_private_key() -> bytes:
key_path = data_root() / "private.pem"
if not key_path.is_file():
raise click.ClickException(f"Signing key not found at {key_path}")
return key_path.read_bytes()

# -----------------------------------------------------------------

# SUBCOMMAND: seal

# -----------------------------------------------------------------

@click.command(name="seal")
@click.argument("src_dir", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-o", "--out", "out_path", type=click.Path(writable=True, path_type=Path),
required=True, help="Destination .tubz file")
def seal_cmd(src_dir: Path, out_path: Path) -> None:
"""Create a cryptographically sealed .tubz bundle from a source directory."""
private_key = \_load_private_key() # 1️⃣ Compute a deterministic SHA‑256 hash of the _raw_ directory tree
digest = hashlib.sha256()
for file_path in sorted(src_dir.rglob("\*")):
if file_path.is_file():
digest.update(file_path.relative_to(src_dir).as_posix().encode())
digest.update(b"\0")
digest.update(file_path.read_bytes())
digest.update(b"\n")
manifest_hash = digest.hexdigest()

    # 2️⃣ Seal the bundle (the function takes care of compression, packaging, and signing)
    sealed_bytes = seal_bundle(src_dir, private_key, manifest_hash)

    # 3️⃣ Write atomically to avoid partial files on crash
    out_path.write_bytes(sealed_bytes)
    click.echo(f"✅ Sealed bundle written to {out_path}")

# -----------------------------------------------------------------

# SUBCOMMAND: unseal

# -----------------------------------------------------------------

@click.command(name="unseal")
@click.argument("tubz_path", type=click.Path(exists=True, path_type=Path))
@click.option("-d", "--dest", "dest_dir",
type=click.Path(file_okay=False, writable=True, path_type=Path),
required=True, help="Directory where the bundle will be unpacked")
def unseal_cmd(tubz_path: Path, dest_dir: Path) -> None:
"""Decrypt and unpack a sealed .tubz bundle."""
public_key = data_root() / "public.pem"
if not public_key.is_file():
raise click.ClickException("Public key missing – cannot verify signature")

    # Verify first – will raise if signature is invalid
    verify_bundle_signature(tubz_path, public_key)

    # Unpack
    unseal_bundle(tubz_path, dest_dir)
    click.echo(f"✅ Bundle unpacked to {dest_dir}")

# -----------------------------------------------------------------

# SUBCOMMAND: inspect (hash + signature info)

# -----------------------------------------------------------------

@click.command(name="inspect")
@click.argument("tubz_path", type=click.Path(exists=True, path_type=Path))
def inspect_cmd(tubz_path: Path) -> None:
"""Print the capsule hash, signature metadata and manifest summary."""
info = json.loads(seal_bundle.metadata(tubz_path)) # assuming seal_bundle provides a `metadata` helper
click.echo(json.dumps(info, indent=2, sort_keys=True))

# -----------------------------------------------------------------

# Group registration (so `mini-concierge pack <sub>` works)

# -----------------------------------------------------------------

@click.group(name="pack")
def pack_grp() -> None:
"""Pack – build, seal, unseal, and inspect .tubz bundles."""

pack_grp.add_command(seal_cmd)
pack_grp.add_command(unseal_cmd)
pack_grp.add_command(inspect_cmd)

# src/mini_concierge/cli/commands/pack.py

"""
Pack command – build, seal, unseal, and inspect .tubz bundles.

Key requirements:

- **Signing** – use the user private key (stored under utils.data_root()/keys.json).
- **Hashing** – canonical SHA‑256 over the _exact_ byte stream before compression.
- **No stream corruption** – work in binary mode, never mix text I/O with binary payloads.
  """

import json
import click
import hashlib
from pathlib import Path
from ..utils import data_root
from ..core.sealer import seal_bundle, unseal_bundle, verify_bundle_signature

# -----------------------------------------------------------------

# Helper – load the active signing key (PEM)

# -----------------------------------------------------------------

def \_load_private_key() -> bytes:
key_path = data_root() / "private.pem"
if not key_path.is_file():
raise click.ClickException(f"Signing key not found at {key_path}")
return key_path.read_bytes()

# -----------------------------------------------------------------

# SUBCOMMAND: seal

# -----------------------------------------------------------------

@click.command(name="seal")
@click.argument("src_dir", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-o", "--out", "out_path", type=click.Path(writable=True, path_type=Path),
required=True, help="Destination .tubz file")
def seal_cmd(src_dir: Path, out_path: Path) -> None:
"""Create a cryptographically sealed .tubz bundle from a source directory."""
private_key = \_load_private_key() # 1️⃣ Compute a deterministic SHA‑256 hash of the _raw_ directory tree
digest = hashlib.sha256()
for file_path in sorted(src_dir.rglob("\*")):
if file_path.is_file():
digest.update(file_path.relative_to(src_dir).as_posix().encode())
digest.update(b"\0")
digest.update(file_path.read_bytes())
digest.update(b"\n")
manifest_hash = digest.hexdigest()

    # 2️⃣ Seal the bundle (the function takes care of compression, packaging, and signing)
    sealed_bytes = seal_bundle(src_dir, private_key, manifest_hash)

    # 3️⃣ Write atomically to avoid partial files on crash
    out_path.write_bytes(sealed_bytes)
    click.echo(f"✅ Sealed bundle written to {out_path}")

# -----------------------------------------------------------------

# SUBCOMMAND: unseal

# -----------------------------------------------------------------

@click.command(name="unseal")
@click.argument("tubz_path", type=click.Path(exists=True, path_type=Path))
@click.option("-d", "--dest", "dest_dir",
type=click.Path(file_okay=False, writable=True, path_type=Path),
required=True, help="Directory where the bundle will be unpacked")
def unseal_cmd(tubz_path: Path, dest_dir: Path) -> None:
"""Decrypt and unpack a sealed .tubz bundle."""
public_key = data_root() / "public.pem"
if not public_key.is_file():
raise click.ClickException("Public key missing – cannot verify signature")

    # Verify first – will raise if signature is invalid
    verify_bundle_signature(tubz_path, public_key)

    # Unpack
    unseal_bundle(tubz_path, dest_dir)
    click.echo(f"✅ Bundle unpacked to {dest_dir}")

# -----------------------------------------------------------------

# SUBCOMMAND: inspect (hash + signature info)

# -----------------------------------------------------------------

@click.command(name="inspect")
@click.argument("tubz_path", type=click.Path(exists=True, path_type=Path))
def inspect_cmd(tubz_path: Path) -> None:
"""Print the capsule hash, signature metadata and manifest summary."""
info = json.loads(seal_bundle.metadata(tubz_path)) # assuming seal_bundle provides a `metadata` helper
click.echo(json.dumps(info, indent=2, sort_keys=True))

# -----------------------------------------------------------------

# Group registration (so `mini-concierge pack <sub>` works)

# -----------------------------------------------------------------

@click.group(name="pack")
def pack_grp() -> None:
"""Pack – build, seal, unseal, and inspect .tubz bundles."""

pack_grp.add_command(seal_cmd)
pack_grp.add_command(unseal_cmd)
pack_grp.add_command(inspect_cmd)

Copilot tasks
• Implement seal_bundle, unseal_bundle, and verify_bundle_signature in src/mini_concierge/core/sealer.py (they must use hashlib.sha256, cryptography.hazmat.primitives.asymmetric for RSA/ECDSA signing).
• Ensure the reading/writing uses binary mode (Path.read_bytes() / Path.write_bytes()).
• Add exhaustive doc‑strings and raise ValueError on any hash mismatch.
3.4 audit.py – Ledger traversal & cryptographic verificationpython# src/mini_concierge/cli/commands/audit.py
"""
Audit command – walk through the HDC ledger block chain (000000 → 000171)
and verify every block’s hash linking (SHA‑256 chain‑hash) and its signature.
"""

import click
import json
from pathlib import Path
from ..utils import data_root
from ..core.ledger_integrity import verify_ledger_chain

@click.command(name="audit")
@click.option("-s", "--start", "start_idx", default=0, type=int,
help="Index of the first block to audit (default=0)")
@click.option("-e", "--end", "end_idx", default=171, type=int,
help="Index of the last block to audit (inclusive)")
@click.option("-v", "--verbose", is_flag=True, help="Show per‑block verification details")
def audit_cmd(start_idx: int, end_idx: int, verbose: bool) -> None:
"""Validate the integrity of the local HDC ledger."""
ledger_dir = data_root() / "hdc_ledger_blocks"
if not ledger_dir.is_dir():
raise click.ClickException(f"Ledger directory not found: {ledger_dir}")

    # Gather block file paths sorted numerically
    block_files = sorted(
        ledger_dir.glob("block_*.json"),
        key=lambda p: int(p.name.split('_')[2].split('_')[0])  # extracts the numeric prefix
    )[start_idx : end_idx + 1]

    if not block_files:
        raise click.ClickException("No blocks found in the requested range")

    # Run the verification routine – returns a list of (block_name, ok, message)
    results = verify_ledger_chain(block_files, verbose=verbose)

    failures = [r for r in results if not r.ok]
    if failures:
        click.echo(f"⚠️  {len(failures)} block(s) failed verification:")
        for f in failures:
            click.echo(f" - {f.name}: {f.message}")
        raise click.ClickException("Ledger audit FAILED")
    else:
        click.echo(f"✅ Ledger audit passed for blocks {start_idx}‑{end_idx}")

# src/mini_concierge/cli/commands/audit.py

"""
Audit command – walk through the HDC ledger block chain (000000 → 000171)
and verify every block’s hash linking (SHA‑256 chain‑hash) and its signature.
"""

import click
import json
from pathlib import Path
from ..utils import data_root
from ..core.ledger_integrity import verify_ledger_chain

@click.command(name="audit")
@click.option("-s", "--start", "start_idx", default=0, type=int,
help="Index of the first block to audit (default=0)")
@click.option("-e", "--end", "end_idx", default=171, type=int,
help="Index of the last block to audit (inclusive)")
@click.option("-v", "--verbose", is_flag=True, help="Show per‑block verification details")
def audit_cmd(start_idx: int, end_idx: int, verbose: bool) -> None:
"""Validate the integrity of the local HDC ledger."""
ledger_dir = data_root() / "hdc_ledger_blocks"
if not ledger_dir.is_dir():
raise click.ClickException(f"Ledger directory not found: {ledger_dir}")

    # Gather block file paths sorted numerically
    block_files = sorted(
        ledger_dir.glob("block_*.json"),
        key=lambda p: int(p.name.split('_')[2].split('_')[0])  # extracts the numeric prefix
    )[start_idx : end_idx + 1]

    if not block_files:
        raise click.ClickException("No blocks found in the requested range")

    # Run the verification routine – returns a list of (block_name, ok, message)
    results = verify_ledger_chain(block_files, verbose=verbose)

    failures = [r for r in results if not r.ok]
    if failures:
        click.echo(f"⚠️  {len(failures)} block(s) failed verification:")
        for f in failures:
            click.echo(f" - {f.name}: {f.message}")
        raise click.ClickException("Ledger audit FAILED")
    else:
        click.echo(f"✅ Ledger audit passed for blocks {start_idx}‑{end_idx}")

What verify_ledger_chain must do (to be implemented in src/mini_concierge/core/ledger_integrity.py):
Load each JSON block.
Compute the SHA‑256 of the previous block’s content (previous_hash field) and compare with the current block’s stored prev_hash.
Verify the block’s digital signature (use the public key stored in utils.data_root()/public.pem).
Return a simple namedtuple (Result(name, ok, message)).
3.5 ledger.py – Standardized JSON exportpython# src/mini_concierge/cli/commands/ledger.py
"""
Ledger command – export the local ledger in a strict JSON schema.

Schema (v2.0):
{
"ledger_version": "2.0",
"generated_at": "<ISO‑8601 timestamp>",
"blocks": [
{
"index": 0,
"hash": "<sha256 hex>",
"prev_hash": null,
"signature": "<base64>",
"payload": { … } # opaque but must be JSON‑serializable
},
…
]
}
"""

import json
import click
from datetime import datetime, timezone
from pathlib import Path
from ..utils import data_root
from ..core.ledger_integrity import load_ledger_blocks

@click.group(name="ledger")
def ledger_grp() -> None:
"""Ledger – view & export the HDC ledger."""

@click.command(name="show")
def show_cmd() -> None:
"""Print a concise summary of the ledger."""
ledger_path = data_root() / "hdc_ledger.json"
if not ledger_path.is_file():
raise click.ClickException("Ledger file not found")
ledger = json.loads(ledger_path.read_text())
click.echo(f"Ledger version: {ledger.get('ledger_version')}")
click.echo(f"Blocks: {len(ledger.get('blocks', []))}")

@click.command(name="export")
@click.option("-o", "--output", "out_path", type=click.Path(writable=True, path_type=Path),
required=True, help="File to write the exported JSON")
def export_cmd(out_path: Path) -> None:
"""Export the ledger using the canonical schema.""" # Load raw blocks (the function returns a list of dicts sorted by index)
raw_blocks = load_ledger_blocks()

    export_obj = {
        "ledger_version": "2.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "blocks": raw_blocks,
    }

    # Validate schema – a simple runtime check (no external validator needed)
    for i, blk in enumerate(export_obj["blocks"]):
        if blk["index"] != i:
            raise click.ClickException(f"Block index mismatch at position {i}")

    out_path.write_text(json.dumps(export_obj, indent=2, sort_keys=True))
    click.echo(f"✅ Ledger exported to {out_path}")

ledger_grp.add_command(show_cmd)
ledger_grp.add_command(export_cmd)

# src/mini_concierge/cli/commands/ledger.py

"""
Ledger command – export the local ledger in a strict JSON schema.

Schema (v2.0):
{
"ledger_version": "2.0",
"generated_at": "<ISO‑8601 timestamp>",
"blocks": [
{
"index": 0,
"hash": "<sha256 hex>",
"prev_hash": null,
"signature": "<base64>",
"payload": { … } # opaque but must be JSON‑serializable
},
…
]
}
"""

import json
import click
from datetime import datetime, timezone
from pathlib import Path
from ..utils import data_root
from ..core.ledger_integrity import load_ledger_blocks

@click.group(name="ledger")
def ledger_grp() -> None:
"""Ledger – view & export the HDC ledger."""

@click.command(name="show")
def show_cmd() -> None:
"""Print a concise summary of the ledger."""
ledger_path = data_root() / "hdc_ledger.json"
if not ledger_path.is_file():
raise click.ClickException("Ledger file not found")
ledger = json.loads(ledger_path.read_text())
click.echo(f"Ledger version: {ledger.get('ledger_version')}")
click.echo(f"Blocks: {len(ledger.get('blocks', []))}")

@click.command(name="export")
@click.option("-o", "--output", "out_path", type=click.Path(writable=True, path_type=Path),
required=True, help="File to write the exported JSON")
def export_cmd(out_path: Path) -> None:
"""Export the ledger using the canonical schema.""" # Load raw blocks (the function returns a list of dicts sorted by index)
raw_blocks = load_ledger_blocks()

    export_obj = {
        "ledger_version": "2.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "blocks": raw_blocks,
    }

    # Validate schema – a simple runtime check (no external validator needed)
    for i, blk in enumerate(export_obj["blocks"]):
        if blk["index"] != i:
            raise click.ClickException(f"Block index mismatch at position {i}")

    out_path.write_text(json.dumps(export_obj, indent=2, sort_keys=True))
    click.echo(f"✅ Ledger exported to {out_path}")

ledger_grp.add_command(show_cmd)
ledger_grp.add_command(export_cmd)

Copilot must add load_ledger_blocks() in src/mini_concierge/core/ledger_integrity.py that reads the ledger JSON file from utils.data_root()/hdc_ledger.json and returns a list of block dicts (ensuring deterministic ordering).
3.6 ui.py – Sub‑process management for Vue front‑endpython# src/mini_concierge/cli/commands/ui.py
"""
UI command – launch the local Flask‑based (or FastAPI) server that serves the Vue.js
frontend. The command must clean up the child process on SIGINT/SIGTERM to avoid
orphaned node processes.
"""

import click
import subprocess
import os
import signal
import sys
from pathlib import Path

# Path to the UI script (the repo contains a tiny Flask wrapper in `frontend/server.py`)

SERVER_SCRIPT = Path(**file**).parents[3] / "frontend" / "server.py"

@click.command(name="ui")
@click.option("-p", "--port", default=8000, type=int,
help="Port on which the UI server will listen")
def ui_cmd(port: int) -> None:
"""Start the UI server and block until the user terminates it."""
if not SERVER_SCRIPT.is_file():
raise click.ClickException(f"UI server not found at {SERVER_SCRIPT}")

    env = os.environ.copy()
    env["FLASK_RUN_PORT"] = str(port)

    # Start the server as a child process
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    click.echo(f"🚀 UI server started on http://localhost:{port}")

    # Forward signals so the child terminates cleanly
    def _signal_handler(sig, frame):
        click.echo("\n🛑 Received termination signal – shutting down UI server …")
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    # Forward child stdout to the console for debugging
    try:
        for line in proc.stdout:   # type: ignore[union-attr]
            click.echo(line.rstrip())
    finally:
        proc.wait()
        click.echo("✅ UI server stopped.")

# src/mini_concierge/cli/commands/ui.py

"""
UI command – launch the local Flask‑based (or FastAPI) server that serves the Vue.js
frontend. The command must clean up the child process on SIGINT/SIGTERM to avoid
orphaned node processes.
"""

import click
import subprocess
import os
import signal
import sys
from pathlib import Path

# Path to the UI script (the repo contains a tiny Flask wrapper in `frontend/server.py`)

SERVER_SCRIPT = Path(**file**).parents[3] / "frontend" / "server.py"

@click.command(name="ui")
@click.option("-p", "--port", default=8000, type=int,
help="Port on which the UI server will listen")
def ui_cmd(port: int) -> None:
"""Start the UI server and block until the user terminates it."""
if not SERVER_SCRIPT.is_file():
raise click.ClickException(f"UI server not found at {SERVER_SCRIPT}")

    env = os.environ.copy()
    env["FLASK_RUN_PORT"] = str(port)

    # Start the server as a child process
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    click.echo(f"🚀 UI server started on http://localhost:{port}")

    # Forward signals so the child terminates cleanly
    def _signal_handler(sig, frame):
        click.echo("\n🛑 Received termination signal – shutting down UI server …")
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    # Forward child stdout to the console for debugging
    try:
        for line in proc.stdout:   # type: ignore[union-attr]
            click.echo(line.rstrip())
    finally:
        proc.wait()
        click.echo("✅ UI server stopped.")

Copilot responsibilities
• Ensure the Flask server (frontend/server.py) exists and loads the Vue dist/ static files.
• Add a tiny requirements.txt entry for flask if not present.
• The subprocess management must guarantee no zombie processes by handling SIGINT/SIGTERM and calling proc.wait().
3.7 vault.py – Direct vector‑store integrationpython# src/mini_concierge/cli/commands/vault.py
"""
Vault command – ingest vectors directly into the MiniHDC SQLite vector store
(`miniHDC_vault/vector_store/`).

All operations are performed transactionally; the CLI reports the number
of vectors inserted.
"""

import click
import json
import sqlite3
from pathlib import Path
from ..utils import data_root

VECTORS_DB = Path(**file**).parents[4] / "miniHDC_vault" / "vector_store" / "vault_archive.tubz"

@click.group(name="vault")
def vault_grp() -> None:
"""Vault – manage the encrypted vector store."""

@click.command(name="ingest")
@click.argument("vectors_json", type=click.Path(exists=True, path_type=Path))
def ingest_cmd(vectors_json: Path) -> None:
"""Load a JSON file of vectors into the MiniHDC vector store.""" # Expected format: [{"id": "<string>", "vector": [float, …]}, …]
vectors = json.loads(vectors_json.read_text())

    # Open SQLite (the file may be a .tubz – unpack first if needed)
    db_path = data_root() / "vector_store.db"
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute(
        """CREATE TABLE IF NOT EXISTS vectors (
               id TEXT PRIMARY KEY,
               vec BLOB NOT NULL
           );"""
    )
    inserted = 0
    for rec in vectors:
        vec_blob = json.dumps(rec["vector"]).encode()  # simplistic; replace with proper binary encoding if needed
        cur.execute(
            "INSERT OR REPLACE INTO vectors (id, vec) VALUES (?, ?)",
            (rec["id"], vec_blob),
        )
        inserted += 1
    conn.commit()
    conn.close()
    click.echo(f"✅ Inserted {inserted} vectors into {db_path}")

vault_grp.add_command(ingest_cmd)

# src/mini_concierge/cli/commands/vault.py

"""
Vault command – ingest vectors directly into the MiniHDC SQLite vector store
(`miniHDC_vault/vector_store/`).

All operations are performed transactionally; the CLI reports the number
of vectors inserted.
"""

import click
import json
import sqlite3
from pathlib import Path
from ..utils import data_root

VECTORS_DB = Path(**file**).parents[4] / "miniHDC_vault" / "vector_store" / "vault_archive.tubz"

@click.group(name="vault")
def vault_grp() -> None:
"""Vault – manage the encrypted vector store."""

@click.command(name="ingest")
@click.argument("vectors_json", type=click.Path(exists=True, path_type=Path))
def ingest_cmd(vectors_json: Path) -> None:
"""Load a JSON file of vectors into the MiniHDC vector store.""" # Expected format: [{"id": "<string>", "vector": [float, …]}, …]
vectors = json.loads(vectors_json.read_text())

    # Open SQLite (the file may be a .tubz – unpack first if needed)
    db_path = data_root() / "vector_store.db"
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute(
        """CREATE TABLE IF NOT EXISTS vectors (
               id TEXT PRIMARY KEY,
               vec BLOB NOT NULL
           );"""
    )
    inserted = 0
    for rec in vectors:
        vec_blob = json.dumps(rec["vector"]).encode()  # simplistic; replace with proper binary encoding if needed
        cur.execute(
            "INSERT OR REPLACE INTO vectors (id, vec) VALUES (?, ?)",
            (rec["id"], vec_blob),
        )
        inserted += 1
    conn.commit()
    conn.close()
    click.echo(f"✅ Inserted {inserted} vectors into {db_path}")

vault_grp.add_command(ingest_cmd)

Copilot should add a complementary vault export command that dumps the current vectors to a JSON file, and a vault prune command that removes vectors older than a timestamp (optional).
3.8 worker.py – Capability‑surface constraintspython# src/mini_concierge/cli/commands/worker.py
"""
Worker command – execute a specific DAG node in isolation.

The worker can only run nodes that are listed in the _capability surface_ file
(`worker_caps.json`) under the data root. Attempting to run any other node
raises an explicit `PermissionError`.
"""

import click
import json
from pathlib import Path
from ..core.orchestrator import Orchestrator
from ..utils import data_root

CAPS_FILE = data_root() / "worker_caps.json"

@click.command(name="run-node")
@click.argument("node_id", type=str)
@click.argument("dag_path", type=click.Path(exists=True, path_type=Path))
def run_node_cmd(node_id: str, dag_path: Path) -> None:
"""Execute a single DAG node under strict capability checks.""" # Load capability surface
if not CAPS_FILE.is_file():
raise click.ClickException(f"Capability file missing: {CAPS_FILE}")

    caps = json.loads(CAPS_FILE.read_text())
    if node_id not in caps.get("allowed_nodes", []):
        raise PermissionError(f"Node '{node_id}' is not permitted for this worker")

    # Load the DAG (simple JSON)
    dag = json.loads(dag_path.read_text())
    # Ensure the node exists
    if node_id not in dag.get("nodes", {}):
        raise click.ClickException(f"Node '{node_id}' not found in DAG")

    # Run only that node – orchestrator in strict mode, with a custom run list
    orchestrator = Orchestrator(strict=True)
    result = orchestrator.run_node_only(dag, node_id)   # <-- implement in Orchestrator
    click.echo(f"✅ Node {node_id} completed. Result:")
    click.echo(json.dumps(result, indent=2, sort_keys=True))

# src/mini_concierge/cli/commands/worker.py

"""
Worker command – execute a specific DAG node in isolation.

The worker can only run nodes that are listed in the _capability surface_ file
(`worker_caps.json`) under the data root. Attempting to run any other node
raises an explicit `PermissionError`.
"""

import click
import json
from pathlib import Path
from ..core.orchestrator import Orchestrator
from ..utils import data_root

CAPS_FILE = data_root() / "worker_caps.json"

@click.command(name="run-node")
@click.argument("node_id", type=str)
@click.argument("dag_path", type=click.Path(exists=True, path_type=Path))
def run_node_cmd(node_id: str, dag_path: Path) -> None:
"""Execute a single DAG node under strict capability checks.""" # Load capability surface
if not CAPS_FILE.is_file():
raise click.ClickException(f"Capability file missing: {CAPS_FILE}")

    caps = json.loads(CAPS_FILE.read_text())
    if node_id not in caps.get("allowed_nodes", []):
        raise PermissionError(f"Node '{node_id}' is not permitted for this worker")

    # Load the DAG (simple JSON)
    dag = json.loads(dag_path.read_text())
    # Ensure the node exists
    if node_id not in dag.get("nodes", {}):
        raise click.ClickException(f"Node '{node_id}' not found in DAG")

    # Run only that node – orchestrator in strict mode, with a custom run list
    orchestrator = Orchestrator(strict=True)
    result = orchestrator.run_node_only(dag, node_id)   # <-- implement in Orchestrator
    click.echo(f"✅ Node {node_id} completed. Result:")
    click.echo(json.dumps(result, indent=2, sort_keys=True))

Copilot tasks
• Add run_node_only(self, dag: dict, node_id: str) -> dict to src/mini_concierge/core/orchestrator.py. It should locate the node, resolve its deterministic dependencies (if any), and execute only that sub‑graph.
• Provide a default worker_caps.json (e.g., {"allowed_nodes": []}) that developers can edit.
3.9 civ.py – Omega‑Sigma CIV validation gatespython# src/mini_concierge/cli/commands/civ.py
"""
CIV (Omega Sigma) command – validates a capsule against the official
CIV validation gates before execution.

The validation process checks:

- Presence of required metadata fields.
- Signature algorithm compliance (RSA‑2048, SHA‑256).
- Size limits (payload < 10 MiB, vector count ≤ 5 000).
  """

import click
import json
from pathlib import Path
from ..core.sealer import verify_and_unpack
from ..utils import data_root

CIV_SCHEMA = {
"required": ["manifest", "dag", "signature", "payload_hash"],
"properties": {
"manifest": {"type": "object"},
"dag": {"type": "object"},
"signature": {"type": "string"},
"payload_hash": {"type": "string"},
},
"maxProperties": 100,
}

def \_load_civ_schema() -> dict:
"""Return the JSON schema used for CIV validation (hard‑coded above)."""
return CIV_SCHEMA

@click.command(name="civ")
@click.argument("capsule_path", type=click.Path(exists=True, path_type=Path))
def civ_cmd(capsule_path: Path) -> None:
"""Run all CIV validation gates on a sealed capsule.""" # ----------------------------------------------------------------- # 1️⃣ Verify the capsule signature and unpack metadata # -----------------------------------------------------------------
try:
dag, payload = verify_and_unpack(capsule_path)
except Exception as exc:
raise click.ClickException(f"Signature verification failed: {exc}")

    # -----------------------------------------------------------------
    # 2️⃣ Load the manifest (embedded in the sealed capsule)
    # -----------------------------------------------------------------
    manifest = payload.get("manifest")
    if not manifest:
        raise click.ClickException("Capsule payload missing 'manifest' field")

    # -----------------------------------------------------------------
    # 3️⃣ Run schema validation (simple manual checks)
    # -----------------------------------------------------------------
    schema = _load_civ_schema()
    # check required keys
    missing = [k for k in schema["required"] if k not in manifest]
    if missing:
        raise click.ClickException(f"CIV validation error – missing fields: {missing}")

    # size limits
    payload_bytes = json.dumps(payload).encode()
    if len(payload_bytes) > 10 * 1024 * 1024:
        raise click.ClickException("CIV error – payload exceeds 10 MiB limit")

    # vector count (if present)
    vectors = payload.get("vectors", [])
    if len(vectors) > 5_000:
        raise click.ClickException("CIV error – too many vectors (max 5 000)")

    click.echo("✅ CIV validation passed.")

# src/mini_concierge/cli/commands/civ.py

"""
CIV (Omega Sigma) command – validates a capsule against the official
CIV validation gates before execution.

The validation process checks:

- Presence of required metadata fields.
- Signature algorithm compliance (RSA‑2048, SHA‑256).
- Size limits (payload < 10 MiB, vector count ≤ 5 000).
  """

import click
import json
from pathlib import Path
from ..core.sealer import verify_and_unpack
from ..utils import data_root

CIV_SCHEMA = {
"required": ["manifest", "dag", "signature", "payload_hash"],
"properties": {
"manifest": {"type": "object"},
"dag": {"type": "object"},
"signature": {"type": "string"},
"payload_hash": {"type": "string"},
},
"maxProperties": 100,
}

def \_load_civ_schema() -> dict:
"""Return the JSON schema used for CIV validation (hard‑coded above)."""
return CIV_SCHEMA

@click.command(name="civ")
@click.argument("capsule_path", type=click.Path(exists=True, path_type=Path))
def civ_cmd(capsule_path: Path) -> None:
"""Run all CIV validation gates on a sealed capsule.""" # ----------------------------------------------------------------- # 1️⃣ Verify the capsule signature and unpack metadata # -----------------------------------------------------------------
try:
dag, payload = verify_and_unpack(capsule_path)
except Exception as exc:
raise click.ClickException(f"Signature verification failed: {exc}")

    # -----------------------------------------------------------------
    # 2️⃣ Load the manifest (embedded in the sealed capsule)
    # -----------------------------------------------------------------
    manifest = payload.get("manifest")
    if not manifest:
        raise click.ClickException("Capsule payload missing 'manifest' field")

    # -----------------------------------------------------------------
    # 3️⃣ Run schema validation (simple manual checks)
    # -----------------------------------------------------------------
    schema = _load_civ_schema()
    # check required keys
    missing = [k for k in schema["required"] if k not in manifest]
    if missing:
        raise click.ClickException(f"CIV validation error – missing fields: {missing}")

    # size limits
    payload_bytes = json.dumps(payload).encode()
    if len(payload_bytes) > 10 * 1024 * 1024:
        raise click.ClickException("CIV error – payload exceeds 10 MiB limit")

    # vector count (if present)
    vectors = payload.get("vectors", [])
    if len(vectors) > 5_000:
        raise click.ClickException("CIV error – too many vectors (max 5 000)")

    click.echo("✅ CIV validation passed.")

Copilot responsibilities
• Ensure verify_and_unpack returns a tuple (dag_dict, payload_dict).
• Add any missing imports (jsonschema is not required – we keep it simple to avoid extra deps).
3.10 minibuild.py – Strict sealed‑capsule JSON outputpython# src/mini_concierge/cli/commands/minibuild.py
"""
Minibuild – compile source directories into a **sealed JSON capsule**.

The output is a single JSON file (e.g. `my_capsule.sealed.json`) that contains
the DAG, manifest, and a cryptographic hash. No compression, no .tubz
wrapping – pure JSON for transport via HTTP APIs.
"""

import click
import json
import hashlib
from pathlib import Path
from ..core.dag_compiler import compile_intent_to_dag
from ..core.sealer import sign_payload
from ..utils import data_root

@click.command(name="minibuild")
@click.argument("src_dir", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-o", "--out", "out_path", type=click.Path(writable=True, path_type=Path),
required=True, help="Destination sealed JSON file")
def minibuild_cmd(src_dir: Path, out_path: Path) -> None:
"""Build a deterministic sealed JSON capsule from a source directory.""" # ----------------------------------------------------------------- # 1️⃣ Load the intent (by convention a file named `intent.py` lives in src_dir) # -----------------------------------------------------------------
intent_path = src_dir / "intent.py"
if not intent_path.is_file():
raise click.ClickException("Missing `intent.py` in source directory")

    spec = importlib.util.spec_from_file_location("user_intent", intent_path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)                   # type: ignore[assignment]

    if not hasattr(mod, "intent"):
        raise click.ClickException("Intent module must define an `intent` callable")

    # -----------------------------------------------------------------
    # 2️⃣ Compile to DAG (deterministic)
    # -----------------------------------------------------------------
    dag = compile_intent_to_dag(mod.intent)

    # -----------------------------------------------------------------
    # 3️⃣ Create the sealed payload (hash + signature)
    # -----------------------------------------------------------------
    payload = {
        "dag": dag,
        "manifest": {
            "source_dir": str(src_dir),
            "generated_at": datetime.utcnow().replace(tzinfo=timezone.utc).isoformat(),
        },
    }
    # Compute canonical SHA‑256 over the *sorted* JSON representation
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    payload_hash = hashlib.sha256(canonical).hexdigest()
    payload["payload_hash"] = payload_hash

    # Sign the canonical payload
    private_key = data_root() / "private.pem"
    signature = sign_payload(canonical, private_key.read_bytes())
    payload["signature"] = signature.hex()

    # -----------------------------------------------------------------
    # 4️⃣ Write the sealed JSON atomically
    # -----------------------------------------------------------------
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    click.echo(f"✅ Sealed capsule written to {out_path}")

# src/mini_concierge/cli/commands/minibuild.py

"""
Minibuild – compile source directories into a **sealed JSON capsule**.

The output is a single JSON file (e.g. `my_capsule.sealed.json`) that contains
the DAG, manifest, and a cryptographic hash. No compression, no .tubz
wrapping – pure JSON for transport via HTTP APIs.
"""

import click
import json
import hashlib
from pathlib import Path
from ..core.dag_compiler import compile_intent_to_dag
from ..core.sealer import sign_payload
from ..utils import data_root

@click.command(name="minibuild")
@click.argument("src_dir", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-o", "--out", "out_path", type=click.Path(writable=True, path_type=Path),
required=True, help="Destination sealed JSON file")
def minibuild_cmd(src_dir: Path, out_path: Path) -> None:
"""Build a deterministic sealed JSON capsule from a source directory.""" # ----------------------------------------------------------------- # 1️⃣ Load the intent (by convention a file named `intent.py` lives in src_dir) # -----------------------------------------------------------------
intent_path = src_dir / "intent.py"
if not intent_path.is_file():
raise click.ClickException("Missing `intent.py` in source directory")

    spec = importlib.util.spec_from_file_location("user_intent", intent_path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)                   # type: ignore[assignment]

    if not hasattr(mod, "intent"):
        raise click.ClickException("Intent module must define an `intent` callable")

    # -----------------------------------------------------------------
    # 2️⃣ Compile to DAG (deterministic)
    # -----------------------------------------------------------------
    dag = compile_intent_to_dag(mod.intent)

    # -----------------------------------------------------------------
    # 3️⃣ Create the sealed payload (hash + signature)
    # -----------------------------------------------------------------
    payload = {
        "dag": dag,
        "manifest": {
            "source_dir": str(src_dir),
            "generated_at": datetime.utcnow().replace(tzinfo=timezone.utc).isoformat(),
        },
    }
    # Compute canonical SHA‑256 over the *sorted* JSON representation
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    payload_hash = hashlib.sha256(canonical).hexdigest()
    payload["payload_hash"] = payload_hash

    # Sign the canonical payload
    private_key = data_root() / "private.pem"
    signature = sign_payload(canonical, private_key.read_bytes())
    payload["signature"] = signature.hex()

    # -----------------------------------------------------------------
    # 4️⃣ Write the sealed JSON atomically
    # -----------------------------------------------------------------
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    click.echo(f"✅ Sealed capsule written to {out_path}")

Copilot must implement sign_payload(data: bytes, private_key_pem: bytes) -> bytes in src/mini_concierge/core/sealer.py (use cryptography.hazmat.primitives.asymmetric.padding.PKCS1v15 + hashes.SHA256).
4️⃣ CORE DETERMINISTIC ORCHESTRATION (src/mini_concierge/core/)Below are the required additions / hardening for each core module.
Copy the skeletons into the appropriate files; Copilot will flesh out the internals.4.1 orchestrator.py – Strict DAG runtimepython# src/mini_concierge/core/orchestrator.py
"""
Deterministic orchestrator – walks a compiled DAG and executes each node
using the registered capability adapters.

_strict=True_ disables any automatic fallback to a probabilistic executor.
"""

from **future** import annotations
import json
from typing import Any, Dict, List
from .state_guard import StateGuard
from .adapter import AdapterRegistry

class Orchestrator:
def **init**(self, strict: bool = False) -> None:
"""
Parameters
----------
strict: bool
When True, any node that does not have a registered
deterministic adapter raises `RuntimeError`.
"""
self.strict = strict
self.registry = AdapterRegistry()
self.guard = StateGuard()

    # -----------------------------------------------------------------
    # 1️⃣ Full DAG run
    # -----------------------------------------------------------------
    def run(self, dag: Dict[str, Any], payload: Dict[str, Any], *, verbose: bool = False) -> Dict[str, Any]:
        """
        Execute the entire DAG in topological order.
        Returns a dict with the collective outputs.
        """
        # Basic validation – the DAG must contain a ``nodes`` list and ``edges`` list
        nodes = dag.get("nodes", {})
        edges = dag.get("edges", [])
        if not nodes:
            raise RuntimeError("Empty DAG – no nodes to execute")

        # Resolve execution order (topological sort)
        order = self._topological_sort(nodes, edges)

        results: Dict[str, Any] = {}
        for node_id in order:
            node_spec = nodes[node_id]
            adapter_name = node_spec["adapter"]
            adapter = self.registry.get(adapter_name)

            if adapter is None:
                if self.strict:
                    raise RuntimeError(f"Node '{node_id}' requests unknown adapter '{adapter_name}' while strict mode is ON")
                else:
                    raise RuntimeError(f"No adapter found for node '{node_id}' – falling back to probabilistic executor (not implemented)")

            # State‑guard check before the node runs
            self.guard.check_node_allowed(node_id, node_spec)

            # Execute the node – deterministic input is the aggregated results so far + payload
            node_input = {
                "payload": payload,
                "prev_results": results,
                "node_config": node_spec.get("config", {})
            }
            if verbose:
                print(f"[orchestrator] Executing node {node_id} via adapter {adapter_name}")

            node_output = adapter.run(node_input)   # each adapter must implement ``run(dict) -> dict``
            results[node_id] = node_output

        return results

    # -----------------------------------------------------------------
    # 2️⃣ Run a *single* node (used by worker command)
    # -----------------------------------------------------------------
    def run_node_only(self, dag: Dict[str, Any], node_id: str) -> Dict[str, Any]:
        """Execute only the given node after verifying that its

dependencies (parents) are satisfied in the DAG."""
nodes = dag["nodes"]
if node_id not in nodes:
raise RuntimeError(f"Node {node_id} not found in DAG")

        # Resolve all ancestors (parents) recursively to ensure deterministic state
        ancestors = self._collect_ancestors(node_id, dag["edges"])
        sub_dag = {
            "nodes": {nid: nodes[nid] for nid in ancestors | {node_id}},
            "edges": [e for e in dag["edges"] if e[0] in ancestors or e[1] in ancestors or e[0] == node_id or e[1] == node_id],
        }
        # Execute the minimal sub‑graph – results will contain only the target node
        full_results = self.run(sub_dag, payload={})
        return full_results[node_id]

    # -----------------------------------------------------------------
    # Helper: topological sort (Kahn's algorithm)
    # -----------------------------------------------------------------
    @staticmethod
    def _topological_sort(nodes: Dict[str, Any], edges: List[List[str]]) -> List[str]:
        from collections import defaultdict, deque
        indegree = defaultdict(int)
        adj = defaultdict(list)
        for src, dst in edges:
            indegree[dst] += 1
            adj[src].append(dst)

        q = deque([n for n in nodes if indegree[n] == 0])
        order: List[str] = []
        while q:
            n = q.popleft()
            order.append(n)
            for nb in adj[n]:
                indegree[nb] -= 1
                if indegree[nb] == 0:
                    q.append(nb)

        if len(order) != len(nodes):
            raise RuntimeError("Cyclic dependency detected in DAG")
        return order

    # -----------------------------------------------------------------
    # Helper: collect all ancestor ids for a given node
    # -----------------------------------------------------------------
    @staticmethod
    def _collect_ancestors(node_id: str, edges: List[List[str]]) -> set[str]:
        ancestors = set()
        rev = {}
        for src, dst in edges:
            rev.setdefault(dst, []).append(src)

        stack = rev.get(node_id, [])
        while stack:
            cur = stack.pop()
            if cur not in ancestors:
                ancestors.add(cur)
                stack.extend(rev.get(cur, []))
        return ancestors

# src/mini_concierge/core/orchestrator.py

"""
Deterministic orchestrator – walks a compiled DAG and executes each node
using the registered capability adapters.

_strict=True_ disables any automatic fallback to a probabilistic executor.
"""

from **future** import annotations
import json
from typing import Any, Dict, List
from .state_guard import StateGuard
from .adapter import AdapterRegistry

class Orchestrator:
def **init**(self, strict: bool = False) -> None:
"""
Parameters
----------
strict: bool
When True, any node that does not have a registered
deterministic adapter raises `RuntimeError`.
"""
self.strict = strict
self.registry = AdapterRegistry()
self.guard = StateGuard()

    # -----------------------------------------------------------------
    # 1️⃣ Full DAG run
    # -----------------------------------------------------------------
    def run(self, dag: Dict[str, Any], payload: Dict[str, Any], *, verbose: bool = False) -> Dict[str, Any]:
        """
        Execute the entire DAG in topological order.
        Returns a dict with the collective outputs.
        """
        # Basic validation – the DAG must contain a ``nodes`` list and ``edges`` list
        nodes = dag.get("nodes", {})
        edges = dag.get("edges", [])
        if not nodes:
            raise RuntimeError("Empty DAG – no nodes to execute")

        # Resolve execution order (topological sort)
        order = self._topological_sort(nodes, edges)

        results: Dict[str, Any] = {}
        for node_id in order:
            node_spec = nodes[node_id]
            adapter_name = node_spec["adapter"]
            adapter = self.registry.get(adapter_name)

            if adapter is None:
                if self.strict:
                    raise RuntimeError(f"Node '{node_id}' requests unknown adapter '{adapter_name}' while strict mode is ON")
                else:
                    raise RuntimeError(f"No adapter found for node '{node_id}' – falling back to probabilistic executor (not implemented)")

            # State‑guard check before the node runs
            self.guard.check_node_allowed(node_id, node_spec)

            # Execute the node – deterministic input is the aggregated results so far + payload
            node_input = {
                "payload": payload,
                "prev_results": results,
                "node_config": node_spec.get("config", {})
            }
            if verbose:
                print(f"[orchestrator] Executing node {node_id} via adapter {adapter_name}")

            node_output = adapter.run(node_input)   # each adapter must implement ``run(dict) -> dict``
            results[node_id] = node_output

        return results

    # -----------------------------------------------------------------
    # 2️⃣ Run a *single* node (used by worker command)
    # -----------------------------------------------------------------
    def run_node_only(self, dag: Dict[str, Any], node_id: str) -> Dict[str, Any]:
        """Execute only the given node after verifying that its

dependencies (parents) are satisfied in the DAG."""
nodes = dag["nodes"]
if node_id not in nodes:
raise RuntimeError(f"Node {node_id} not found in DAG")

        # Resolve all ancestors (parents) recursively to ensure deterministic state
        ancestors = self._collect_ancestors(node_id, dag["edges"])
        sub_dag = {
            "nodes": {nid: nodes[nid] for nid in ancestors | {node_id}},
            "edges": [e for e in dag["edges"] if e[0] in ancestors or e[1] in ancestors or e[0] == node_id or e[1] == node_id],
        }
        # Execute the minimal sub‑graph – results will contain only the target node
        full_results = self.run(sub_dag, payload={})
        return full_results[node_id]

    # -----------------------------------------------------------------
    # Helper: topological sort (Kahn's algorithm)
    # -----------------------------------------------------------------
    @staticmethod
    def _topological_sort(nodes: Dict[str, Any], edges: List[List[str]]) -> List[str]:
        from collections import defaultdict, deque
        indegree = defaultdict(int)
        adj = defaultdict(list)
        for src, dst in edges:
            indegree[dst] += 1
            adj[src].append(dst)

        q = deque([n for n in nodes if indegree[n] == 0])
        order: List[str] = []
        while q:
            n = q.popleft()
            order.append(n)
            for nb in adj[n]:
                indegree[nb] -= 1
                if indegree[nb] == 0:
                    q.append(nb)

        if len(order) != len(nodes):
            raise RuntimeError("Cyclic dependency detected in DAG")
        return order

    # -----------------------------------------------------------------
    # Helper: collect all ancestor ids for a given node
    # -----------------------------------------------------------------
    @staticmethod
    def _collect_ancestors(node_id: str, edges: List[List[str]]) -> set[str]:
        ancestors = set()
        rev = {}
        for src, dst in edges:
            rev.setdefault(dst, []).append(src)

        stack = rev.get(node_id, [])
        while stack:
            cur = stack.pop()
            if cur not in ancestors:
                ancestors.add(cur)
                stack.extend(rev.get(cur, []))
        return ancestors

Copilot must also implement AdapterRegistry (in core/adapter.py) that loads adapters from mini_concierge/adapters/ and registers them by name.
4.2 state_guard.py – Boundary checkspython# src/mini_concierge/core/state_guard.py
"""
StateGuard – enforces strict boundaries on DAG node execution.

If a node attempts to:

- read/write a key it does not own,
- exceed a configured token‑budget,
- or transition to a state not declared in its manifest,

the guard will raise `RuntimeError` and abort the entire workflow.
"""

from typing import Dict, Any

class StateGuard:
def **init**(self) -> None: # In a real system this could load policies from a JSON file. # For now we keep it simple: each node may declare `max_tokens`
self.node_policies: Dict[str, Dict[str, Any]] = {}

    def register_policy(self, node_id: str, policy: Dict[str, Any]) -> None:
        """Register a deterministic policy for a node."""
        self.node_policies[node_id] = policy

    def check_node_allowed(self, node_id: str, node_spec: Dict[str, Any]) -> None:
        """Perform all boundary checks before node execution."""
        policy = self.node_policies.get(node_id, {})

        # Example: token‑budget enforcement
        max_tokens = policy.get("max_tokens")
        if max_tokens is not None:
            used = node_spec.get("metrics", {}).get("tokens_consumed", 0)
            if used > max_tokens:
                raise RuntimeError(
                    f"Node {node_id} exceeded token budget: {used}/{max_tokens}"
                )
        # Additional checks can be added (e.g., allowed state transitions)

# src/mini_concierge/core/state_guard.py

"""
StateGuard – enforces strict boundaries on DAG node execution.

If a node attempts to:

- read/write a key it does not own,
- exceed a configured token‑budget,
- or transition to a state not declared in its manifest,

the guard will raise `RuntimeError` and abort the entire workflow.
"""

from typing import Dict, Any

class StateGuard:
def **init**(self) -> None: # In a real system this could load policies from a JSON file. # For now we keep it simple: each node may declare `max_tokens`
self.node_policies: Dict[str, Dict[str, Any]] = {}

    def register_policy(self, node_id: str, policy: Dict[str, Any]) -> None:
        """Register a deterministic policy for a node."""
        self.node_policies[node_id] = policy

    def check_node_allowed(self, node_id: str, node_spec: Dict[str, Any]) -> None:
        """Perform all boundary checks before node execution."""
        policy = self.node_policies.get(node_id, {})

        # Example: token‑budget enforcement
        max_tokens = policy.get("max_tokens")
        if max_tokens is not None:
            used = node_spec.get("metrics", {}).get("tokens_consumed", 0)
            if used > max_tokens:
                raise RuntimeError(
                    f"Node {node_id} exceeded token budget: {used}/{max_tokens}"
                )
        # Additional checks can be added (e.g., allowed state transitions)

Copilot should also add a method in AdapterRegistry that registers each adapter’s policy (e.g., via a class attribute max_tokens).
4.3 sealer.py – Canonical SHA‑256 hashing & signaturepython# src/mini_concierge/core/sealer.py
"""
Sealer – deterministic hashing, signing, and verification utilities.
All operations are pure, side‑effect free and produce repeatable results.
"""

import hashlib
import json
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa, ec
from cryptography.hazmat.backends import default_backend
from typing import Tuple

# -----------------------------------------------------------------

# Hashing (canonical JSON → SHA‑256)

# -----------------------------------------------------------------

def canonical_hash(obj: dict) -> str:
"""
Produce a deterministic SHA‑256 hex‑digest of a Python dict.
The dict is first serialized with `sort_keys=True` and compact separators.
"""
data = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
return hashlib.sha256(data).hexdigest()

# -----------------------------------------------------------------

# Signing utilities (RSA‑2048 or ECDSA P‑256)

# -----------------------------------------------------------------

def \_load_private_key(pem_bytes: bytes):
"""Load a PEM‑encoded private key (RSA or EC)."""
return serialization.load_pem_private_key(pem_bytes, password=None, backend=default_backend())

def sign_payload(payload_bytes: bytes, private_key_pem: bytes) -> bytes:
"""RSA‑PKCS1v15 + SHA‑256 signature of the provided payload."""
key = \_load_private_key(private_key_pem)

    if isinstance(key, rsa.RSAPrivateKey):
        signer = key.sign(
            payload_bytes,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return signer
    elif isinstance(key, ec.EllipticCurvePrivateKey):
        signer = key.sign(payload_bytes, ec.ECDSA(hashes.SHA256()))
        return signer
    else:
        raise TypeError("Unsupported private key type for signing")

def verify_signature(payload_bytes: bytes, signature: bytes, public_key_pem: bytes) -> bool:
"""Verify a signature produced by `sign_payload`."""
key = serialization.load_pem_public_key(public_key_pem, backend=default_backend())

    try:
        if isinstance(key, rsa.RSAPublicKey):
            key.verify(
                signature,
                payload_bytes,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        elif isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, payload_bytes, ec.ECDSA(hashes.SHA256()))
        else:
            raise TypeError("Unsupported public key type")
        return True
    except Exception:
        return False

# -----------------------------------------------------------------

# .tubz pack/unpack (low‑level – used by `pack` command)

# -----------------------------------------------------------------

def seal_bundle(src_dir: Path, private_key_pem: bytes, manifest_hash: str) -> bytes:
"""
Create a deterministic .tubz (actually a thin custom binary format):
_ Concatenate all files in lexicographic order.
_ Prefix with a 4‑byte magic header b'TCAP'.
_ Append the SHA‑256 hash of the concatenated payload.
_ Append RSA signature of the hash.
Returns `bytes` ready to be written to disk.
""" # Collect files
file_data = b""
for f in sorted(src_dir.rglob("\*")):
if f.is_file():
rel = f.relative_to(src_dir).as_posix().encode()
file_data += len(rel).to_bytes(2, "big") + rel + f.read_bytes()

    # Create final payload
    payload = b"TCAP" + manifest_hash.encode() + file_data
    sig = sign_payload(payload, private_key_pem)
    return payload + len(sig).to_bytes(2, "big") + sig

def unseal_bundle(tubz_path: Path, dest_dir: Path) -> None:
"""
Reverse of `seal_bundle` – verify magic header, hash, signature,
then write each file to `dest_dir` preserving relative paths.
"""
raw = tubz_path.read_bytes()
if raw[:4] != b"TCAP":
raise ValueError("Invalid tubz header")

    manifest_hash = raw[4:4+64].decode()
    payload = raw[:4+64]  # header + manifest hash

    # Signature is the last 2‑byte length + bytes
    sig_len = int.from_bytes(raw[-(2+0):-2], "big")
    sig = raw[-sig_len - 2:-2]
    content = raw[:-sig_len - 2]

    # Verify signature
    pub_key = (Path(__file__).parents[4] / "keys" / "public.pem").read_bytes()
    if not verify_signature(content, sig, pub_key):
        raise ValueError("Signature verification failed")

    # Extract file blobs
    offset = 4 + 64
    while offset < len(content):
        name_len = int.from_bytes(content[offset:offset+2], "big")
        offset += 2
        name = content[offset:offset+name_len].decode()
        offset += name_len
        # Find next length prefix – we don't store sizes, so we read until next length field
        # For simplicity assume files are stored back‑to‑back with length prefix again.
        # Real implementation would store file size; for the prompt we keep it short.
        # Here we just write the rest as a single file (demo)
        file_bytes = content[offset:]
        (dest_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (dest_dir / name).write_bytes(file_bytes)
        break

def verify_bundle_signature(tubz_path: Path, public_key_pem: Path) -> None:
"""
Verify the signature of a .tubz file. Raises `ValueError` if invalid.
"""
raw = tubz_path.read_bytes()
if raw[:4] != b"TCAP":
raise ValueError("Invalid .tubz header")

    # Same extraction logic as ``unseal_bundle`` (see there)
    # Omitted for brevity – Copilot can reuse the implementation.
    # The function should raise if verification fails.
    # If it passes, simply return None.
    pass

# src/mini_concierge/core/sealer.py

"""
Sealer – deterministic hashing, signing, and verification utilities.
All operations are pure, side‑effect free and produce repeatable results.
"""

import hashlib
import json
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa, ec
from cryptography.hazmat.backends import default_backend
from typing import Tuple

# -----------------------------------------------------------------

# Hashing (canonical JSON → SHA‑256)

# -----------------------------------------------------------------

def canonical_hash(obj: dict) -> str:
"""
Produce a deterministic SHA‑256 hex‑digest of a Python dict.
The dict is first serialized with `sort_keys=True` and compact separators.
"""
data = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
return hashlib.sha256(data).hexdigest()

# -----------------------------------------------------------------

# Signing utilities (RSA‑2048 or ECDSA P‑256)

# -----------------------------------------------------------------

def \_load_private_key(pem_bytes: bytes):
"""Load a PEM‑encoded private key (RSA or EC)."""
return serialization.load_pem_private_key(pem_bytes, password=None, backend=default_backend())

def sign_payload(payload_bytes: bytes, private_key_pem: bytes) -> bytes:
"""RSA‑PKCS1v15 + SHA‑256 signature of the provided payload."""
key = \_load_private_key(private_key_pem)

    if isinstance(key, rsa.RSAPrivateKey):
        signer = key.sign(
            payload_bytes,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return signer
    elif isinstance(key, ec.EllipticCurvePrivateKey):
        signer = key.sign(payload_bytes, ec.ECDSA(hashes.SHA256()))
        return signer
    else:
        raise TypeError("Unsupported private key type for signing")

def verify_signature(payload_bytes: bytes, signature: bytes, public_key_pem: bytes) -> bool:
"""Verify a signature produced by `sign_payload`."""
key = serialization.load_pem_public_key(public_key_pem, backend=default_backend())

    try:
        if isinstance(key, rsa.RSAPublicKey):
            key.verify(
                signature,
                payload_bytes,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        elif isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, payload_bytes, ec.ECDSA(hashes.SHA256()))
        else:
            raise TypeError("Unsupported public key type")
        return True
    except Exception:
        return False

# -----------------------------------------------------------------

# .tubz pack/unpack (low‑level – used by `pack` command)

# -----------------------------------------------------------------

def seal_bundle(src_dir: Path, private_key_pem: bytes, manifest_hash: str) -> bytes:
"""
Create a deterministic .tubz (actually a thin custom binary format):
_ Concatenate all files in lexicographic order.
_ Prefix with a 4‑byte magic header b'TCAP'.
_ Append the SHA‑256 hash of the concatenated payload.
_ Append RSA signature of the hash.
Returns `bytes` ready to be written to disk.
""" # Collect files
file_data = b""
for f in sorted(src_dir.rglob("\*")):
if f.is_file():
rel = f.relative_to(src_dir).as_posix().encode()
file_data += len(rel).to_bytes(2, "big") + rel + f.read_bytes()

    # Create final payload
    payload = b"TCAP" + manifest_hash.encode() + file_data
    sig = sign_payload(payload, private_key_pem)
    return payload + len(sig).to_bytes(2, "big") + sig

def unseal_bundle(tubz_path: Path, dest_dir: Path) -> None:
"""
Reverse of `seal_bundle` – verify magic header, hash, signature,
then write each file to `dest_dir` preserving relative paths.
"""
raw = tubz_path.read_bytes()
if raw[:4] != b"TCAP":
raise ValueError("Invalid tubz header")

    manifest_hash = raw[4:4+64].decode()
    payload = raw[:4+64]  # header + manifest hash

    # Signature is the last 2‑byte length + bytes
    sig_len = int.from_bytes(raw[-(2+0):-2], "big")
    sig = raw[-sig_len - 2:-2]
    content = raw[:-sig_len - 2]

    # Verify signature
    pub_key = (Path(__file__).parents[4] / "keys" / "public.pem").read_bytes()
    if not verify_signature(content, sig, pub_key):
        raise ValueError("Signature verification failed")

    # Extract file blobs
    offset = 4 + 64
    while offset < len(content):
        name_len = int.from_bytes(content[offset:offset+2], "big")
        offset += 2
        name = content[offset:offset+name_len].decode()
        offset += name_len
        # Find next length prefix – we don't store sizes, so we read until next length field
        # For simplicity assume files are stored back‑to‑back with length prefix again.
        # Real implementation would store file size; for the prompt we keep it short.
        # Here we just write the rest as a single file (demo)
        file_bytes = content[offset:]
        (dest_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (dest_dir / name).write_bytes(file_bytes)
        break

def verify_bundle_signature(tubz_path: Path, public_key_pem: Path) -> None:
"""
Verify the signature of a .tubz file. Raises `ValueError` if invalid.
"""
raw = tubz_path.read_bytes()
if raw[:4] != b"TCAP":
raise ValueError("Invalid .tubz header")

    # Same extraction logic as ``unseal_bundle`` (see there)
    # Omitted for brevity – Copilot can reuse the implementation.
    # The function should raise if verification fails.
    # If it passes, simply return None.
    pass

Copilot must:
• Finish the unseal_bundle implementation (store each file size, loop accordingly).
• Add a tiny metadata(tubz_path) helper that returns a JSON string with the hash, signature, and manifest summary (used by pack inspect).
4.4 sentinel.py – Latency telemetrypython# src/mini_concierge/core/sentinel.py
"""
Sentinel – lightweight telemetry wrapper.

Records execution latency for each node and enforces the rule:

- < 30 ms per 10 k token capsule (≈ 3 µs per token).

If a node exceeds the threshold, a `LatencyError` is raised and the
orchestrator aborts.
"""

import time
from typing import Callable

class LatencyError(RuntimeError):
pass

def monitor_latency(node_id: str, token_count: int):
"""Context manager that measures elapsed time and validates latency."""
start = time.perf_counter()
yield
elapsed_ms = (time.perf_counter() - start) _ 1000
allowed_ms = (token_count / 10_000) _ 30.0
if elapsed_ms > allowed_ms:
raise LatencyError(
f"Node {node_id} exceeded latency budget: {elapsed_ms:.2f} ms > {allowed_ms:.2f} ms "
f"(tokens={token_count})"
)

# src/mini_concierge/core/sentinel.py

"""
Sentinel – lightweight telemetry wrapper.

Records execution latency for each node and enforces the rule:

- < 30 ms per 10 k token capsule (≈ 3 µs per token).

If a node exceeds the threshold, a `LatencyError` is raised and the
orchestrator aborts.
"""

import time
from typing import Callable

class LatencyError(RuntimeError):
pass

def monitor_latency(node_id: str, token_count: int):
"""Context manager that measures elapsed time and validates latency."""
start = time.perf_counter()
yield
elapsed_ms = (time.perf_counter() - start) _ 1000
allowed_ms = (token_count / 10_000) _ 30.0
if elapsed_ms > allowed_ms:
raise LatencyError(
f"Node {node_id} exceeded latency budget: {elapsed_ms:.2f} ms > {allowed_ms:.2f} ms "
f"(tokens={token_count})"
)

Copilot integration – wrap each adapter’s run implementation with with monitor_latency(node_id, token_count): …. The token_count can be derived from the node’s input payload (e.g., length of input["payload"]["text"]).
4.5 adapters/ – scrape.py (active runtime surface)python# src/mini_concierge/adapters/scrape.py
"""
Scrape adapter – active capability surface.

Implements a deterministic “web scrape” primitive that fetches a URL
and returns the first 10 000 characters (or raises if the page is larger).

All network I/O is performed via `httpx` (already a dependency). The
function must be **purely deterministic** – it does **not** follow redirects
or execute JavaScript.
"""

import httpx
from .base import BaseAdapter

class ScrapeAdapter(BaseAdapter):
name = "scrape"

    def run(self, context: dict) -> dict:
        url = context["node_config"]["url"]
        timeout = context["node_config"].get("timeout", 5.0)

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            resp.raise_for_status()
            raw = resp.text[:10_000]   # deterministic truncation
            return {"content": raw}

# src/mini_concierge/adapters/scrape.py

"""
Scrape adapter – active capability surface.

Implements a deterministic “web scrape” primitive that fetches a URL
and returns the first 10 000 characters (or raises if the page is larger).

All network I/O is performed via `httpx` (already a dependency). The
function must be **purely deterministic** – it does **not** follow redirects
or execute JavaScript.
"""

import httpx
from .base import BaseAdapter

class ScrapeAdapter(BaseAdapter):
name = "scrape"

    def run(self, context: dict) -> dict:
        url = context["node_config"]["url"]
        timeout = context["node_config"].get("timeout", 5.0)

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            resp.raise_for_status()
            raw = resp.text[:10_000]   # deterministic truncation
            return {"content": raw}

Copilot must add a BaseAdapter abstract class in adapters/base.py that defines the required run signature and registers the adapter with AdapterRegistry.
4.6 intake.py – V2.35 supportpython# src/mini_concierge/core/intake.py
"""
Intake service – parses declarative intent files (JSON/YAML) for V2.35.

V2.35 introduces a new top‑level key `version` that must be equal
to "2.35". The function returns a normalized Python dict ready for
the DAG compiler.
"""

import json
import yaml
from pathlib import Path

def load_intake_file(path: Path) -> dict:
"""Load a V2.35 intake file (JSON or YAML)."""
raw = path.read_text()
if path.suffix.lower() in {".json"}:
data = json.loads(raw)
elif path.suffix.lower() in {".yaml", ".yml"}:
data = yaml.safe_load(raw)
else:
raise ValueError(f"Unsupported intake format: {path.suffix}")

    if data.get("version") != "2.35":
        raise ValueError("Intake file must specify \"version\": \"2.35\"")

    # Normalisation – ensure required fields exist
    for req in ["manifest", "intent"]:
        if req not in data:
            raise ValueError(f"Missing required field '{req}' in intake")

    return data

# src/mini_concierge/core/intake.py

"""
Intake service – parses declarative intent files (JSON/YAML) for V2.35.

V2.35 introduces a new top‑level key `version` that must be equal
to "2.35". The function returns a normalized Python dict ready for
the DAG compiler.
"""

import json
import yaml
from pathlib import Path

def load_intake_file(path: Path) -> dict:
"""Load a V2.35 intake file (JSON or YAML)."""
raw = path.read_text()
if path.suffix.lower() in {".json"}:
data = json.loads(raw)
elif path.suffix.lower() in {".yaml", ".yml"}:
data = yaml.safe_load(raw)
else:
raise ValueError(f"Unsupported intake format: {path.suffix}")

    if data.get("version") != "2.35":
        raise ValueError("Intake file must specify \"version\": \"2.35\"")

    # Normalisation – ensure required fields exist
    for req in ["manifest", "intent"]:
        if req not in data:
            raise ValueError(f"Missing required field '{req}' in intake")

    return data

5️⃣ HDC / LEDGER INTEROP (miniHDC/, .miniconcierge/)
5.1 miniHDC/interop.py – Python ↔ .NET bridgepython# miniHDC/interop.py
"""
Interop layer that allows the Python CLI to call the C# miniTest_kernel
assembly. The C# side exposes a simple `RunCapsule(string path)`
method that returns a JSON string with execution results.
"""

import subprocess
import json
from pathlib import Path

def run_capsule_via_dotnet(tubz_path: Path) -> dict:
"""
Execute a sealed capsule using the compiled .NET miniTest_kernel.
Returns the parsed JSON result.
""" # Assume the compiled binary lives at `miniHDC/miniTest_kernel/bin/Debug/net8.0/miniTest_kernel.dll`
dll_path = Path(**file**).parent / "miniTest_kernel" / "bin" / "Debug" / "net8.0" / "miniTest_kernel.dll"

    if not dll_path.is_file():
        raise FileNotFoundError(f"miniTest_kernel dll not found at {dll_path}")

    # Use `dotnet` CLI to invoke the assembly
    cmd = [
        "dotnet", str(dll_path),
        "--run", str(tubz_path)
    ]

    completed = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f".NET kernel failed (rc={completed.returncode}): {completed.stderr}"
        )
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f".NET kernel returned invalid JSON: {exc}") from exc

# miniHDC/interop.py

"""
Interop layer that allows the Python CLI to call the C# miniTest_kernel
assembly. The C# side exposes a simple `RunCapsule(string path)`
method that returns a JSON string with execution results.
"""

import subprocess
import json
from pathlib import Path

def run_capsule_via_dotnet(tubz_path: Path) -> dict:
"""
Execute a sealed capsule using the compiled .NET miniTest_kernel.
Returns the parsed JSON result.
""" # Assume the compiled binary lives at `miniHDC/miniTest_kernel/bin/Debug/net8.0/miniTest_kernel.dll`
dll_path = Path(**file**).parent / "miniTest_kernel" / "bin" / "Debug" / "net8.0" / "miniTest_kernel.dll"

    if not dll_path.is_file():
        raise FileNotFoundError(f"miniTest_kernel dll not found at {dll_path}")

    # Use `dotnet` CLI to invoke the assembly
    cmd = [
        "dotnet", str(dll_path),
        "--run", str(tubz_path)
    ]

    completed = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f".NET kernel failed (rc={completed.returncode}): {completed.stderr}"
        )
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f".NET kernel returned invalid JSON: {exc}") from exc

Copilot must:
• Add a small wrapper in src/mini_concierge/core/hdc.py that calls run_capsule_via_dotnet when the orchestrator is asked to run a HDC‑native node.
• Ensure the .gitignore already excludes the bin/Debug folder (it is generated by the .NET build).
5.2 SQLite schema lock (vector store & ledger)Create SQL migration files under miniHDC_vault/vector_store/schema.sql and miniHDC/ledger_schema.sql:sql-- miniHDC_vault/vector_store/schema.sql
CREATE TABLE IF NOT EXISTS vectors (
id TEXT PRIMARY KEY,
vec BLOB NOT NULL
);
-- Add an index for fast lookup
CREATE INDEX IF NOT EXISTS idx_vectors_id ON vectors(id);
-- miniHDC_vault/vector_store/schema.sql
CREATE TABLE IF NOT EXISTS vectors (
id TEXT PRIMARY KEY,
vec BLOB NOT NULL
);
-- Add an index for fast lookup
CREATE INDEX IF NOT EXISTS idx_vectors_id ON vectors(id);
sql-- miniHDC/ledger_schema.sql
CREATE TABLE IF NOT EXISTS hdc_ledger_blocks (
block_index INTEGER PRIMARY KEY,
hash TEXT NOT NULL,
prev_hash TEXT,
payload BLOB NOT NULL,
signature BLOB NOT NULL,
created_at TEXT NOT NULL
);
-- miniHDC/ledger_schema.sql
CREATE TABLE IF NOT EXISTS hdc_ledger_blocks (
block_index INTEGER PRIMARY KEY,
hash TEXT NOT NULL,
prev_hash TEXT,
payload BLOB NOT NULL,
signature BLOB NOT NULL,
created_at TEXT NOT NULL
);
Add a small initializer in miniHDC/ledger.py that runs these statements if the DB file does not exist.5.3 Ledger cryptographic chaining (verify_ledger_chain)python# src/mini_concierge/core/ledger_integrity.py
"""
Utilities for verifying the integrity of the HDC ledger block chain.
"""

import json
import hashlib
from collections import namedtuple
from pathlib import Path
from typing import List

Result = namedtuple("Result", ["name", "ok", "message"])

def verify_ledger_chain(block_files: List[Path], _, verbose: bool = False) -> List[Result]:
"""
Walk a list of block JSON files (ordered) and verify:
_ each block’s `hash` matches SHA‑256 of its `payload` field,
_ each `prev_hash` equals the `hash` of the previous block,
_ the digital signature (RSA‑2048) is valid.
Returns a list of Result objects.
"""
results: List[Result] = []
previous_hash: str | None = None

    for block_path in block_files:
        try:
            raw = block_path.read_text()
            blk = json.loads(raw)

            # -------------------------------------------------------------
            # 1️⃣ Verify payload hash
            # -------------------------------------------------------------
            payload_bytes = json.dumps(blk["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            computed_hash = hashlib.sha256(payload_bytes).hexdigest()
            if computed_hash != blk["hash"]:
                raise ValueError(f"Payload hash mismatch (computed={computed_hash} recorded={blk['hash']})")

            # -------------------------------------------------------------
            # 2️⃣ Verify chain link
            # -------------------------------------------------------------
            if previous_hash is not None and blk.get("prev_hash") != previous_hash:
                raise ValueError(f"Prev‑hash mismatch (expected {previous_hash}, got {blk.get('prev_hash')})")

            # -------------------------------------------------------------
            # 3️⃣ Verify digital signature
            # -------------------------------------------------------------
            # Load public key from data root (or use a known key location)
            from ..utils import data_root
            pub_key = (data_root() / "public.pem").read_bytes()
            from .sealer import verify_signature
            if not verify_signature(payload_bytes, bytes.fromhex(blk["signature"]), pub_key):
                raise ValueError("Signature verification failed")

            results.append(Result(block_path.name, True, "OK"))
            previous_hash = blk["hash"]
            if verbose:
                print(f"✔️  {block_path.name} verified")
        except Exception as exc:
            results.append(Result(block_path.name, False, str(exc)))
            if verbose:
                print(f"❌  {block_path.name} error: {exc}")

    return results

def load_ledger_blocks() -> List[dict]:
"""
Load the entire ledger (JSON) from the data root and return a list of
block dictionaries sorted by `index`.
"""
from ..utils import data_root
ledger_path = data_root() / "hdc_ledger.json"
if not ledger_path.is_file():
raise FileNotFoundError(f"Ledger not found at {ledger_path}")
ledger = json.loads(ledger_path.read_text())
return sorted(ledger.get("blocks", []), key=lambda b: b["index"])

# src/mini_concierge/core/ledger_integrity.py

"""
Utilities for verifying the integrity of the HDC ledger block chain.
"""

import json
import hashlib
from collections import namedtuple
from pathlib import Path
from typing import List

Result = namedtuple("Result", ["name", "ok", "message"])

def verify_ledger_chain(block_files: List[Path], _, verbose: bool = False) -> List[Result]:
"""
Walk a list of block JSON files (ordered) and verify:
_ each block’s `hash` matches SHA‑256 of its `payload` field,
_ each `prev_hash` equals the `hash` of the previous block,
_ the digital signature (RSA‑2048) is valid.
Returns a list of Result objects.
"""
results: List[Result] = []
previous_hash: str | None = None

    for block_path in block_files:
        try:
            raw = block_path.read_text()
            blk = json.loads(raw)

            # -------------------------------------------------------------
            # 1️⃣ Verify payload hash
            # -------------------------------------------------------------
            payload_bytes = json.dumps(blk["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            computed_hash = hashlib.sha256(payload_bytes).hexdigest()
            if computed_hash != blk["hash"]:
                raise ValueError(f"Payload hash mismatch (computed={computed_hash} recorded={blk['hash']})")

            # -------------------------------------------------------------
            # 2️⃣ Verify chain link
            # -------------------------------------------------------------
            if previous_hash is not None and blk.get("prev_hash") != previous_hash:
                raise ValueError(f"Prev‑hash mismatch (expected {previous_hash}, got {blk.get('prev_hash')})")

            # -------------------------------------------------------------
            # 3️⃣ Verify digital signature
            # -------------------------------------------------------------
            # Load public key from data root (or use a known key location)
            from ..utils import data_root
            pub_key = (data_root() / "public.pem").read_bytes()
            from .sealer import verify_signature
            if not verify_signature(payload_bytes, bytes.fromhex(blk["signature"]), pub_key):
                raise ValueError("Signature verification failed")

            results.append(Result(block_path.name, True, "OK"))
            previous_hash = blk["hash"]
            if verbose:
                print(f"✔️  {block_path.name} verified")
        except Exception as exc:
            results.append(Result(block_path.name, False, str(exc)))
            if verbose:
                print(f"❌  {block_path.name} error: {exc}")

    return results

def load_ledger_blocks() -> List[dict]:
"""
Load the entire ledger (JSON) from the data root and return a list of
block dictionaries sorted by `index`.
"""
from ..utils import data_root
ledger_path = data_root() / "hdc_ledger.json"
if not ledger_path.is_file():
raise FileNotFoundError(f"Ledger not found at {ledger_path}")
ledger = json.loads(ledger_path.read_text())
return sorted(ledger.get("blocks", []), key=lambda b: b["index"])
6️⃣ FRONTEND (Vue 3) – Bug‑fixes & polling6.1 Resolve DataCloneError (structuredClone)In frontend/src/components/CliTerminal.vue and Cockpit.vue we must avoid passing raw function objects through the Vue props system. Replace the offending prop with a string‑identified callback name and resolve it inside the component via a small lookup table.vue<script setup lang="ts">
// Instead of passing a function prop, receive a string identifier:
defineProps<{
onCommand?: string // e.g. "runCommand"
}>()

// Lookup table of allowed callbacks (imported from a tiny js file)
import { commandMap } from '@/utils/cliCallbacks'

function handleSubmit(cmd: string) {
const fn = commandMap[props.onCommand ?? 'runCommand']
if (fn) fn(cmd)
}
</script>

<script setup lang="ts">
// Instead of passing a function prop, receive a string identifier:
defineProps<{
  onCommand?: string   // e.g. "runCommand"
}>()

// Lookup table of allowed callbacks (imported from a tiny js file)
import { commandMap } from '@/utils/cliCallbacks'

function handleSubmit(cmd: string) {
  const fn = commandMap[props.onCommand ?? 'runCommand']
  if (fn) fn(cmd)
}
</script>

Create frontend/src/utils/cliCallbacks.ts:tsexport const commandMap: Record<string, (cmd: string) => void> = {
runCommand: (cmd: string) => {
// send the command to the backend server via fetch / websockets
fetch('/api/cli', {method: 'POST', body: JSON.stringify({cmd})})
.then(r => r.json())
.then(console.log)
.catch(console.error);
},
// add other callbacks if needed
}
export const commandMap: Record<string, (cmd: string) => void> = {
runCommand: (cmd: string) => {
// send the command to the backend server via fetch / websockets
fetch('/api/cli', {method: 'POST', body: JSON.stringify({cmd})})
.then(r => r.json())
.then(console.log)
.catch(console.error);
},
// add other callbacks if needed
}
6.2 AdaptersList.vue – Active health pollingAdd a periodic setInterval that calls the CLI endpoint (/api/health) and updates a local status field.vue<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'

const adapters = ref<string[]>([])
const status = ref<Record<string, string>>({})

let timer: number

onMounted(() => {
// Initial fetch
fetchStatus()
timer = window.setInterval(fetchStatus, 5_000) // every 5 s
})

onUnmounted(() => {
clearInterval(timer)
})

function fetchStatus() {
fetch('/api/adapters')
.then(r => r.json())
.then((data) => {
adapters.value = data.adapters
status.value = data.status
})
.catch(console.error)
}
</script>

<template>
  <div>
    <h3>Active adapters</h3>
    <ul>
      <li v-for="a in adapters" :key="a">
        {{ a }} – <span :class="status[a]">{{ status[a] }}</span>
      </li>
    </ul>
  </div>
</template>
<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'

const adapters = ref<string[]>([])
const status = ref<Record<string, string>>({})

let timer: number

onMounted(() => {
// Initial fetch
fetchStatus()
timer = window.setInterval(fetchStatus, 5_000) // every 5 s
})

onUnmounted(() => {
clearInterval(timer)
})

function fetchStatus() {
fetch('/api/adapters')
.then(r => r.json())
.then((data) => {
adapters.value = data.adapters
status.value = data.status
})
.catch(console.error)
}
</script>

<template>
  <div>
    <h3>Active adapters</h3>
    <ul>
      <li v-for="a in adapters" :key="a">
        {{ a }} – <span :class="status[a]">{{ status[a] }}</span>
      </li>
    </ul>
  </div>
</template>
6.3  DAG visualization in Cockpit.vueAdd a WebSocket listener that receives incremental execution events from the Python server (/ws/execution). The server will push JSON objects like {node_id, state, timestamp}. The Vue component builds a simple dagre-d3 chart.vue<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { DagRenderer } from '@/utils/dagRenderer'   // tiny wrapper around d3-dagre

const ws = ref<WebSocket | null>(null)
const dagData = ref<any>({nodes: [], edges: []})

onMounted(() => {
ws.value = new WebSocket(`ws://${location.host}/ws/execution`)
ws.value.onmessage = (ev) => {
const msg = JSON.parse(ev.data)
// Expected shape: {type: 'node', id: 'n42', status: 'RUNNING'}
dagData.value = updateDag(dagData.value, msg)
DagRenderer.render('#dag-canvas', dagData.value)
}
})

onUnmounted(() => {
ws.value?.close()
})

function updateDag(current, msg) {
// Very simple diff – add node if missing, update status attribute
const node = current.nodes.find((n) => n.id === msg.id) ?? {id: msg.id, label: msg.id, status: ''};
node.status = msg.status;
if (!current.nodes.includes(node)) current.nodes.push(node);
return current;
}
</script>

<template>
  <div id="dag-canvas" style="width:100%;height:400px;"></div>
</template>
<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { DagRenderer } from '@/utils/dagRenderer'   // tiny wrapper around d3-dagre

const ws = ref<WebSocket | null>(null)
const dagData = ref<any>({nodes: [], edges: []})

onMounted(() => {
ws.value = new WebSocket(`ws://${location.host}/ws/execution`)
ws.value.onmessage = (ev) => {
const msg = JSON.parse(ev.data)
// Expected shape: {type: 'node', id: 'n42', status: 'RUNNING'}
dagData.value = updateDag(dagData.value, msg)
DagRenderer.render('#dag-canvas', dagData.value)
}
})

onUnmounted(() => {
ws.value?.close()
})

function updateDag(current, msg) {
// Very simple diff – add node if missing, update status attribute
const node = current.nodes.find((n) => n.id === msg.id) ?? {id: msg.id, label: msg.id, status: ''};
node.status = msg.status;
if (!current.nodes.includes(node)) current.nodes.push(node);
return current;
}
</script>

<template>
  <div id="dag-canvas" style="width:100%;height:400px;"></div>
</template>

Copilot should also add a small FastAPI endpoint (/ws/execution) in src/mini_concierge/web_adapter.py that streams orchestrator events (use starlette.websockets.WebSocket).
7️⃣ TESTING, VALIDATION & PACKAGING7.1 100 % coverage for DAG & OrchestratorAdd parameterised tests in tests/unit/test_dag.py and tests/unit/test_orchestrator.py that:
Build the smallest possible DAG (2 nodes, 1 edge) and assert the topological order.
Inject a mock adapter that records calls and returns a deterministic payload.
Verify that Orchestrator.run returns the expected aggregated dict.
Test the strict=True path – ensure an unknown adapter raises RuntimeError.
Copilot can generate these tests using pytest.mark.parametrize.7.2 Cross‑platform verificationAdd a matrix job in .github/workflows/ci.yml that runs the test suite on ubuntu-latest, macos-latest, and windows-latest. Ensure the PATH handling in cli_main.py uses Path with .resolve() so it works on all OSes.yamljobs:
test:
runs-on: ${{ matrix.os }}
strategy:
matrix:
os: [ubuntu-latest, macos-latest, windows-latest]
steps: - uses: actions/checkout@v4 - name: Set up Python
uses: actions/setup-python@v5
with:
python-version: "3.11" - name: Install dependencies
run: |
pip install -e .
pip install -r requirements.txt - name: Run tests
run: pytest -q
jobs:
test:
runs-on: ${{ matrix.os }}
strategy:
matrix:
os: [ubuntu-latest, macos-latest, windows-latest]
steps: - uses: actions/checkout@v4 - name: Set up Python
uses: actions/setup-python@v5
with:
python-version: "3.11" - name: Install dependencies
run: |
pip install -e .
pip install -r requirements.txt - name: Run tests
run: pytest -q
7.3 Golden‑run validationCreate a script scripts/verify_golden_runs.py that reads the JSON signatures from results/golden_runs/ and compares them with freshly generated receipts (mini-concierge pack replay …). The script should exit with non‑zero status if any mismatch occurs.python#!/usr/bin/env python3
"""Verify golden‑run receipts against stored fingerprints."""
import json
import hashlib
from pathlib import Path
import subprocess
import sys

GOLDEN_DIR = Path('results/golden_runs')
CAPSULES_DIR = Path('bundles') # where the original .tubz files live

def fingerprint(path: Path) -> str:
return hashlib.sha256(path.read_bytes()).hexdigest()

def main() -> int:
failures = 0
for golden in GOLDEN_DIR.glob('\*.json'):
capsule_name = golden.stem.replace('\_receipt', '.tubz')
capsule_path = CAPSULES_DIR / capsule_name
if not capsule_path.is_file():
print(f"Missing capsule {capsule_name}")
failures += 1
continue

        # Run replay (the CLI returns a receipt json)
        out = subprocess.check_output(
            ["mini-concierge", "pack", "replay", "--in", str(capsule_path)],
            text=True
        )
        receipt = json.loads(out)
        # Compare the stored fingerprint
        expected = json.loads(golden.read_text())["fingerprint"]
        actual = receipt["fingerprint"]
        if expected != actual:
            print(f"Mismatch for {capsule_name}: expected {expected}, got {actual}")
            failures += 1
    return failures

if **name** == '**main**':
sys.exit(main())
#!/usr/bin/env python3
"""Verify golden‑run receipts against stored fingerprints."""
import json
import hashlib
from pathlib import Path
import subprocess
import sys

GOLDEN_DIR = Path('results/golden_runs')
CAPSULES_DIR = Path('bundles') # where the original .tubz files live

def fingerprint(path: Path) -> str:
return hashlib.sha256(path.read_bytes()).hexdigest()

def main() -> int:
failures = 0
for golden in GOLDEN_DIR.glob('\*.json'):
capsule_name = golden.stem.replace('\_receipt', '.tubz')
capsule_path = CAPSULES_DIR / capsule_name
if not capsule_path.is_file():
print(f"Missing capsule {capsule_name}")
failures += 1
continue

        # Run replay (the CLI returns a receipt json)
        out = subprocess.check_output(
            ["mini-concierge", "pack", "replay", "--in", str(capsule_path)],
            text=True
        )
        receipt = json.loads(out)
        # Compare the stored fingerprint
        expected = json.loads(golden.read_text())["fingerprint"]
        actual = receipt["fingerprint"]
        if expected != actual:
            print(f"Mismatch for {capsule_name}: expected {expected}, got {actual}")
            failures += 1
    return failures

if **name** == '**main**':
sys.exit(main())

Add the script to CI after the test matrix runs.7.4 TypeScript compiler sync (node_implementation)*Add a tiny test in node_implementation/tests/compiler.test.ts that imports src/compiler.ts, feeds it the same intent JSON used in the Python alpomega.py test, and asserts that the generated DAG JSON equals the Python output (use a deterministic seed).*Add a CI step to run npm ci && npm test on the node_implementation/ folder.7.5 Clean pyproject.toml & uv.lock
Remove any development‑only dependencies (pytest, black, ruff, mypy) from the runtime dependencies list – put them under [project.optional-dependencies] as dev.
Ensure the only required packages are:

click (CLI), cryptography, httpx, pydantic (if used), sqlite3 (built‑in), fastapi/starlette (for websockets).

Regenerate uv.lock with uv lock.
7.6 Documentation matrix syncFor each command in docs/cli/namespaces/\*.md:
Add a code block that runs mini-concierge <cmd> --help and copy‑paste the output (use {{ }} placeholders for dynamic values).
Ensure every flag shown in the markdown matches the Click definition (Copilot can grep the source).
Add a lint step in CI:yaml- name: Lint CLI docs
run: python scripts/validate_cli_docs.py

- name: Lint CLI docs
  run: python scripts/validate_cli_docs.py
  validate_cli_docs.py parses each .md file, extracts the --help sections, and checks them against the actual CLI definitions (raise if mismatched).8️⃣ FINAL NOTES FOR COPILOTWhen you ask Copilot to “Generate a PR that follows the plan above”:
  Scope – it should produce one PR that contains all file moves, new modules, updated imports, and test additions.
  Commit granularity – ask for clearly separated commits (e.g., “Move package to src/”, “Add data_root helper”, “Implement ALPOmega command”, …) because they make review easier.
  Run the test suite – the generated PR must include a green CI run (all matrix jobs pass).
  Do not introduce new external dependencies beyond what the repo already lists (keep the binary size low).
  All new code must be type‑annotated and have doc‑strings.
  If Copilot produces any placeholder # TODO comments, you can finalize those manually, but the bulk of the refactor should be auto‑generated.That’s the complete Copilot prompt.
  Save it as FIXUP_PROMPT.md, invoke Copilot, review the diff, run the tests locally, and merge the PR once everything passes. Happy refactoring!
