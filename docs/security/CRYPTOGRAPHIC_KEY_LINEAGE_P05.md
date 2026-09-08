# P0-5: Immutable Cryptographic Key Lineage

**Status**: Implementation  
**Severity**: P0-5 Critical Security Hardening  
**Date**: 2026-09-03  
**Objective**: Key rotation MUST NEVER destroy the ability to verify historical signatures.

## Executive Summary

This document specifies the design and implementation of immutable cryptographic key lineage for miniConcierge. The critical invariant is:

**For every historical signature: `verify(signature, historical_record, historical_key_version) == TRUE` regardless of how many subsequent rotations occur.**

## Current State (Pre-P05)

### Vulnerabilities
1. **Destructive rotation**: Calling `keygen rotate --key-id production` overwrites the previous key material at `.miniconcierge/keys/production/`
2. **No versioning**: Logical key ID directly maps to mutable key material
3. **Loss of verification capability**: Historical signatures cannot be verified after rotation because the original public key is destroyed
4. **No key state tracking**: No distinction between ACTIVE, RETIRED, REVOKED keys
5. **Signature records lack version info**: Signatures do not record which key version was used
6. **Private key exposure risk**: `keygen show` command can print full private key material

### Current Architecture
```
.miniconcierge/
  keys.json                           ← Single file, mutable
  keys/<key_id>/
    private.pem                       ← OVERWRITTEN on rotation
    public.pem                        ← OVERWRITTEN on rotation
```

## Proposed Design (Post-P05)

### Key Model: Separation of Concerns

**Logical Key ID**: A semantic name for a key's purpose
- Example: `"production"`, `"worker-01"`, `"audit-log"`
- Stable across rotations

**Key Version**: An immutable version identifier linked to specific key material
- Example: `"production-v1"`, `"production-v2"`, `"production-v3"`
- Can also use ULID-style: `key_01H...`, `key_02H...`
- Each version has immutable private/public key material
- Each version has an immutable creation timestamp

**Key Instance**: The actual cryptographic material (private/public keypair)
- Stored in immutable storage after creation
- Never overwritten or deleted

### Storage Architecture

```
.miniconcierge/
  keys.json                           ← Immutable append-only registry
  keys/
    <key_id>/
      metadata.json                   ← Tracks versions and states
      <version_id>/
        private.pem                   ← Immutable
        public.pem                    ← Immutable
        metadata.json                 ← Immutable: created_at, state, hash
```

### Registry Schema

**keys.json** (append-only, new entries only)
```json
{
  "current": {
    "key_id": "production",
    "version_id": "production-v2",
    "activated_at": "2026-09-03T14:30:00Z"
  },
  "key_families": {
    "production": [
      {
        "version_id": "production-v1",
        "created_at": "2026-09-02T10:00:00Z",
        "activated_at": "2026-09-02T10:00:00Z",
        "state": "RETIRED",
        "public_key_hash": "sha256:abc123...",
        "algorithm": "ed25519",
        "rotation_reason": null
      },
      {
        "version_id": "production-v2",
        "created_at": "2026-09-03T14:25:00Z",
        "activated_at": "2026-09-03T14:30:00Z",
        "state": "ACTIVE",
        "public_key_hash": "sha256:def456...",
        "algorithm": "ed25519",
        "rotation_reason": "scheduled-maintenance"
      }
    ],
    "worker-01": [...]
  },
  "revocations": [
    {
      "version_id": "production-v1",
      "revoked_at": "2026-09-04T09:00:00Z",
      "revocation_reason": "security-incident"
    }
  ]
}
```

**Per-version metadata.json** (`.miniconcierge/keys/production/production-v1/metadata.json`)
```json
{
  "version_id": "production-v1",
  "key_id": "production",
  "created_at": "2026-09-02T10:00:00Z",
  "algorithm": "ed25519",
  "state": "RETIRED",
  "public_key_fingerprint": "SHA256:abc123...",
  "private_key_fingerprint": "SHA256:xyz789...",
  "private_key_hash": "sha256:encrypted_material_hash"
}
```

### Key States

```
┌─────────────────────────────────────────────┐
│                                             │
│         INITIAL / GENERATING                │
│                │                            │
│                ▼                            │
│             ACTIVE  ◄──┐ (current, signing) │
│                │       │                    │
│                │    ROTATION BACK (rare)   │
│                │       │                    │
│                ▼───────┘                    │
│             RETIRED  (can verify, no sign)  │
│                │                            │
│                ▼                            │
│            REVOKED  (compromised)           │
│                                             │
└─────────────────────────────────────────────┘
```

**State Semantics**:
- **ACTIVE**: Currently used for signing. Only one ACTIVE key per key_id.
- **RETIRED**: Replaced by newer key. Still usable for historical signature verification.
- **REVOKED**: Compromised or invalidated. Can still verify historical signatures but marked as compromised.

### Rotation Semantics

Rotation is **additive, never destructive**:

```
Step 1: Generate new keypair
  └─> private_v2.pem, public_v2.pem (new, immutable)

Step 2: Create new version entry
  └─> .miniconcierge/keys/production/production-v2/

Step 3: Update registry
  ├─> Mark production-v1 as RETIRED
  └─> Mark production-v2 as ACTIVE

Step 4: No deletion
  └─> production-v1 material remains intact and verified
```

### Signature Record Format

Signatures MUST record enough information to verify against historical keys.

**Updated signature record**:
```json
{
  "signature": "abc123def456...",
  "algorithm": "sha256+ed25519-v1",
  "key_version": "production-v1",
  "signed_at": "2026-09-02T12:00:00Z",
  "signed_content_hash": "sha256:payload_hash",
  "verification_status": "valid|invalid|revoked"
}
```

For backward compatibility, single-signature records stay compatible. But signature histories MUST track version info.

### Private Key Exposure Safeguards

**Current risk**: `keygen show <private_key_path>` prints full private key.

**Fixes**:
1. Restrict `keygen show` to only public keys by default
2. Require explicit `--show-private` flag with confirmation
3. Add access logging when private keys are read
4. Never print private keys in list/enumerate operations
5. Implement audit trail for private key access

## Implementation Plan

### Phase 1: Core Data Structures
- [ ] Create `KeyModel` class for key versioning
- [ ] Create `KeyRegistry` class for immutable key storage
- [ ] Create `KeyState` enum (ACTIVE, RETIRED, REVOKED)
- [ ] Implement version-aware key lookups

### Phase 2: Keystore Hardening
- [ ] Update `register_keypair()` to use versioned paths
- [ ] Implement `rotate_key()` with immutable versioning
- [ ] Update `get_key_paths()` to resolve versions
- [ ] Prevent accidental overwrites with validation

### Phase 3: Signing & Verification
- [ ] Update signature records to include version info
- [ ] Implement historical signature verification
- [ ] Update `sign_payload()` to record key_version
- [ ] Update `verify_payload()` to handle version lookups

### Phase 4: CLI Commands
- [ ] `keygen generate` → uses new versioning system
- [ ] `keygen rotate` → non-destructive, creates new version
- [ ] `keygen list-versions` → shows all versions and states
- [ ] `keygen show` → only public keys, with safeguards
- [ ] `keygen retire` → mark key as RETIRED
- [ ] `keygen revoke` → mark key as REVOKED with reason

### Phase 5: Ledger & Receipts
- [ ] Update receipt format to include key_version
- [ ] Update ledger records to track key versions
- [ ] Implement version-aware ledger verification

### Phase 6: Testing
- [ ] Comprehensive test suite for all invariants
- [ ] Historical verification after rotation
- [ ] State transition tests
- [ ] Concurrency tests for rotation

### Phase 7: Documentation & Migration
- [ ] Update key-lifecycle.md with new design
- [ ] Create migration guide
- [ ] Update CLI_REFERENCE.md
- [ ] Add CHANGELOG entry

## Critical Invariants (Must Hold)

### INV-1: Immutability of Key Material
```python
assert key_version_v1_material == load_from_disk(v1_path)
# After rotation, this MUST remain true
assert key_version_v1_material == load_from_disk(v1_path)
```

### INV-2: Historical Signature Verification
```python
sig_v1 = sign_record_with_v1()
rotate_to_v2()
sig_v1_verify = verify_signature(record, sig_v1, key_version="v1")
assert sig_v1_verify == True
```

### INV-3: No Destructive Rotation
```python
v1_hash = hash(v1_private_key)
rotate_to_v2()
assert hash(load_v1_private_key()) == v1_hash  # unchanged
```

### INV-4: Single Active Key Per Family
```python
list_active_for_key_id("production") == 1  # exactly one
```

### INV-5: State Transitions Are Uni-directional
```
ACTIVE -> RETIRED: allowed
ACTIVE -> REVOKED: allowed
RETIRED -> REVOKED: allowed
REVOKED -> *: not allowed (terminal)
* -> ACTIVE: only via explicit re-activation (rare)
```

## Security Considerations

### 1. Private Key Access Control
- Private keys must never be printed by inspection commands
- Access to private keys must be logged
- Keystore directory permissions: 0o700 (owner only)
- Private key file permissions: 0o600 (owner read-only)

### 2. Rotation Attack Surface
- Prevent concurrent rotations of same key family
- Require explicit confirmation for rotations
- Log all rotation events with reason and timestamp

### 3. Revocation Semantics
- Revocation does NOT delete historical key material
- Revoked keys can still verify historical signatures
- Revoked keys cannot be used for new signatures
- Revocation is permanent (cannot un-revoke)

### 4. Backward Compatibility
- Old signatures without version info must still verify
- Registry must support gradual migration
- Existing key structures can be imported

## File Changes Summary

### New Files
- `src/mini_concierge/cli/core/key_model.py` - KeyVersion, KeyRegistry classes
- `src/mini_concierge/cli/core/key_lifecycle.py` - Rotation, state management
- `tests/test_key_lineage.py` - Comprehensive test suite
- `docs/security/key-lifecycle-v2.md` - Updated documentation

### Modified Files
- `src/mini_concierge/cli/core/crypto.py` - Integrate versioning
- `src/mini_concierge/cli/commands/keygen.py` - Update commands
- `src/mini_concierge/cli/core/ledger_integrity.py` - Signature versioning
- `src/mini_concierge/cli/commands/vault.py` - Signature history tracking
- Tests: Update existing rotation tests

### Obsolete
- Old flat key registry approach

## Test Coverage

All tests in `tests/test_key_lineage.py`:

### A. Key Generation
- [ ] Generate v1, verify material created
- [ ] Verify version stored in registry

### B. Signing with v1
- [ ] Sign record with v1
- [ ] Verify signature_record includes key_version

### C. Rotation to v2
- [ ] Rotate without destroying v1
- [ ] Verify v1 marked RETIRED, v2 marked ACTIVE
- [ ] Verify current key resolves to v2

### D. Historical Verification
- [ ] Verify v1 signature after rotation
- [ ] Verify v2 signature
- [ ] Verify both work independently

### E. Immutability Check
- [ ] Load v1 material post-rotation
- [ ] Hash v1 material before and after rotation
- [ ] Assert hashes equal

### F. Anti-Overwrite
- [ ] Attempt to re-register with same version_id
- [ ] Verify operation fails with clear error

### G. State Transitions
- [ ] Verify v1->RETIRED transition
- [ ] Verify RETIRED keys can verify signatures
- [ ] Verify RETIRED keys cannot sign

### H. Revocation
- [ ] Mark key as REVOKED
- [ ] Verify still usable for verification
- [ ] Verify cannot use for signing

### I. Multi-Rotation
- [ ] Rotate v1 -> v2 -> v3
- [ ] Verify all three versions accessible
- [ ] Verify signatures from all versions

### J. Concurrent Rotation Prevention
- [ ] Attempt concurrent rotation of same family
- [ ] Verify proper locking/error

### K. Version Mismatch
- [ ] Try to verify v1 signature with v2 key
- [ ] Verify fails appropriately

### L. Private Key Safeguards
- [ ] Verify `keygen show` on private path raises error
- [ ] Verify `keygen show` on public path succeeds
- [ ] Verify private key not printed in list output

## Success Criteria

✓ No key material is ever overwritten during rotation  
✓ Historical signatures verify correctly after any number of rotations  
✓ Key versions are tracked immutably in registry  
✓ Private key material is protected from casual inspection  
✓ State machine prevents invalid transitions  
✓ Comprehensive test coverage with all 13 test cases passing  
✓ Documentation updated with full lifecycle guarantees  
✓ Migration path provided for existing keystores  

## References

- [Key Lifecycle Policy](./key-lifecycle.md) (to be updated)
- [Cryptographic Protocol](./CRYPTOGRAPHIC_PROTOCOL.md)
- [Security Checklist](./SECURITY_CHECKLIST.md)
- AGENTS.md: miniConcierge operating rules
