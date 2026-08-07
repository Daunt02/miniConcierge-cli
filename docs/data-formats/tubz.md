# TUBz Format

The sealed WORM capsule format used across miniConcierge for immutable artifacts that can travel across machines without tamper risk.

## Purpose

- Freeze prompt-pack contents, build metadata, and provenance.
- Provide a `.tubz` artifact that can be extracted, verified, and archived.
- Produce an audit-verifiable manifest for `minibuild view-tubz`.

## Physical layout

A TUBz is a compressed container that preserves:
- `TUB_MANIFEST.json`
- all packed source files under a nested payload directory

### `TUB_MANIFEST.json` fields

| Field | Meaning |
|---|---|
| `source_dir` | Original repository path packed into the capsule. |
| `version` | Semantic version of the pack, e.g. `1.2.0`. |
| `geometry_hash` | Deterministic geometric hash of pack contents at creation time. |
| `block_count` | Number of tracked path entries in the geometry view. |
| `size_bytes` | Estimated payload size in bytes. |
| `timestamp` | Pack creation timestamp. |
| `signature` | HMAC signature over the canonical geometry hash when signed; may be absent on unsigned capsules. |

### Verification behavior

- Extraction via `pack extract` runs a geometry hash verification step before writing files.
- Any modification to payload files invalidates the geometry hash, causing `INTEGRITY_DRIFT` on extraction.
- Capsule signatures are reported as `VALID SIGNATURE`, `UNSIGNED`, or `FAILED` by `vault validate`.

## Inspect a TUBz

```bash
python -m cli.main minibuild view-tubz prompt_vault/pack_v1.0.0.tubz
```

Expected output includes:
- Manifest JSON block
- Tree-style list of internal paths used by the simple geometry view

## Naming pattern for vault artifacts

Vault capsules are named:
- `pack_v<version>.tubz`
- Can also match glob patterns like `*<version>*.tubz` when resolving `vault export`.
