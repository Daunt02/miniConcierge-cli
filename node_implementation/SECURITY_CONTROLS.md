# Vault Security Controls & Cryptographic Sealing

This document details the security layers implemented inside `@mini-concierge/core` to guarantee WORM (Write Once Read Many) state preservation.

## 1. WORM Ledger Locks
To prevent concurrent execution runs from corrupting logs:
- Files are opened in exclusive append modes (`a+` flag).
- We apply file-level locks during write processes. Attempts to write to locked ledgers wait with a 100ms timeout before failing.
- Modifying previously written lines in `receipt_ledger.jsonl` or `evidence_ledger.jsonl` is blocked at the filesystem configuration level.

## 2. Cryptographic Capsule Signatures
Every Sealed Capsule is cryptographically signed before commit:
- We compute the SHA-256 hash of the canonical JSON representation of the capsule elements.
- The root hash is signed using Ed25519 key pairs loaded from environment configurations:
  ```typescript
  import { sign } from 'node:crypto';
  const signature = sign(null, Buffer.from(capsuleHash), privateKey).toString('base64');
  ```
- Peers verify signatures using public keys from vault registries.

## 3. Replay & Drift Verification
The CLI verification harness `miniConcierge replay` re-executes capsules to verify state parity:
- The system reads `SealedCapsule.json`, verifies the signature, and loads the Intake and Plan.
- It re-executes steps using identical input parameters and seeds.
- If any output hash diverges, it halts and logs differences to `DriftReport.json`.

```
[Capsule Replay Run] ──> [Re-evaluate Nodes] ──> [Compare output hashes]
                                                        │
[Zero Drift Verified] <── [Match? (True)] <─────────────┴─── [Match? (False)]
                                                                   │
                                                                   v
                                                         [Emit DriftReport.json]
```
- **Cos Similarity checks**: Drift detection evaluates vector differences between run inputs. If cosine similarity diverges from `1.0`, the system alerts operators to data mutation.
