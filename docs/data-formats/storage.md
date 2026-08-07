# On-Disk Storage Reference

Rules and locations for all persistent miniConcierge state on the host filesystem.

## Root files

| File | Purpose | Detected in repo |
|---|---|---|
| `AGENTS.md` | Agent/runtime discipline notes. | Yes |
| `.miniconcierge/keys.json` | Keystore index mapping key IDs to key files. | Yes |

## `.miniconcierge/` structure

Contains Ed25519 key materials and a keystore config.

| Path | Purpose |
|---|---|
| `.miniconcierge/keys.json` | JSON keystore with current key id and file paths. |
| `.miniconcierge/keys/<key_id>/private.pem` | Private key material. |
| `.miniconcierge/keys/<key_id>/public.pem` | Public key material. |

Initial keys in this repo are `rot1` and `testkey1`.

Recommended permissions on Windows:
- Restrict folder access to the current user account.
- Avoid placing keys inside the repo tree for production; use an absolute path or environment variable instead.

## `.system_generated/ledgers/` lifecycle

Contains Chronological Ledger JSON traces produced by HVM executions.

| Pattern | Meaning |
|---|---|
| `run-<id>.json` | Ledger entry produced from an execution, write once. |
| `run-<id>_REVERT.json` | Ledger entry produced when a run is reverted via `ledger rewind`. |

Administrative commands:
- `ledger log` shows all blocks.
- `ledger verify` checks chain consistency.
- `ledger rewind <run_id>` writes a tombstone block without deleting history.

## `prompt_vault/` layout

Stores sealed `.tubz` artifacts created by `pack publish`, `minibuild run`, or `system build-pipeline`.

- Capsules are named by version and contents: `pack_v<version>.tubz`.
- `vault list`, `vault view`, and `vault validate` operate on this directory.
- `vault export <version> <destination>` extracts a matching capsule.

## `version_manifest.json` and `prompt_packs/`

- Each prompt pack checkout should have an entry in the manifest mapping a published version to the computed hash.
- `pack hash` computes and records the geometry hash.
- `pack verify` checks current content hash against the recorded entry.

## `node_implementation/dist/cli.js`

Optional Node.js CLI used by `dag` commands. Present in this repo under `node_implementation/`.

- `dag compile` and `dag seal` delegate to this CLI when `node` is available and the script exists; otherwise Python fallback paths are used automatically.

## `.pytest_cache/`

Contains pytest cache and metadata. Not part of intended deployment artifacts.
