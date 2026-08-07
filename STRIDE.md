# STRIDE Analysis

Threat analysis for miniConcierge mapped to STRIDE categories.

## Spoofing

- Threat:faked capsule signatures claim valid sealed artifacts.
- Mitigation: enforce Ed25519 verification with `dag replay --key <public_key>` and `vault validate`.

## Tampering

- Threat: prompt packs edited outside the sealed pipeline, breaking zero-drift guarantees.
- Mitigation: `pack verify`, `vault diff`, and `civ verify` provide independent integrity checks.

## Repudiation

- Threat: operator or worker action is not linked to a signed receipt.
- Mitigation: `civ audit-export` creates verifiable signed compliance JSON.

## Information Disclosure

- Threat: keys or tokens leaked via repo history or exported capsule metadata.
- Mitigation: keep keys in `.miniconcierge/` outside artifact packaging, set MINICONCIERGE_API_TOKEN securely, use `hardening.md` backup/restore policy.

## Denial of Service

- Threat: runaway worker pool or corrupted ledger blocks degrade system availability.
- Mitigation: `worker pool-scale down`, `execution sandbox --timeout`, `ledger verify`, and `matrix diagnostics`.

## Elevation of Privilege

- Threat: low-privilege users modify vault state or key files.
- Mitigation: restrict `.miniconcierge/` and `prompt_vault/` directory permissions on Windows.
