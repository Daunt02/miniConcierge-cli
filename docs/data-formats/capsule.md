# Capsule JSON Format

Sealed capsules represent cryptographically bound execution plans, either as DAG plans or DIGESTCAPSULEs produced by `civ chat`.

## Sealed plan capsule schema

Used by `dag seal` and read back by `dag replay`.

```json
{
  "signer": "default_signer",
  "timestamp": "2026-06-23T00:00:00Z",
  "ast_plan": {
    "intent": "Extract metrics and analyze trends",
    "nodes": [],
    "edges": []
  },
  "receipts": [],
  "evidence": [],
  "signature": "<hex signature>"
}
```

## Extended signature history schema

Signature history is appended or updated by `vault sign-capsule` and read by `vault verify-history`.

```json
{
  "signature_history": [
    {
      "moved_at": "2026-06-23T01:00:00Z",
      "matched_key_id": "rot1",
      "valid_for_current_payload": true
    }
  ]
}
```

Rules:
- `vault sign-capsule` moves the previous signature entry into `signature_history`.
- Replayed capsules verify signature and structural drift against the sealed JSON.
- Changing the signer identifier, `ast_plan`, or nested metadata invalidates the payload signature.

## DIGESTCAPSULE format

Produced by `civ chat`. This is a higher-level sealed artifact generated after C0-C4 Gates approval.

```json
{
  "intent": "...",
  "nodes": [],
  "gates_report": {},
  "provenance": {}
}
```

Use `civ verify` on a trace after execution; use `civ audit-export` to generate a signed receipt.

## Signature algorithm

- Ed25519 signatures are created using keys generated or registered through `cli/core/crypto.py`.
- Signatures sign the SHA-256 hash of the serialized plan OR manifest as documented.
- Keys live under `.miniconcierge/keys/<key_id>/private.pem`, `public.pem`.

## Rotation guidance

When rotating keys:
1. Generate and register a new key: `python -m cli.main keygen rotate --key-id rot2 --set-current`
2. Re-sign affected capsules with `python -m cli.main vault sign-capsule <capsule_id> --key <new_key_path>`
3. Verify previous signatures with `python -m cli.main vault verify-history <capsule_id>`.
