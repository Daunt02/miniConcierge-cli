# Binary TUBz File Format Specification (Mini-HDC-TUBz v1.0)

## Overview
The `.tubz` file format is a deterministic binary format engineered for high-dimensional computing (miniHDC) vector bundles. It replaces legacy inline JSON blobs with verified-snapshot binary vector storage, supporting fast $O(1)$ access, SHA-256 payload integrity digests, and atomic writes.

TUBZ v1 is integrity-only: it provides structural validation and payload integrity (SHA-256), NOT authenticity, NOT trusted provenance. There is no signature mechanism in v1 — see Trust Boundary below.

---

## Trust Boundary (v1, canonical)

- **Integrity only.** Every read verifies structure (magic, version, dimension, `sig_len` bound, zero padding, vector-count bound, exact length) and the SHA-256 payload checksum. The payload hash is a checksum, never authenticity evidence.
- **No authentication.** The returned handle is always marked `authenticated = False`, `integrity_only = True`. Nothing in this format authenticates a bundle.
- **Fail closed.** Supplying `trusted_keys` to `read_tubz` — an empty list or a non-empty list — rejects the read with `TUBZ_UNTRUSTED`. Only `trusted_keys=None` (not supplied) performs the legacy integrity-only read.
- **No signature is ever written.** The writer emits `sig_len = 0`. The header "signature" field is a reserved field that carries no signature mechanism and is always empty.
- **`private_key_pem` is accepted by `write_tubz` for API compatibility and IGNORED** — it cannot create a signature.
- **No memory mapping.** Reads load the whole file into a verified snapshot and serve the snapshot, never a live file mapping. A later mutation of the file on disk cannot change what a handle serves.

Any future authenticated format is a separately versioned format. Do not cite v1 as provenance, authenticity, or trusted-source evidence.

---

## TUBZ v2 — Authenticated format (MINIHDC-HARDEN-006, design G1)

TUBZ v2 is a separately versioned authenticated format. It reuses the v1
header layout exactly and fills the reserved signature field with a real
Ed25519 signature. Version 2 means "authenticated", never "v1 with a
different number": **v2 REQUIRES a signature** — there is no unsigned v2
file; an unsigned bundle stays v1.

### What is signed

The signature covers the canonical 68-byte header prefix with `sig_len`
excluded — `struct.pack("<4sH16sQIH32s", magic, version=2, uuid, tick,
vector_count, vector_dim, payload_hash)`. Because `payload_hash` is the
SHA-256 of the payload, signing the prefix binds the payload too. The
writer never signs raw payload bytes.

### Signature-field layout (offset 70, budget 186 bytes)

`key_version` as a length-prefixed UTF-8 string (1-byte length, max 32
bytes) followed by the 64-byte Ed25519 signature. Maximum field size 97
bytes — inside the 186-byte budget with room to spare. `sig_len` is the
total field length; the R3.5 bound (≤186) and the R3.8 zero-padding rule
are unchanged.

### Key material

Keys live in the existing keystore (`.miniconcierge/keys`, 0o700; registry
`.miniconcierge/keys.json`, 0o600) with the existing version states. Key
families are per-tenant: the `key_id` IS the tenant id. Only ACTIVE keys
sign. ACTIVE and RETIRED keys verify (historical verification after
rotation). **REVOKED keys NEVER verify** — the design decides the policy
`key_model.py` leaves open. The writer signs via
`sign_payload_with_version()`; the `secret` parameter is never passed
and never used.

### Trusted-keys file

A TOML file mapping `key_version` → `{public_key_pem, tenant}`:

```toml
[alice-v1]
public_key_pem = '''-----BEGIN PUBLIC KEY-----
...
-----END PUBLIC KEY-----'''
tenant = "alice"
```

`public_key_pem` may be inline PEM or a path to a PEM file. The reader
accepts either a path to such a file or an in-memory mapping of the same
shape. The `trusted_keys` parameter keeps its current name and meaning
(a supplied trust set), and the fail-closed rule is preserved.

### Reader rules (v2)

- `trusted_keys=None` → `TUBZ_UNTRUSTED` (v2 never does a legacy
  integrity-only read — that is a v1-only behavior).
- Unknown `key_version` → `TUBZ_UNTRUSTED`.
- REVOKED key version → `TUBZ_UNTRUSTED`.
- Bad signature → `TUBZ_UNTRUSTED`.
- Malformed signature field (bad length, bad UTF-8) → `TUBZ_SIG_INVALID`.
- Tampered payload → `TUBZ_HASH_MISMATCH` (the v1 integrity check runs
  first, before any signature logic).
- Signing key missing / not ACTIVE → the writer raises before writing
  anything (no partial file).
- On success the handle carries `authenticated=True`,
  `integrity_only=False`, `key_version`, and `signer` (the key id /
  tenant).

### What counts as authentication

A valid Ed25519 signature over the canonical prefix by a key in the
trusted set whose version is ACTIVE or RETIRED (not REVOKED). What does
NOT count: the payload hash alone, the config fingerprint, the mere
presence of signature bytes (`has_signature`), the ledger hash-chain
alone, or any self-asserted metadata. A hash is not authentication.

### Timelessness — a v2 file carries no timestamp (MINIHDC-HARDEN-008, design §7.7)

A v2 file without its ledger entry carries no temporal claim: its age
is unknowable from the file alone, and no signed_at is written into
any v2 header — the crypto `signed_at` is the SIGNING time (when the
key operation ran), which for a reseal differs from the bundle's seal
time, and persisting it in the header would conflate two times. It
must NOT be backfilled into the header later without a format version
bump. The seal time of record is the `TUBZ_SEALED` ledger block's
`timestamp` (observation-time of the seal, design §4: `timestamp` is
defined as observation-time); the `bundles.registered_at` column
carries the registry-side registration time. A bare v2 file is
timeless — its temporal evidence lives in its `TUBZ_SEALED` block and
its bundles row, never in the file itself.

---

## File Structure Layout

```
+-------------------------------------------------------------------------+
| Header (Fixed 256 Bytes)                                                |
|   - Bytes 0-3: Magic Identifier ("MHTB")                                |
|   - Bytes 4-5: Version (u16, default=1)                                 |
|   - Bytes 6-21: UUID (16 raw binary bytes)                              |
|   - Bytes 22-29: Logical Clock Tick (u64 LE)                            |
|   - Bytes 30-33: Vector Count (u32 LE)                                  |
|   - Bytes 34-35: Vector Dimension (u16 LE, default=10240)               |
|   - Bytes 36-67: Payload SHA-256 Digest (32 bytes)                      |
|   - Bytes 68-69: Signature Length (u16 LE, always 0 in v1)              |
|   - Bytes 70-70+L: Reserved (always empty in v1)                        |
|   - Remaining: Padding (Zero-filled to byte offset 255)                 |
+-------------------------------------------------------------------------+
| Payload (Starts at Byte Offset 256)                                     |
|   - Vector 0: 160 x u64 LE words (1,280 bytes)                          |
|   - Vector 1: 160 x u64 LE words (1,280 bytes)                          |
|   - ...                                                                 |
|   - Vector N: 160 x u64 LE words (1,280 bytes)                          |
+-------------------------------------------------------------------------+
```

There is no footer and no expansion area: the file must be exactly
`256 + vector_count * 1280` bytes, and trailing bytes are rejected
(`TUBZ_LENGTH_MISMATCH`, R3.1).

---

## Field Specifications

| Byte Range | Field Name | Type | Description |
|---|---|---|---|
| `0..3` | `magic` | `4s` | Must equal `MHTB` (`0x4D, 0x48, 0x54, 0x42`). |
| `4..5` | `version` | `u16` | Binary layout version (`1`). |
| `6..21` | `uuid` | `16s` | 128-bit RFC 4122 binary UUID. |
| `22..29` | `tick` | `u64` | Monotonic logical-clock tick at creation. |
| `30..33` | `vector_count` | `u32` | Total number of hypervectors in payload. |
| `34..35` | `vector_dim` | `u16` | Hypervector dimensionality (10,240). |
| `36..67` | `payload_hash` | `32s` | SHA-256 digest of concatenated raw vector payload. |
| `68..69` | `sig_len` | `u16` | Byte length of the trailing signature field. Always `0` in v1 — the writer emits no signature. |
| `70..70+L` | `signature` | Bytes | Reserved. No signature mechanism exists in v1; these bytes are always absent. Do not interpret them as authenticity evidence. |
| `70+L..255`| `reserved` | Bytes | Zero-filled padding reserving 256 bytes total header. |

---

## Payload Format
- **Vector Size:** Each 10,240-bit vector is stored as 160 consecutive little-endian 64-bit unsigned integers (`u64`), occupying 1,280 bytes.
- **Alignment:** No padding gaps between vectors, no compression. Total payload size equals `vector_count * 1280` bytes.
- **Exact Length:** The file size must be exactly `256 + vector_count * 1280` bytes. A short file is rejected (`TUBZ_PAYLOAD_TRUNCATED`); a long file is rejected (`TUBZ_LENGTH_MISMATCH`).

---

## Write Strategy (atomic)
The writer stages the file under a temporary name in the same directory, fsyncs, then atomically replaces the destination (`os.replace`, R3.11). No partial file ever appears at the destination, and a failed write leaves any previous file intact.

---

## Checkpoint Gate C5 Enforcement
1. **Hash-Before-Load:** Loader computes payload SHA-256 digest prior to exposing vector slices. Mismatch triggers `C5_TUBZ_INTEGRITY_VIOLATION`.
2. **Trust Boundary:** v1 has no signature mechanism and performs no authentication. The header signature field is always empty. Supplying `trusted_keys` to `read_tubz` rejects the read with `TUBZ_UNTRUSTED`; the returned handle is always marked `authenticated = False`, `integrity_only = True`.
