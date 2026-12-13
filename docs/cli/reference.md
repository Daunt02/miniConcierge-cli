# CLI Command Reference

Authoritative command taxonomy derived from `src/mini_concierge/cli/main.py` and `src/mini_concierge/cli/commands/*.py`.
Namespace coverage is enforced by `scripts/doc_lint.py` (docs-lint workflow): every namespace registered in `main.py` must have a section below, and every section below must be a registered namespace.

## Global Options

These options must appear before the namespace on any command.

| Option | Default | Description |
|---|---|---|
| `--verbose / -v` | `False` | Enable verbose logging context. |
| `--config / -c <path>` | `None` | Path to `miniconcierge.toml` overrides. |
| `--log-level <level>` | `INFO` | Set logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). |
| `--log-file <path>` | `None` | Write structured JSON logs to this file (also: `MINICONCIERGE_LOG_FILE`). |
| `--no-color` | `False` | Disable Rich color output. |
| `--format <fmt>` | `rich` | Output format (`rich`, `json`, `yaml`, `plain`). |

---

## Namespace: `audit`

Verify system ledgers, execution matrices, and zero-drift properties.

| Command | Description |
|---|---|
| `ephemeral` | Validate Ephemeral Validation Ledger (Paradox Locks). |
| `matrix` | Validate Immutable Execution Matrix signature chain. |
| `zero-drift` | Check all new capsules for zero-drift compliance. |

---

## Namespace: `cab`

CabDriver: routing, education, portal boundary and MiniSLM help.

| Command | Description |
|---|---|
| `create` | Interactive wizard to define and serialize a new Portal capability boundary. |
| `educate` | Force-display the full CabDriver onboarding and education panel. |
| `explain` | Parse an intent DSL string, show compiled DAG nodes and ΩΣ-CIV trace — no actual execution occurs. |
| `help` | Natural-language help on any miniConcierge concept. Run with no argument to list all available topics. |
| `inspect` | Show the full PortalConfig with SHA-256 hash verification. |
| `route` | Route an intent string through CabDriver and show the chosen gate path. |
| `status` | Display live CabDriver portal config, route table, and ledger block count. |
| `translate` | Translate any intent string to plain-English via MiniSLM. |

---

## Namespace: `civ`

Formal Verification Layer (ΩΣ-CIV) and Compliance.

| Command | Description |
|---|---|
| `chat` | Translates human intent or ALPOmega script into a deterministic, schema-valid DAG plan, routes it through C0-C4 checkpoint gates, and seals it into a DIGESTCAPSULE. |
| `eval` | Evaluates ALPOmega DSL code within runtime environment σ, displaying HDC binding and metric values. |
| `limit-slm` | Limits cumulative token usage and runtime costs of miniSLM calls. |
| `parse` | Tokenizes and parses ALPOmega DSL code into AST tokens and statements. |

---

## Namespace: `dag`

Manage planning DAG graphs and compliance sealing.

| Command | Description |
|---|---|
| `auto-exec` | Auto-executes a DIGESTCAPSULE DAG plan produced by ALPOmega. Verifies C0-C4 governance, dispatches nodes sequentially, and records execution traces to the miniHDC ledger. |
| `compile` | Plans task dependency paths and builds plan DAG graphs from objectives. |
| `lint` | Validates structural ceilings and portal configurations. |
| `replay` | Re-executes plan parameters to verify drift limits via Forensic Replay Engine. |
| `seal` | Seals intent, plan, and trace logs into a cryptographically signed capsule. |

---

## Namespace: `docs`

Manage repository documentation builds and scheduling.

| Command | Description |
|---|---|
| `convert` | Batch convert documentation files (e.g. DOCX -> TXT representation). |
| `process` | Process documentation files. |
| `schedule` | Schedule Docs processing in System Agent Scheduler. |

---

## Namespace: `dossier`

Manage high-resolution Dossiers and perform interactive/non-interactive updates.

| Command | Description |
|---|---|
| `add-claim` | Appends a new evidence claim to the Evidence Matrix. |
| `add-edge` | Appends a new Causal Relationship Edge to the Context Graph. |
| `add-node` | Appends a new Context Node to the Context Graph. |
| `create` | Initializes a new Dossier shell with standard structure. |
| `edit` | Starts an interactive menu to edit Dossier sections in the terminal. |
| `sign` | Computes hashes and signs the Dossier with an Ed25519 private key. |
| `update` | Updates a specific field in the Dossier non-interactively. |
| `verify` | Validates C0-C4 gate compliance for the Dossier. |
| `view` | Renders a formatted, color-coded view of the Dossier layers. |

---

## Namespace: `execution`

HVM Sandbox execution and Temporal Forensics.

| Command | Description |
|---|---|
| `audit-trail` | Retrieve and format the forensic trace from the system ledger. |
| `sandbox` | Execute a target script securely within the HVM Sandbox. |

---

## Namespace: `forge`

Forge — Artifact Builder + Deliverable Compiler (canonical ArtifactType→Adapter→Renderer→Verified Deliverable).

| Command | Description |
|---|---|
| `adapters` | List or inspect registered adapters and their capability states (`list\|inspect`). |
| `build` | Build an artifact via its resolved adapter (requires `--mission` and `--node` linkage). |
| `formats` | List, matrix, or inspect registered formats (`list\|matrix\|inspect`). |
| `hash` | Print the forge registry hash. |
| `inspect` | Inspect an artifact type, format, or adapter by name; no argument prints a registry overview. |
| `matrix` | Print the ArtifactType × Format × Adapter × Status capability matrix. |
| `package` | Demonstrate DeliverableCompiler with a sample deliverable. |
| `plan` | Print the forge pipeline stages and registry hash. |
| `verify` | Report that verification requires a prior build (prints the build command to run). |

---

## Namespace: `hdc`

Hyperdimensional Core hypervector operations and capacity bounds.

| Command | Description |
|---|---|
| `capacity` | Calculates upper bound on collision risk per Theorem 1 concentration bounds. |
| `encode` | Generates a normalized hypervector for input text. |
| `prime-slm` | Projects a high-dimensional hypervector into miniSLM continuous embedding space. |

---

## Namespace: `intake-v2`

IntakeV2 — canonical contract validation, hashing, inspection.

| Command | Description |
|---|---|
| `hash` | Canonical sha256 of an intake file. Fail-closed: the intake must parse and be schema-valid. Exit 0 = hashed, 1 = rejected, 2 = file error. |
| `inspect` | Human-readable summary of an intake file and its validation state. |
| `validate` | Validate an intake file: schema -> semantic -> policy. Emits a sealed validation receipt (JSON) to stdout. Exit 0 = valid, 1 = rejected, 2 = file/usage error. |

---

## Namespace: `keygen`

Manage Ed25519 cryptographic keys.

| Command | Description |
|---|---|
| `current` | Show the current active key version and paths. |
| `generate` | Generates a secure Ed25519 private/public keypair and registers it in the immutable versioned keystore. |
| `list-versions` | List all key versions and their states. |
| `retire` | Retire a key version (marks as RETIRED but does not delete). |
| `revoke` | Revoke a key version (terminal state, marks as compromised). |
| `rotate` | Performs non-destructive key rotation. |
| `show` | Displays contents of a PUBLIC key file. |
| `verify-integrity` | Verify that key material has not been tampered with. |

---

## Namespace: `ledger`

Cryptographic Audit Ledger and Temporal Rewind Engine.

| Command | Description |
|---|---|
| `append-trace` | Commits the miniSLM execution state and outputs to the Chronological Ledger. |
| `envelope` | Emit the TimeScope-compatibility temporal-evidence envelope (design §8.1, C-T6) for the evidence set as of --at. |
| `lineage` | Re-check one record's lineage (design G2 verify_lineage): verify the chain, then every block signature for the record, then any referenced bundle's v2 signature. Prints the verdict as JSON — never silent trust. |
| `log` | Displays the chronological history of HVM execution states and intercepted drifts. |
| `proof` | Generate and print a Merkle inclusion proof for the specified block. With --record, prints a proof for each of the record's lineage blocks. |
| `replay` | Replay ledger + registry evidence as of --at (design §7.3, C-T5). |
| `rewind` | Create a temporal rewind tombstone for a given forensic run_id. |
| `search` | Search the HDC ledger execution traces semantically using vector/keyword search. |
| `status` | Show summary status of runs and temporal tombstones in the forensic ledger. |
| `verify` | Cryptographically verifies the entire HDC ledger chain to ensure immutability. With --lineage, also verifies every evidence block's signature. With --record, verifies one record's lineage instead. |

---

## Namespace: `matrix`

Omni-Dimensional Matrix Deployment Diagnostics.

| Command | Description |
|---|---|
| `dashboard` | Launch a real-time, interactive terminal dashboard monitoring matrix health. |
| `diagnostics` | Execute a global Omni-Dimensional health sweep across all miniConcierge subsystems. |

---

## Namespace: `minibuild`

Continuous Build Engine for sealed TUBz Execution Matrices.

| Command | Description |
|---|---|
| `daemon-start` | Starts background continuous build monitoring daemon. |
| `daemon-status` | Displays current miniBuild background daemon status. |
| `daemon-stop` | Stops background continuous build monitoring daemon. |
| `run` | Initiates the continuous build compiler, wrapping intent logic into a sealed WORM TUBz. |
| `simulate-history` | Periodically scan the HDC ledger and simulate builds via miniSLM. |
| `view-tubz` | Introspects the geometric poetry of a TUBz artifact natively. |

---

## Namespace: `minitest`

Pipeline integration test suite and auditable WORM sealing.

| Command | Description |
|---|---|
| `execute` | Executes a zero-friction test run against the specified DAG target. |
| `run` | Runs the integration compliance tests and seals the report into a .tubz capsule. |
| `verify` | Unpacks, inspects and verifies the integrity of a sealed miniTest TUBz artifact. |

---

## Namespace: `mission`

Durable mission runs: create/inspect/run/replay/verify over the S1 governed lifecycle.

| Command | Description |
|---|---|
| `authorize` | Record an operator authorization (AUTH-<ULID>) against a mission. |
| `create` | Create a mission with a stable MISSION-<ULID> identity. |
| `index-rebuild` | Deterministically rebuild the run discovery index from records. |
| `index-status` | Report honest index/Qdrant backend status. |
| `inspect` | Show a mission, its authorizations, and its sealed runs. |
| `run` | Authorize (as the invoker) and execute a governed mission run. |
| `run-export` | Export a run's .tubz capsule to a destination path. |
| `run-receipt` | Show the signed mission receipt envelope for a run. |
| `run-replay` | Replay a run: integrity-checked, re-governed, new run id + lineage. |
| `run-show` | Show a persisted run record. |
| `run-verify` | Independently verify a persisted run's integrity. |
| `tubz-verify` | Verify a standalone .tubz run capsule (WORM seal + manifest). |

---

## Namespace: `pack`

Manage Prompt Packs, WORM Capsules, and TUBz extraction.

| Command | Description |
|---|---|
| `ci-pipeline-init` | Scaffold GitHub/GitLab CI pipelines for automatic pack verification. |
| `extract` | Verifies the WORM seal of a TUBz file and extracts it if uncorrupted. |
| `hash` | Computes the hyper-dimensional geometric hash of a directory. |
| `publish` | Seals a payload into an immutable WORM capsule (TUBz) using fractalized packaging. |
| `publish-all` | Run the publish pipeline for all prompt packs. |
| `run` | Process the given prompt pack. |
| `seal-slm` | Seals prompt packages, adapter weights, and configurations into signed .tubz containers. |
| `template-create` | Scaffold a prompt-pack template repository. |
| `verify` | Verify computed hash against the stored manifest hash. |

---

## Namespace: `portal`

Interactive Portal builder and Naming configuration wizard.

| Command | Description |
|---|---|
| `create` | Guides you through creating a canonical Portal configuration interactively. |
| `guide` | Step-by-step interactive walk-through of the entire miniConcierge workflow for beginners. |
| `trace-reflex` | Monitors the BusDriver/EDFT loop, outputting real-time activation, latency, and backchannel decisions. |

---

## Namespace: `revenue`

Direct revenue acquisition corridor: opportunity→mission→receipt.

| Command | Description |
|---|---|
| `authorize` | Create + authorize the revenue mission (status → AUTHORIZED). |
| `history` | Show opportunity → mission → authorizations → runs → receipts lineage. |
| `inspect` | Show an opportunity record. |
| `ledger` | Read-only revenue ledger: pipeline vs contracted vs received. |
| `link` | Verify a run's lineage and link it to the opportunity (fail-closed). |
| `metrics` | Commercial funnel metrics from real store reads. |
| `propose` | Build the signed proposal artifact (status → PROPOSED). |
| `qualify` | Run the SENTINEL pass and C0-C4 governance; QUALIFIED or REJECTED. |
| `readiness` | Deterministic first-real-opportunity readiness check. |
| `scan` | Intake opportunity descriptors from a local JSON file (DRY-RUN). |
| `verify` | Independently verify the opportunity's linked run (honest if none). |

---

## Namespace: `run`

Holographic Virtual Machine (HVM) Sandbox Execution.

| Command | Description |
|---|---|
| `execute` | Executes a WORM-sealed TUBz capsule within the HVM Sandbox. Intercepts I/O to prevent host filesystem corruption. |
| `workflow` | Executes a bounded 3-Agent workflow (Planner -> Executor -> Verifier). |

---

## Namespace: `sentinel`

SENTINEL Telemetry Engine & Live Watch Inspector.

| Command | Description |
|---|---|
| `audit-hdc` | Audits HDC state continuous trajectory and detects semantic drift. |
| `baseline` | Runs a quiet dry-run execution of the target and records the golden baseline hypervector. |
| `config` | Inspects or mutates runtime configuration settings. |
| `enforce-boundary` | Enforces epistemic (WebAllowed) vs causal (ToolsAllowed) isolation boundary. |
| `export` | Dumps the in-memory telemetry ledger to a portable file format. |
| `immune-list` | Lists all gossip-blocked threat signatures held in the ImmuneMesh. |
| `inspect-slm` | Evaluates inputs/outputs against security policy models to check for prompt injections. |
| `strike` | Executes red-teaming mutation jailbreak streams against C0-C4 checkpoint gates. |
| `trace` | Attaches to an already-running process and streams telemetry. |
| `verify-frame` | Validates FLRT 20-40ms micro-frame to macro artifact cryptographic sealing. |
| `verify-replay` | Runs canned replay mode execution and checks vault ledger integrity. |
| `watch` | Observes a script, directory, or PID in real-time, displaying live telemetry. |

---

## Namespace: `slm`

Local Semantic Encoder and Adapter surface operations.

| Command | Description |
|---|---|
| `calibrate` | Calibrates temperature, cosine thresholds, and activation parameters of the local miniSLM. |
| `encode` | Encodes text into a normalized hypervector via miniSLM adapter. |
| `health` | Inspects miniSLM adapter system health and corpus statistics. |
| `insert` | Encodes prompt and inserts record into miniSLM associative memory. |
| `query` | Queries miniSLM associative memory for semantically matching records. |

---

## Namespace: `system`

Control repository-wide continuous integration build pipelines.

| Command | Description |
|---|---|
| `build-pipeline` | Run full system matrix build configuration. |

---

## Namespace: `tokens`

SENTINEL token metric machine: configured budget, usage ledger, governance, receipts, replay.

| Command | Description |
|---|---|
| `governance` | Governance evaluation: thresholds, velocity anomaly, runaway findings. |
| `ingest` | Append usage receipts from a local JSON file (no network calls). |
| `init` | Initialize the token budget configuration artifact. |
| `ledger` | Render the full token ledger. |
| `projection` | Exhaustion projection (null when insufficient history). |
| `receipts` | List, build, or verify metric receipts. |
| `replay` | Deterministically replay a metric receipt from its pinned inputs. |
| `status` | Compact trust state for the token budget. |
| `usage` | List usage receipts. |
| `velocity` | Token velocity across aggregation windows. |

---

## Namespace: `tubz`

CabDriver Binary TUBz Asset Management.

| Command | Description |
|---|---|
| `list-tubz` | Enumerate all binary TUBz bundles currently loaded in the session registry. |
| `load-tubz` | Read a binary .tubz file into a verified snapshot, validate the payload hash (integrity-only for v1; Ed25519 signature verification for v2 when --trusted-keys is supplied), and register the bundle in MiniHDCStore. |
| `registry-status` | Show the durable registry's bundles: uuid, signer, tenant, lineage status, and whether the bundle file is still present. |
| `reseal` | Re-sign a v1 bundle with an operator-held key (D-005-7 reseal): the same vectors, uuid, and tick become a valid v2 authenticated file. The input file is never modified in place. |
| `seal-tubz` | Seal on-the-fly hypervector data into a binary .tubz file and update capsule envelope. With --key-version the seal is a v2 authenticated bundle (Ed25519 via sign_payload_with_version); without it the seal is v1 integrity-only. The bundle is registered in the durable registry (bundles row as the commit point) with a TUBZ_SEALED lineage block when a signing key is available. |
| `sweep` | Reconcile orphaned .tubz files (design G6 sweep_orphans): files in the store directory with no bundles row are verified and registered, or moved to quarantine with a QUARANTINED ledger block. Never a silent delete. |
| `tubz-lookup` | Fetch the N-th vector from a loaded bundle in MiniHDCStore in O(1) time. |

---

## Namespace: `vault`

Manage secure vault storage, vector syncs, and compliance diffs.

| Command | Description |
|---|---|
| `build` | Trigger the miniHDC vault build index sequence by compiling prompt packs. |
| `decrypt-config` | Decrypt an encrypted vault file back to TOML format. |
| `diff` | Computes semantic, hash, and binary Hamming distance diffs between two capsules. |
| `encrypt-config` | Encrypt a full TOML config file into an encrypted vault file. |
| `export` | Export a specific vault pack version to a folder destination. |
| `get` | Retrieve setting secret value using TPM-wrapped DEK. |
| `get-credential` | Decrypt and retrieve a local credential from the vault. |
| `list` | List prompt packs inside the secure vault. |
| `put` | Store setting using TPM-wrapped DEK. |
| `query` | Query the vector vault index for matches. |
| `rotate` | Rotate the TPM-wrapped DEK and log rotation receipt to the ledger. |
| `set-credential` | Encrypt and store a local credential in the vault. |
| `sign-capsule` | Re-signs a C4 capsule to support key rotations. |
| `sync` | Build the ChromaDB vector vault from ingestion matrices. |
| `validate` | Validate all vault capsules against manifest signatures. |
| `verify-history` | Verify the historical signatures recorded in a capsule's `signature_history`. |
| `view` | Open and display contents of vault capsules. |

---

## Namespace: `worker`

Distributed Worker Pooling and Spectral Introspection.

| Command | Description |
|---|---|
| `introspect` | Trigger distributed introspection across the ledger. Detects Spectral Gaps (desynchronized or corrupted states). |
| `pool-scale` | Dynamically scale the autonomous background worker pool. |
| `self-heal` | Triggers automated self-healing across the ledger. Issues cryptographic tombstones for any detected Spectral Gaps. |
