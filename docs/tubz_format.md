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
