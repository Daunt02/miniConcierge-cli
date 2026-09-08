# Cryptographic Protocol Specification

## Executive Summary

This document defines the cryptographic protocols used by miniConcierge for ledger integrity, digital signatures, and tamper-evidence. Every algorithm identifier in ledger records MUST accurately describe the cryptographic primitives actually implemented.

---

## 1. Current Protocol: sha256+ed25519-v1

### 1.1 Scope
- Ledger record integrity verification
- Tamper-evidence sealing
- Receipt signing and verification

### 1.2 Cryptographic Primitives

| Component | Algorithm | Standard | Implementation |
|-----------|-----------|----------|-----------------|
| Hash Function | SHA-256 | FIPS 180-4 | `hashlib.sha256()` |
| Signature Scheme | Ed25519 | RFC 8032 | `cryptography.hazmat.primitives.asymmetric.ed25519` |
| Encoding | Hexadecimal | RFC 4648 §8 | Python's `.hex()` method |
| Public Key Format | PEM | RFC 5280 | SubjectPublicKeyInfo |
| Private Key Format | PEM | RFC 5280 | PKCS#8 |

### 1.3 Canonical Serialization

**Input Record:**
```json
{
  "run_id": "run-abc12345",
  "status": "COMPLETED",
  "timestamp": "2026-09-03T10:30:45Z",
  "extra_field": "value"
}
```

**Canonical Payload (for hashing):**
1. Remove fields: `trace_hash`, `trace_signature`, `integrity_algorithm`
2. Convert to JSON with deterministic ordering:
   - Sort keys alphabetically
   - Use compact separators `(",", ":")`
   - No whitespace or newlines
3. Encode as UTF-8 bytes

**Canonical Example:**
```
{"extra_field":"value","run_id":"run-abc12345","status":"COMPLETED","timestamp":"2026-09-03T10:30:45Z"}
```

### 1.4 Hash Computation

```
trace_hash = SHA-256(canonical_payload_bytes)
            = hexadecimal string (64 characters, lowercase)
```

**Example:**
```
trace_hash = "a7f3b9c2e1d8a4f0c9e2b1a3d5f7c8e9b0a1c3d5f7e8a9b0c1d2e3f4a5b6c"
```

### 1.5 Signature Computation

```
signature = Ed25519.sign(private_key, trace_hash_bytes)
          = hexadecimal string (128 characters, lowercase)
```

**Key Requirements:**
- Private key MUST be Ed25519 in PKCS#8 PEM format
- Signature input is trace_hash as hexadecimal ASCII bytes (not the original payload)
- Signature is deterministic (Ed25519 produces same signature for same input)

### 1.6 Sealed Record Format

```json
{
  "run_id": "run-abc12345",
  "status": "COMPLETED",
  "timestamp": "2026-09-03T10:30:45Z",
  "extra_field": "value",
  "trace_hash": "a7f3b9c2e1d8a4f0c9e2b1a3d5f7c8e9b0a1c3d5f7e8a9b0c1d2e3f4a5b6c",
  "trace_signature": "sig_hex_128_chars_...",
  "integrity_algorithm": "sha256+ed25519-v1"
}
```

### 1.7 Verification Procedure

1. **Extract algorithm identifier:**
   ```python
   algo = record.get("integrity_algorithm")
   ```

2. **Dispatch to algorithm registry:**
   - If `algo == "sha256+ed25519-v1"`: use current verifier
   - If `algo == "sha256+hmac-v1"` (legacy): use legacy verifier
   - Otherwise: REJECT with `algorithm_not_supported` error

3. **Recompute canonical hash:**
   ```python
   expected_hash = SHA-256(canonical_payload(record))
   ```

4. **Verify hash match:**
   ```python
   if record["trace_hash"] != expected_hash:
       REJECT with "hash_mismatch" error
   ```

5. **Verify signature:**
   ```python
   public_key = load_public_key_pem(public_key_pem_bytes)
   public_key.verify(signature_bytes, trace_hash_bytes)
   ```

6. **Error Behavior:**
   - If any verification step fails, return `False`
   - Do NOT raise exceptions (use optional logging for diagnostics)
   - Never claim a legacy record used a different algorithm

### 1.8 Key Identifier Semantics

**Public Key Storage:**
- Location: `.miniconcierge/keys/{key_id}/public.pem`
- Format: PEM-encoded PKCS#8 SubjectPublicKeyInfo
- Permissions: World-readable (or restricted as per deployment policy)

**Private Key Storage:**
- Location: `.miniconcierge/keys/{key_id}/private.pem`
- Format: PEM-encoded PKCS#8 (may be encrypted with passphrase)
- Permissions: Owner-read-only (`0o600` on POSIX, restricted ACL on Windows)
- Encryption: Optional per-key passphrase via `MINICONCIERGE_KEY_PASSPHRASE` env-var

**Key Registry:**
- Location: `.miniconcierge/keys.json`
- Schema: `{ "current": "key_id", "keys": { "key_id": {"private": "path", "public": "path"} } }`
- Permissions: Owner-read-only

---

## 2. Legacy Protocol: sha256+hmac-v1 (DEPRECATED)

### 2.1 Status
**DEPRECATED** — Supported only for backward compatibility with existing records.

### 2.2 Definition
This identifier was historically used but was inaccurate: the implementation always used Ed25519, never HMAC. Records sealed with this identifier are cryptographically equivalent to `sha256+ed25519-v1`.

### 2.3 Verification Behavior
- Old records with `integrity_algorithm == "sha256+hmac-v1"` are verified using the same Ed25519-based verifier
- No silent reinterpretation occurs; the identifier in the record is preserved
- Clear diagnostic message: `"Legacy identifier 'sha256+hmac-v1'; equivalent to sha256+ed25519-v1"`

### 2.4 Migration Path
Existing records need NOT be re-sealed. They remain verifiable indefinitely as long as:
1. Their `integrity_algorithm` value is registered in the algorithm registry
2. The cryptographic keys remain available
3. The verifier logic for that algorithm is preserved

**Recommended approach for new deployments:**
- Do not use `sha256+hmac-v1` for new records
- Use `sha256+ed25519-v1` exclusively
- Maintain both entries in the registry during a transition period
- Audit all existing records and document their algorithm usage

---

## 3. Version History

| Version | Hash | Signature | Status | Notes |
|---------|------|-----------|--------|-------|
| v1 | SHA-256 | Ed25519 | Current | Accurate identifier as of 2026-09-03 |

---

## 4. Failure Behavior Reference

### 4.1 Hash Mismatch
```
Condition: recomputed_hash != record["trace_hash"]
Response:  Reject verification, return False
Reason:    Record payload was modified after sealing
Message:   "Ledger record integrity check failed: hash mismatch"
```

### 4.2 Signature Invalid
```
Condition: Ed25519 signature verification fails
Response:  Reject verification, return False
Reason:    Record was signed with different key or tampered
Message:   "Signature verification failed for ledger record"
```

### 4.3 Wrong Algorithm
```
Condition: algo not in ALGORITHM_REGISTRY
Response:  Reject verification, return False
Reason:    Algorithm not supported by current verifier
Message:   "Unknown integrity algorithm: {algo}"
```

### 4.4 Wrong Public Key
```
Condition: Ed25519 public key does not match signing key
Response:  Reject verification, return False
Reason:    Record was signed with a different key pair
Message:   "Signature verification failed: wrong public key"
```

### 4.5 Malformed Metadata
```
Condition: trace_hash or trace_signature not a string
Response:  Reject verification, return False
Reason:    Metadata corrupted or in unexpected format
Message:   "Ledger record integrity metadata malformed"
```

### 4.6 Missing Metadata
```
Condition: Record has NO integrity fields (trace_hash, trace_signature, integrity_algorithm)
Response:  Accept verification, return True
Reason:    Legacy record without tamper-evidence sealing (before this protocol)
Message:   None (silent pass-through)
```

---

## 5. Protocol Compliance Checklist

- [ ] **Hash Function**: SHA-256 (FIPS 180-4 compliant)
- [ ] **Signature Scheme**: Ed25519 (RFC 8032 compliant)
- [ ] **Canonical Serialization**: Deterministic JSON with sorted keys
- [ ] **Key Format**: PEM-encoded PKCS#8
- [ ] **Encoding**: Hexadecimal (RFC 4648 §8)
- [ ] **Identifier Accuracy**: `sha256+ed25519-v1` (not misleading like `sha256+hmac-v1`)
- [ ] **Version Field**: Present in every sealed record
- [ ] **Verification Dispatch**: Via algorithm registry
- [ ] **Backward Compatibility**: Old records remain verifiable
- [ ] **No Silent Reinterpretation**: Algorithm identifier in record is never changed
- [ ] **Key Permissions**: Private keys restricted to owner-read-only
- [ ] **Failure Behavior**: Documented for each failure case
- [ ] **Test Coverage**: All seven test cases (A–G) pass

---

## 6. Security Considerations

### 6.1 HMAC vs. Ed25519
- **Previous incorrect identifier**: `sha256+hmac-v1` (suggested keyed-hash authentication)
- **Actual implementation**: Ed25519 (asymmetric digital signatures)
- **Why the fix matters**: HMAC requires shared secrets; Ed25519 enables non-repudiation via public key verification
- **Impact**: Records are scientifically signed, not just authenticated

### 6.2 Key Compromise
- If a private key is compromised, all records signed with that key become untrustworthy for non-repudiation
- Expired or revoked keys should be marked in audit logs
- New key rotation must be accompanied by a migration event in the ledger

### 6.3 Canonical Serialization
- Deterministic hashing prevents "malleability attacks" where different JSON representations hash to different values
- Sorting keys alphabetically ensures consistency across implementations
- Compact separators prevent whitespace variations from affecting the hash

---

## 7. References

- RFC 8032: Edwards-Curve Digital Signature Algorithm (EdDSA)
- FIPS 180-4: Secure Hash Standard (SHS)
- RFC 4648: The Base16, Base32, and Base64 Data Encodings
- RFC 5280: Internet X.509 Public Key Infrastructure Certificate and CRL Profile

---

## 8. Appendix: Migrating from sha256+hmac-v1

### 8.1 For Existing Deployments
1. Register both `sha256+ed25519-v1` and `sha256+hmac-v1` in the algorithm registry (already done)
2. Update `CURRENT_INTEGRITY_ALGORITHM` to `sha256+ed25519-v1`
3. New records are sealed with `sha256+ed25519-v1`
4. Old records with `sha256+hmac-v1` continue to verify correctly
5. Log or audit "algorithm_version_used" for each verification event

### 8.2 Recommended Timeline
- **Phase 1 (Immediate)**: Update identifier to accurate value
- **Phase 2 (30 days)**: Audit all existing records; document protocol version per record
- **Phase 3 (90 days)**: Deprecate `sha256+hmac-v1` from new deployments
- **Phase 4 (1 year)**: Remove `sha256+hmac-v1` from registry (after all records archived)

---

**Document Version**: 1.0  
**Last Updated**: 2026-09-03  
**Status**: APPROVED for Implementation
