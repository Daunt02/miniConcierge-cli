# CLI Command Reference

Authoritative command taxonomy derived from `cli/main.py` and `cli/commands/*.py`.

## Global Options

These options must appear before the namespace on any command.

| Option | Default | Description |
|---|---|---|
| `--verbose / -v` | `False` | Enable verbose logging context. |
| `--config / -c <path>` | `None` | Path to `miniconcierge.toml` overrides. |
| `--log-level <level>` | `INFO` | Set logging level (`DEBUG`, `INFO`, `WARN`, `ERROR`). |
| `--no-color` | `False` | Disable Rich color output. |
| `--format <fmt>` | `rich` | Output format (`rich`, `json`, `yaml`, `plain`). |

---

## Namespace: `pack`

Manage prompt packs, WORM capsules, and TUBz operations.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `hash` | `<target_dir>` | — | Compute the hyper-dimensional geometric hash of a directory. |
| `publish` | `<source_dir> <output_tubz>` | `--version / -v` | Seal a payload into an immutable WORM capsule (TUBz). |
| `extract` | `<tubz_path> <dest_dir>` | — | Verify the WORM seal and extract the capsule. |
| `verify` | `<version>` | `--manifest-hash` | Verify computed hash against the stored manifest hash. |
| `run` | `[version]` | — | Process the given prompt pack. |
| `publish-all` | — | — | Run the publish pipeline for all prompt packs. |
| `template-create` | `<name>` | — | Scaffold a prompt-pack template repository. |
| `ci-pipeline-init` | — | — | Scaffold CI pipelines for automatic pack verification. |

Examples:

```bash
python -m cli.main pack hash ./prompt_packs/v1.0.0
python -m cli.main pack publish ./prompt_packs/v1.0.0 pack_v1.0.0.tubz --version 1.0.0
python -m cli.main pack extract pack_v1.0.0.tubz ./extracted
```

---

## Namespace: `run`

Holographic Virtual Machine (HVM) sandbox execution.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `execute` | `<tubz_path>` | `--entrypoint / -e` | Execute a sealed TUBz inside the HVM sandbox. |

Default entrypoint: `plugin.py`.

Examples:

```bash
python -m cli.main run execute prompt_vault/pack_v1.0.0.tubz
python -m cli.main run execute prompt_vault/pack_v1.0.0.tubz --entrypoint main.py
```

---

## Namespace: `execution`

Temporal forensics and audit trails for sandbox runs.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `sandbox` | `<script>` | `--timeout / -t` | Run a target ALPOmega script in the HVM sandbox. |
| `audit-trail` | `<run_id>` | — | Retrieve the sealed forensic trace for a run. |

Examples:

```bash
python -m cli.main execution sandbox dummy_pack/alpomega_intent.py --timeout 20
python -m cli.main execution audit-trail run-abc123
```

---

## Namespace: `ledger`

Chronological ledger commands.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `log` | — | — | Display chronological history of HVM execution states. |
| `verify` | — | — | Verify the cryptographic hash chain integrity. |
| `rewind` | `<run_id>` | — | Create a temporal rewind tombstone for a run. |
| `status` | — | — | Show summary status of runs and temporal tombstones. |

Examples:

```bash
python -m cli.main ledger log
python -m cli.main ledger verify
python -m cli.main ledger rewind run-abc123
python -m cli.main ledger status
```

---

## Namespace: `civ`

Formal verification and compliance export.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `chat` | `<intent>` | — | Translate natural language intent into a sealed DIGESTCAPSULE. |
| `verify` | `<target_run_id>` | — | Run Phase 4 mathematical and deontic validation on a trace. |
| `audit-export` | `<target_run_id>` | — | Export a cryptographically signed compliance JSON receipt. |

Examples:

```bash
python -m cli.main civ chat "Extract metrics and analyze trends"
python -m cli.main civ verify run-abc123
python -m cli.main civ audit-export run-abc123
```

---

## Namespace: `dag`

Planning DAG operations.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `lint` | `<portal>` | — | Validate structural ceilings and portal configurations. |
| `compile` | `<intent>` | `--portal`, `--provider`, `--out / -o` | Compile intent into a plan DAG. |
| `seal` | `<plan_file>` | `--key`, `--signer`, `--out / -o` | Seal the plan into a cryptographically signed capsule. |
| `replay` | `<capsule_file>` | `--key` | Re-execute a sealed capsule and validate drift. |

Examples:

```bash
python -m cli.main dag lint my-portal
python -m cli.main dag compile "Extract metrics" --out plan.json
python -m cli.main dag seal plan.json --key .miniconcierge/rot1/private.pem --out SealedCapsule.json
python -m cli.main dag replay SealedCapsule.json --key .miniconcierge/rot1/public.pem
```

---

## Namespace: `vault`

Secure vault storage, vector syncs, and capsule management.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `list` | — | — | List prompt packs inside the vault. |
| `export` | `<version> <destination>` | — | Export a specific vault pack to a folder. |
| `build` | — | — | Trigger the miniHDC vault build index sequence. |
| `view` | — | — | Display contents of vault capsules. |
| `validate` | — | — | Validate all vault capsules against manifest signatures. |
| `sync` | `<src> <dst>` | — | Build the ChromaDB vector vault from ingestion matrices. |
| `query` | `<vault> <query>` | `--k` | Query the vector vault for top-K results. |
| `sign-capsule` | `<capsule_id>` | `--key` | Re-sign a capsule to support key rotation. |
| `diff` | `<id1> <id2>` | — | Compute semantic and hash diffs between two capsules. |
| `verify-history` | `<capsule_id>` | — | Verify the historical signatures in a capsule. |

Examples:

```bash
python -m cli.main vault list
python -m cli.main vault export 0.1.0 ./exported_pack
python -m cli.main vault query ./results/vector_vault "How does the formal verifier work?" --k 5
python -m cli.main vault sign-capsule capsule.json --key new_private.pem
python -m cli.main vault verify-history capsule.json
```

---

## Namespace: `keygen`

Manage cryptographic keys.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `generate` | — | `--out-dir / -o`, `--force / -f` | Generate a new Ed25519 keypair. |
| `show` | `[key_path]` | — | Display public details for a key file. |
| `rotate` | — | `--key-id`, `--out-dir`, `--set-current / --no-set-current` | Generate and register a new keypair. |
| `current` | — | — | Show the current active key id and paths. |

Examples:

```bash
python -m cli.main keygen generate --out-dir .miniconcierge
python -m cli.main keygen show .miniconcierge/public.pem
python -m cli.main keygen rotate --key-id rot2 --set-current
python -m cli.main keygen current
```

---

## Namespace: `audit`

System audit and zero-drift checks.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `ephemeral` | — | — | Validate Ephemeral Validation Ledger (Paradox Locks). |
| `matrix` | — | — | Validate Immutable Execution Matrix signature chain. |
| `zero-drift` | — | — | Check capsules for zero-drift compliance. |

Examples:

```bash
python -m cli.main audit ephemeral
python -m cli.main audit matrix
python -m cli.main audit zero-drift
```

---

## Namespace: `minibuild`

Continuous build engine for sealed TUBz artifacts.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `run` | `<source_dir> <version>` | — | Compile a directory into a versioned `.tubz`. |
| `view-tubz` | `<tubz_path>` | — | Introspect the geometric structure of a `.tubz`. |
| `status` | `[version]` | — | Check sealed capsule signatures and steps. |
| `compile-docs` | — | — | Compile repository documentation into capsules. |
| `engine-start` | — | `--daemon`, `--single-pass` | Start the Continuous Build Engine. |

Examples:

```bash
python -m cli.main minibuild run ./my_pack 1.0.0
python -m cli.main minibuild view-tubz my_pack_v1.0.0.tubz
python -m cli.main minibuild status 1.0.0
python -m cli.main minibuild engine-start --daemon
```

---

## Namespace: `matrix`

Omni-Dimensional Deployment Diagnostics.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `diagnostics` | — | — | Run the full system integrity report. |
| `dashboard` | — | `--refresh / -r` | Launch live terminal dashboard monitoring matrix health. |

Examples:

```bash
python -m cli.main matrix diagnostics
python -m cli.main matrix dashboard --refresh 2
```

---

## Namespace: `worker`

Distributed worker pooling and spectral introspection.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `pool-scale` | `<direction> <target>` | — | Scale worker pool up or down. |
| `introspect` | — | — | Run Distributed Introspection Cycle across the grid. |
| `run` | `[version]` | — | Process a worker payload by version. |
| `spectral` | — | — | Run the Spectral Gap analysis daemon. |
| `audit-log` | — | `--tail` | Introspect worker daemons and retrieve live logs. |
| `sync-start` | — | `--interval`, `--single-pass` | Start the Omni-Dimensional Synchronization Swarm. |

Examples:

```bash
python -m cli.main worker pool-scale up 10
python -m cli.main worker introspect
python -m cli.main worker audit-log --tail
```

---

## Namespace: `system`

Repository-wide pipeline and integration commands.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `build-pipeline` | — | `--no-backend`, `--no-frontend`, `--no-minibuild`, `--minibuild-all` | Run the repository-wide build pipeline. |

Example:

```bash
python -m cli.main system build-pipeline --no-frontend --minibuild-all
```

---

## Namespace: `docs`

Documentation automation.

| Command | Arguments | Options | Description |
|---|---|---|---|
| `schedule` | — | — | Schedule doc processing every 30 minutes. |
| `process` | `<src> <dst>` | — | Process documentation folder. |
| `convert` | — | — | Convert DOCX to TXT formats. |

Example:

```bash
python -m cli.main docs process ./content ./docs/build
```
