# Threat Model (STRIDE)

Threat analysis for miniConcierge with mitigations.

## Spoofing

- **Threat**: an attacker forges capsule signatures, tampering with sealed plan contents.
- **Mitigation**: sign capsules with Ed25519 and verify with `dag replay --key <public_key>` and `vault validate`.

## Tampering

- **Threat**: attacker modifies prompt pack contents after sealing, breaking the zero-drift guarantee.
- **Mitigation**: verify with `pack verify`, `vault validate`, and `vault diff`. Block tampered capsules with `civ verify` acting as a deontic gate.

## Repudiation

- **Threat**: execution actions are not linkable to a human-verified operator.
- **Mitigation**: `civ audit-export` produces signed receipts with operator-id fields. Review `worker audit-log` for non-repudiable operator evidence.

## Information Disclosure

- **Threat**: private keys or API tokens leak through repo artifacts or embedded in content shipped inside `.tubz`.
- **Mitigation**: exclude `.miniconcierge/` from payloads with manifest filters; enforce `MINICONCIERGE_API_TOKEN` as a high-confidence secret with strict permissions.

## Denial of Service

- **Threat**: attacker executes payloads that exhaust worker pool or corrupt ledgers.
- **Mitigation**: use `worker pool-scale down` to reduce exposure; limit sandbox process time via `execution sandbox --timeout`; validate the hash chain with `ledger verify` before trusting subsequent runs.

## Elevation of Privilege

- **Threat**: low-privilege user gains write access to keys or vaults.
- **Mitigation**: Windows ACL restrictions on `.miniconcierge/` and `prompt_vault/`; OS-level user separation; never run `python -m cli.main` as administrator when avoidable.
