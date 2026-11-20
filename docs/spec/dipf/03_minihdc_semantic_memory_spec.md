<!-- SUPERSESSION NOTICE — MINIHDC-HARDEN-002 / D6
     To be prepended to docs/spec/dipf/03_minihdc_semantic_memory_spec.md
     on a separately authorized application step. NOT applied by slice 002.
     This file is the notice text only; it is not a repo edit. -->

# SUPERSEDED — DO NOT CITE AS NORMATIVE

**Status:** SUPERSEDED as a specification by MINIHDC-HARDEN-002 / D6
(canonical: `docs/spec/dipf/03_dipf_minihdc_semantic_memory_spec.md`,
DIPF-SPEC-VOL-03). Retained for history only.

**Reason:** duplicate of the canonical semantic-memory specification, in
v1.0.0-beta form. Contains withdrawn claims (blanket associativity /
invertibility, two-vector majority, per-word rotation presented as the
permutation operator) and unimplemented formats (proto3 persistence,
HMAC signing) that contradict the implemented TUBZ v1 format and the
D2-corrected mathematics. See `missions/MINIHDC-HARDEN-001/002/
D6-SPEC-RECONCILIATION-NOTE.md` §4 for the full defect list (B1–B8).

**Canonical source:** `docs/spec/dipf/03_dipf_minihdc_semantic_memory_spec.md`
as amended by D2 (`D2-AMENDED-SPEC-VOL-03.md`, v1.1.0-draft).
# 03_minihdc_semantic_memory_spec.md
# miniHDC Semantic Memory Subsystem Specification
# Version: 1.0.0‑beta
# SPDX‑License‑Identifier: Apache‑2.0
# ----------------------------------------------------------------------
# 0.  Purpose & Scope
# ----------------------------------------------------------------------
`miniHDC` is the **hyperdimensional computing (HDC) engine** that
instantiates the *semantic memory substrate* for DIPF.  It encodes every
piece of raw signal into a **10 240‑bit hypervector** and performs
deterministic binding, superposition, and permutation operations to build
the `ContextVector` and the higher‑order `DossierVector`.

# 1.  Mathematical Foundations
# ----------------------------------------------------------------------
## 1.1  Hypervector Space
* Dimensionality `D = 10 240`.  
* Component set `H = {‑1, +1}` (binary bipolar).  
* Hypervectors are stored as **packed 64‑bit words** (160 words per vector).

## 1.2  Primitive Operators
| Symbol | Name                | Definition (bitwise)                              |
|--------|---------------------|----------------------------------------------------|
| `⊗`    | **Binding**         | `a ⊗ b = a XOR b` (bitwise XOR)                    |
| `⊕`    | **Superposition**   | `a ⊕ b = majority(a,b)` (bit‑wise majority vote)   |
| `Π`    | **Permutation**    | Circular left‑rotate by `r` bits (`r` ∈ ℕ)          |
| `Ψ`    | **Confidence‑Scale**| Map `c ∈ [0,1] → s ∈ {‑1,+1}` via `s = 2·⌈c⌉‑1`   |

*All operators are **associative** and **invertible** (`a ⊗ a = 0-vector`).*

## 1.3  Vector Binding Equation (DossierVector)
\[
V_{\text{Dossier}} = \operatorname{majority}\Bigg(\sum_{i=1}^{N}
  \big(D_i \;⊗\; C_i \;⊗\; Π^{t_i}(T_i) \;⊗\; Ψ(Conf_i)\big) \Bigg)
\]

* `D_i` – raw data hypervector (hash of source payload).  
* `C_i` – context hypervector (entity, location, domain).  
* `T_i` – temporal scalar (seconds since epoch) encoded as a permutation count.  
* `Conf_i` – confidence score (0‑1).  

# 2.  Encoding Pipelines
# ----------------------------------------------------------------------
## 2.1  Raw‑Signal → Hypervector (`EncodeSignal`)
```c
/**
 * EncodeSignal – deterministic raw‑to‑hypervector conversion.
 * Input: raw_bytes (uint8_t*)
 * Output: hv[160] (int8_t, values {‑1,+1})
 */
void EncodeSignal(const uint8_t *raw, size_t len, int8_t *hv) {
    // 1. SHA‑256 of raw → 256‑bit digest
    uint8_t digest[32];
    SHA256(raw, len, digest);

    // 2. Expand digest to D bits via XOR of PRNG stream
    uint64_t seed = *((uint64_t*)digest);
    for (int w=0; w<160; ++w) {
        uint64_t rnd = xorshift64star(seed + w);
        // bitwise parity defines +-1
        hv[w] = (__builtin_popcountll(rnd) % 2) ? +1 : -1;
    }
}
```

### 2.2  Context Vector Generation (`EncodeContext`)
* **Entity Hash** – deterministic `FNV‑1a` of the entity canonical name.  
* **Domain Hash** – same approach on domain string.  
* **Combination** – `C = EntityHash ⊗ DomainHash`.

### 2.3  Temporal Permutation (`EncodeTemporal`)
```c
uint64_t Permute(uint64_t vec[160], uint64_t t_seconds) {
    uint64_t r = t_seconds % D; // rotation amount
    // Perform left‑rotate on each 64‑bit word by r bits (mod 64)
    for (int i=0;i<160;++i) {
        uint64_t w = vec[i];
        vec[i] = (w << r) | (w >> (64 - r));
    }
    return 0;
}
```

### 2.4  Confidence Scaling (`ScaleConfidence`)
```c
inline int8_t ScaleConfidence(double conf) {
    return (conf >= 0.5) ? +1 : -1;
}
```

# 3.  Vector Operations Library (API)
# ----------------------------------------------------------------------
All functions are **thread‑safe** and **zero‑copy** (operate on pre‑allocated buffers).

| Function | Signature | Description |
|----------|-----------|-------------|
| `Bind` | `void Bind(const int8_t *a, const int8_t *b, int8_t *out)` | XOR binding of two hypervectors. |
| `Superpose` | `void Superpose(const int8_t *a, const int8_t *b, int8_t *out)` | Majority vote across two vectors. |
| `Permute` | `void Permute(const int8_t *src, uint64_t shift, int8_t *dst)` | Cyclic left‑rotate by `shift` bits. |
| `Scale` | `void Scale(const int8_t *src, double conf, int8_t *dst)` | Apply confidence scaling (`Ψ`). |
| `HashVector` | `void HashVector(const char *input, int8_t *out)` | Deterministic hypervector from arbitrary string (FNV‑1a → XOR‑fold). |

# 4.  Vector Persistence & Retrieval
# ----------------------------------------------------------------------
* **Format** – `proto3` message `HyperVector` (repeated `int64` fields).  
* **Compression** – Run‑length encode runs of identical bits; typical compression 30‑% on sparse vectors.  
* **Key‑Value Store** – `hypervec:<IntelligenceID>` → binary `HyperVector`.  
* **TTL** – Context vectors are **immutable**; they stay until `Expiration` timestamp of the parent object.

```proto
message HyperVector {
  repeated int64 packed_words = 1 [packed=true];
}
```

# 5.  Integration Points
# ----------------------------------------------------------------------
| Subsystem   | Interaction Mode | Data Flow |
|-------------|-----------------|-----------|
| **miniBuild** | Input (source) | Provides raw signal blobs + metadata to `EncodeSignal`. |
| **miniSLM**   | Input (context) | Consumes `ContextVector` for template filling; see §6. |
| **SENTINEL**  | Validation      | Verifies that `VectorDrift` ≤ `ΔVector ≤ 0.001` between plan generation and execution. |
| **CabDriver** | Transport        | Streams hypervectors over gRPC using `HyperVector` proto. |

# 6.  Determinism Guarantees
# ----------------------------------------------------------------------
1. **Fixed Random Seed** – Every deterministic PRNG is seeded with the SHA‑256 digest of the *raw signal*; no global RNG state.  
2. **Stateless Operators** – `Bind`, `Superpose`, `Permute` are pure functions.  
3. **Version‑locking** – `miniHDC` binary version included in `RuntimePlan` metadata; a mismatch causes SENTINEL `C4` rejection.

# 7.  Performance Benchmarks
# ----------------------------------------------------------------------
| Test                     | Hardware (CPU/GPU) | Avg Latency (µs) | Throughput (k vectors/s) |
|--------------------------|--------------------|------------------|--------------------------|
| `EncodeSignal` (1 KB)    | 2 vCPU, 8 GB RAM   | 18               | 55 k                     |
| `Bind` + `Superpose` (N=128) | 2 vCPU          | 31               | 32 k                     |
| `Permute` (shift=123)    | 2 vCPU             | 9                | 110 k                    |
| End‑to‑End `ContextVector` build (N=12 claims) | 2 vCPU | 210 | 4.8 k |

*All measurements are 95‑th percentile on a cold‑cache run.*

# 8.  Security Model
# ----------------------------------------------------------------------
* **Input Sanitisation** – Raw bytes are validated against a whitelist of allowed MIME types; binary executables are rejected.  
* **Hypervector Integrity** – Each vector is signed with **HMAC‑SHA‑256** using a per‑application key; signature stored alongside the vector.  
* **Access Control** – Retrieval requires the same RBAC scope as the original `IntelligenceObject`.  

# 9.  Failure & Recovery Strategies
# ----------------------------------------------------------------------
| Failure Type   | Detection Mechanism | Recovery Action |
|----------------|---------------------|------------------|
| **Hash Collision** | Conflict on `HyperVector` key (same ID, different payload) | Abort DAG, raise `HASH_COLLISION` to SENTINEL |
| **Vector Drift**   | Compare pre‑run vector hash vs stored hash (`ΔVector > 0.001`) | Re‑encode, checkpoint new vector, log drift event |
| **Memory Exhaustion** | OOM signal from OS | Swap to on‑disk `spilled_vectors` pool, continue after GC |
| **gRPC Stream Error** | `status != OK` on CabDriver transport | Retransmit up to 3 attempts, then fallback to HTTP 2 |

# 10.  API Specification (`miniHDC.proto`)
# ----------------------------------------------------------------------
```proto
syntax = "proto3";

package dipf.minihdc;

service MiniHDC {
  // Encode raw signal into hypervector.
  rpc EncodeSignal (EncodeRequest) returns (EncodeResponse);
  // Perform binding of two hypervectors.
  rpc Bind (BinaryOpRequest) returns (BinaryOpResponse);
  // Superpose (majority) of two vectors.
  rpc Superpose (BinaryOpRequest) returns (BinaryOpResponse);
  // Permute a vector by temporal shift.
  rpc Permute (PermuteRequest) returns (PermuteResponse);
  // Retrieve persisted vector by IntelligenceID.
  rpc GetVector (GetVectorRequest) returns (GetVectorResponse);
}

message EncodeRequest {
  string intelligence_id = 1;
  bytes raw_payload = 2;
}
message EncodeResponse {
  HyperVector hv = 1;
  string signature = 2;
}
message BinaryOpRequest {
  HyperVector a = 1;
  HyperVector b = 2;
}
message BinaryOpResponse {
  HyperVector result = 1;
}
message PermuteRequest {
  HyperVector src = 1;
  uint64 shift_bits = 2;
}
message PermuteResponse {
  HyperVector dst = 1;
}
message GetVectorRequest {
  string intelligence_id = 1;
}
message GetVectorResponse {
  HyperVector hv = 1;
}
message HyperVector {
  repeated int64 words = 1 [packed = true];
}
```

# 11.  Testing & Validation Suite
# ----------------------------------------------------------------------
* **Unit Tests** – 120 tests covering each primitive (binding, superposition, permutation).  
* **Property‑Based Tests** – `hypothesis` scripts verify associativity and involution properties for a million random vectors.  
* **Integration Test** – End‑to‑end encode → bind → superpose → retrieve pipeline, validated against pre‑computed golden vectors.  

# 12.  Appendices
# ----------------------------------------------------------------------
## A.  Reference Implementations (C++ AVX‑512)
* `src/encoding.cpp` – `EncodeSignal` implementation.  
* `src/ops_avx512.cpp` – vectorised XOR and majority using `_mm512_xor_epi32` and custom popcount.

## B.  Hypervector Visualisation (ASCII)
```
+1 +1 -1 +1 ... (10,240 bits)
```
A simple debug tool prints `+` for `+1`, `−` for `-1`.

---  
*End of 03_minihdc_semantic_memory_spec.md*  
