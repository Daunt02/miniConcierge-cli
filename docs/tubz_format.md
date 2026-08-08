# Binary TUBz File Format Specification (Mini-HDC-TUBz v1.0)

## Overview
The `.tubz` file format is a deterministic binary format engineered for high-dimensional computing (miniHDC) vector bundles. It replaces legacy inline JSON blobs with zero-copy memory-mapped binary vector storage, supporting fast $O(1)$ access, cryptographic integrity digests, and optional ECDSA-P256 signature validation.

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
|   - Bytes 68-69: Signature Length (u16 LE)                              |
|   - Bytes 70-70+L: Signature Payload Bytes                              |
|   - Remaining: Padding (Zero-filled to byte offset 255)                 |
+-------------------------------------------------------------------------+
| Payload (Starts at Byte Offset 256)                                     |
|   - Vector 0: 160 x u64 LE words (1,280 bytes)                          |
|   - Vector 1: 160 x u64 LE words (1,280 bytes)                          |
|   - ...                                                                 |
|   - Vector N: 160 x u64 LE words (1,280 bytes)                          |
+-------------------------------------------------------------------------+
| Reserved Footer (Optional zero-filled expansion area)                   |
+-------------------------------------------------------------------------+
```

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
| `68..69` | `sig_len` | `u16` | Byte length of trailing signature. |
| `70..70+L` | `signature` | Bytes | Optional ECDSA-P256 signature payload. |
| `70+L..255`| `reserved` | Bytes | Zero-filled padding reserving 256 bytes total header. |

---

## Payload Format
- **Vector Size:** Each 10,240-bit vector is stored as 160 consecutive little-endian 64-bit unsigned integers (`u64`), occupying 1,280 bytes.
- **Alignment:** No padding gaps between vectors, no compression. Total payload size equals `vector_count * 1280` bytes.

---

## Checkpoint Gate C5 Enforcement
1. **Hash-Before-Load:** Loader computes payload SHA-256 digest prior to exposing vector slices. Mismatch triggers `C5_TUBZ_INTEGRITY_VIOLATION`.
2. **Signature Verification:** Non-zero signature bytes are checked against public keys in `trusted_keys.toml`.
