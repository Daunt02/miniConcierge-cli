# Demo

The runnable demo for this repository, verified end-to-end from a clean
checkout on 2026-12-08. It installs the CLI from this tree and runs four
offline commands. Nothing here needs network access after install.

Note on runtime state: running the CLI creates a local `.miniconcierge/`
ledger directory inside the checkout on first run (the miniHDC ledger
initializes on import). That directory is gitignored local state, not
part of the published tree, and was removed before the publish commit.
It does not affect the demo results.

## Run it

```bash
git clone https://github.com/Daunt02/miniConcierge-cli.git
cd miniConcierge-cli
python -m venv .venv
source .venv/bin/activate
pip install -e .
miniConcierge --help
miniConcierge ledger status
miniConcierge hdc capacity
miniConcierge intake-v2 hash examples/quickstart.alpomega.json
```

Requires Python `>=3.9, <4.0`. The install pulls the declared
dependencies (typer, rich, pydantic, structlog, cryptography, click,
jsonschema) from PyPI.

## Verified transcript (2026-12-08, clean checkout)

Checkout: `af1b84ec9130640fbbdd652b3fc9bd1bc6b7046c` (`g4-publish` branch,
the curated publish tree), Python 3.12.3, fresh virtual environment.
Install exit code: **0** (`Successfully installed miniconcierge-cli
0.1.0` plus dependencies).

### 1. `miniConcierge --help` — exit 0

The CLI boots and prints its command surface: namespaces `run`,
`execution`, `worker`, `mission`, `revenue`, `ledger`, `audit`, `civ`,
`dossier`, `intake-v2`, `sentinel`, `tokens`, `vault`, `keygen`, `pack`,
`minibuild`, `dag`, `portal`, `forge`, `tubz`, `docs`, `system`,
`matrix`, `hdc`, `slm`, `minitest`.

Note: the help text itself is the code's own wording and overclaims
relative to the positioning brief — it calls `civ` a "Formal
Verification Layer", prints a "Usage: python -m cli.main" line (that
path is stale; the working entry point is the `miniConcierge` console
script), and shows a CabDriver Educator panel. The help output proves
the CLI imports and runs; it does not prove the claims inside it.

### 2. `miniConcierge ledger status` — exit 0

```
No forensic traces found.
```

A fresh checkout has no forensic ledger, so the ledger read path
reports empty. Deterministic: identical on repeat runs.

### 3. `miniConcierge hdc capacity` — exit 0

```
╭───────────────────────── miniHDC Capacity Analysis ──────────────────────────╮
│ Stored Items: 100                                                            │
│ Dimension: 1024                                                              │
│ Threshold τ: 0.3                                                             │
│ P(False Collision) ≤ 1.944197e-18                                            │
╰──────────────────────────────────────────────────────────────────────────────╯
```

Deterministic offline computation (seeds fixed): the identical value
`1.944197e-18` was produced on repeat runs. This exercises the
miniHDC hypervector code path — it computes a collision bound, it
does not prove anything about the governed execution path.

### 4. `miniConcierge intake-v2 hash examples/quickstart.alpomega.json` — exit 1 (fail-closed, as designed)

The validator rejects the file: it is an AlpOmega pipeline manifest,
not a valid intake file. Reported errors include "Additional
properties are not allowed: nodes, edges, id, version" and "Missing
required field: protocol_version, sigil, command, intake_type,
constraints, environment, requested_deliverables, payload". Exit 1 is
the fail-closed outcome for a non-intake input — recorded here as
observed behavior, not as a demo failure. The file's own SHA-256:

```
2dc39cff5d5d291fa25fa9fd87f255d9a88d4b9630fc6570ddc150637c4f6776  examples/quickstart.alpomega.json
```

### 5. Receipt validation from inside the tree — 3 VALID, 1 expected INVALID

```
VALID receipts/minimuse-audit-001.json (minimuse-audit-001)
VALID receipts/minimuse-fullslice-001.json (minimuse-fullslice-001)
INVALID receipts/minimuse-slicew1-intake-parse-001.json:
  - schema: 'receipt_id' is a required property
  - seal: unknown algorithm None
VALID receipts/minimuse-slicew2-governed-parse-001.json (minimuse-slicew2-governed-parse-001)
```

The `slicew1` INVALID is expected: it is the pre-seal D0 receipt and
verifies by file SHA-256 only (see `VERIFY.md`).

## What the demo does not show

- It does not run the governed execution path end to end. No mission
  was submitted, governed, executed, or sealed here. The receipts in
  `receipts/` are the evidence for that path; see `VERIFY.md`.
- It does not run the cabdriver quickstart (`cabdriver run
  examples/quickstart.alpomega.json`). That needs the Rust cabdriver
  binary, which is not in this publish set. The quickstart files are
  published as offline demo inputs.
- It does not run the test suite (`tests/` is not published) and does
  not prove any command beyond the four above.
- `DemoScript.md` from the old tree is not the demo: it narrates a
  Chat-UI investor flow with no executable path, and is not published.
