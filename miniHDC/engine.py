"""
miniHDC Engine - Hyperdimensional Computing Core Module
Implements hypervector math, binding, bundling, similarity scoring,
int8 quantization, and associative memory capacity bounds per miniHDC TRD v1.0 & v2.0.
Pure Python implementation with optional NumPy acceleration.
"""

import math
import random
from typing import List, Dict, Tuple, Optional, Any, Sequence

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


class Hypervector:
    """
    Normalized dense hypervector representation in R^d space (default d=1024).
    """

    def __init__(self, data: Sequence[float], normalized: bool = False):
        if isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError(
                "Hypervector() does not accept bytes-like input: encoder "
                "bytes are HDC-ENCODED-BINARY and must be converted "
                "explicitly via encoded_bytes_to_bipolar() (D3 conversion "
                "contract) before constructing a dense Hypervector. "
                "Implicit cross-profile conversion is forbidden (D1 §0)."
            )
        self.data = [float(x) for x in data]
        self.dimension = len(self.data)
        if not normalized and self.dimension > 0:
            self.normalize()

    def normalize(self) -> 'Hypervector':
        norm = math.sqrt(sum(x * x for x in self.data))
        if norm > 1e-12:
            self.data = [x / norm for x in self.data]
        else:
            self.data = [0.0] * self.dimension
        return self

    @classmethod
    def random(cls, dimension: int = 1024, seed: Optional[int] = None) -> 'Hypervector':
        """Generate a random normalized hypervector from Gaussian distribution."""
        rng = random.Random(seed)
        # Box-Muller transform for standard Gaussian
        raw = []
        for _ in range(dimension):
            raw.append(rng.gauss(0.0, 1.0))
        return cls(raw)

    def bind(self, other: 'Hypervector') -> 'Hypervector':
        """
        Binding operation (multiplicative composition).
        Combines two hypervectors into a quasi-orthogonal composite symbol representation.
        """
        if self.dimension != other.dimension:
            raise ValueError(f"Dimension mismatch: {self.dimension} vs {other.dimension}")
        bound_data = [a * b for a, b in zip(self.data, other.data)]
        return Hypervector(bound_data)

    @classmethod
    def bundle(cls, vectors: List['Hypervector']) -> 'Hypervector':
        """
        Bundling / superposition (⊕) per DIPF-SPEC-VOL-03 §2.2 (v1.1.0-draft):
        component-wise majority vote, S_k = sign(Σ_i V_i,k).
        N MUST be odd — even-N majority is FORBIDDEN (tie BAN, ruled at
        002 acceptance); any zero coordinate sum raises (a tie). ⊕ is NOT
        associative under nesting and NOT invertible. The result is bipolar
        (±1 per coordinate, normalized by the constructor, hence one
        magnitude). The legacy additive superposition lives on as
        bundle_additive() — it is NOT ⊕ and must not be called bundling.
        """
        if not vectors:
            raise ValueError("Cannot bundle empty vector list.")
        dim = vectors[0].dimension
        for vec in vectors:
            if vec.dimension != dim:
                raise ValueError("All vectors in bundle must have matching dimensions.")
        n = len(vectors)
        if n % 2 == 0:
            raise ValueError(
                f"Majority vote requires an odd number of vectors (got {n}); "
                "even-N majority is forbidden (tie BAN, DIPF-SPEC-VOL-03 §2.2)."
            )

        signs = []
        for k in range(dim):
            s = 0.0
            for vec in vectors:
                s += vec.data[k]
            if s == 0.0:
                raise ValueError(
                    f"Majority vote tied at coordinate {k} (sum 0.0); "
                    "ties are forbidden (DIPF-SPEC-VOL-03 §2.2)."
                )
            signs.append(1.0 if s > 0 else -1.0)

        return cls(signs)

    # Documented alias: majority IS bundle (same classmethod object, one
    # implementation). Two spellings, no second semantics.
    majority = bundle

    @classmethod
    def bundle_additive(cls, vectors: List['Hypervector'], weights: Optional[List[float]] = None) -> 'Hypervector':
        """
        Additive superposition aggregation (the pre-003 bundle behavior,
        moved verbatim). Combines multiple vectors into a memory trace
        while preserving similarity to components. This is NOT the spec ⊕
        (majority vote) — it is a distinct operation with its own name so
        no caller can mistake it for ⊕.
        """
        if not vectors:
            raise ValueError("Cannot bundle empty vector list.")
        dim = vectors[0].dimension
        if weights is None:
            weights = [1.0] * len(vectors)

        summed = [0.0] * dim
        for vec, w in zip(vectors, weights):
            if vec.dimension != dim:
                raise ValueError("All vectors in bundle must have matching dimensions.")
            w_float = float(w)
            for i in range(dim):
                summed[i] += vec.data[i] * w_float

        return cls(summed)

    def permute(self, k: int) -> 'Hypervector':
        """
        Permutation (Π) per DIPF-SPEC-VOL-03 §2.3 (v1.1.0-draft): global
        circular left rotation of the coordinate sequence by k mod d —
        the coordinate at position p moves to position (p+k) mod d.
        Π^d is the identity; Π^-k inverts Π^k. This is NOT per-word
        rotation (Π_word), which is a different operator and must never
        be substituted for Π. Rotation is an isometry, so the result is
        returned unrenormalized (exact coordinate values preserved).
        """
        d = self.dimension
        if d == 0:
            return Hypervector([], normalized=True)
        k %= d
        if k == 0:
            return Hypervector(list(self.data), normalized=True)
        # new[q] = old[(q-k) mod d]: element at p lands at (p+k) mod d.
        rotated = self.data[-k:] + self.data[:-k]
        return Hypervector(rotated, normalized=True)

    def similarity(self, other: 'Hypervector') -> float:
        """Compute cosine similarity / inner product with another normalized hypervector."""
        if self.dimension != other.dimension:
            raise ValueError(f"Dimension mismatch: {self.dimension} vs {other.dimension}")
        return sum(a * b for a, b in zip(self.data, other.data))

    def quantize_int8(self) -> Tuple[List[int], float]:
        """
        Component-wise int8 quantization.
        Returns (quantized_int8_list, scale_factor).
        """
        max_abs = max((abs(x) for x in self.data), default=0.0)
        if max_abs < 1e-12:
            return [0] * self.dimension, 1.0
        scale = max_abs / 127.0
        quantized = []
        for x in self.data:
            val = int(round(x / scale))
            val = max(-128, min(127, val))
            quantized.append(val)
        return quantized, scale

    @classmethod
    def dequantize_int8(cls, quantized: Sequence[int], scale: float) -> 'Hypervector':
        """Reconstruct float hypervector from int8 quantization and scale."""
        data = [float(x) * scale for x in quantized]
        return cls(data, normalized=True)


def majority_vote(vectors: List[Hypervector]) -> Hypervector:
    """Function form of Hypervector.bundle — the spec ⊕ (majority vote)."""
    return Hypervector.bundle(vectors)


def permute(vector: Hypervector, k: int) -> Hypervector:
    """Function form of Hypervector.permute(k) — the spec Π (global rotation)."""
    return vector.permute(k)


def encoded_bytes_to_bipolar(packed) -> List[float]:
    """Explicit HDC-ENCODED-BINARY → bipolar float conversion (D3 R2).

    Maps byte 255 → +1.0, byte 0 → −1.0, one float per input byte, in
    order. Any byte outside {0, 255} raises ValueError (D3 R5 validation
    of values; the fixed-length rule is applied by
    encoded_bytes_to_bipolar_10240, not here, so this applies at any
    encoder dimension). Non-bytes-like input raises TypeError.
    Deterministic.

    This is the R2 core of the adopted D3 conversion (zero-pad 240 +
    bipolar, KAIROS-CALIBRATION-001 C2 adoption 2026-10-26). The 240-zero
    pad (R1) is NOT applied here: the pad migrates a vector to the
    HDC-BIPOLAR-10240 profile, and a consumer whose store is a different
    dimension (e.g. the adapter's 10,000-dim dense memory) must not
    receive padded coordinates. See 003-BUILD-RECEIPT.md (D-003-2).
    """
    if not isinstance(packed, (bytes, bytearray, memoryview)):
        raise TypeError(
            "encoded_bytes_to_bipolar() requires bytes-like input "
            f"(got {type(packed).__name__})."
        )
    data = bytes(packed)
    out = []
    for b in data:
        if b == 255:
            out.append(1.0)
        elif b == 0:
            out.append(-1.0)
        else:
            raise ValueError(
                f"Encoded byte outside {{0, 255}}: {b} (D3 R5)."
            )
    return out


def encoded_bytes_to_bipolar_10240(packed) -> List[float]:
    """Full D3 conversion (R1+R2+R5): HDC-ENCODED-BINARY → HDC-BIPOLAR-10240.

    Input MUST be exactly 10,000 bytes, each ∈ {0, 255} (else ValueError).
    Output is exactly 10,240 floats: the first 10,000 are the bipolar map
    of the input, the last 240 are 0.0 (zero-pad, R1). Deterministic.
    There is no reverse conversion (D3 §4). A stored record produced by
    this conversion MUST name the transform ("zero-pad 240 + bipolar",
    D3 R6) in its provenance.
    """
    if not isinstance(packed, (bytes, bytearray, memoryview)):
        raise TypeError(
            "encoded_bytes_to_bipolar_10240() requires bytes-like input "
            f"(got {type(packed).__name__})."
        )
    data = bytes(packed)
    if len(data) != 10000:
        raise ValueError(
            f"D3 conversion requires exactly 10,000 bytes (got {len(data)})."
        )
    return encoded_bytes_to_bipolar(data) + [0.0] * 240


class HDCMemory:
    """
    Associative Memory Layer backed by HDC hypervectors.
    Enforces false-positive collision bounds per miniHDC TRD Theorem 1.

    MINIHDC-HARDEN-006 (design G5): this memory is a rebuildable cache
    over the durable SQLite records table, never the authority. The
    adapter rebuilds it from records at startup (tombstones excluded);
    a cache loss is recovered by rebuilding, never by re-deriving
    state from memory. Query results are deep-copied at the registry
    boundary (OF-004-4), not inside this engine.
    """

    def __init__(self, dimension: int = 1024):
        self.dimension = dimension
        self.records: Dict[str, Dict[str, Any]] = {}

    def insert(self, record_id: str, vector: Hypervector, metadata: Optional[Dict[str, Any]] = None) -> bool:
        if vector.dimension != self.dimension:
            raise ValueError(f"Vector dimension {vector.dimension} does not match memory dimension {self.dimension}")
        self.records[record_id] = {
            "vector": vector,
            "metadata": metadata or {}
        }
        return True

    def query(self, query_vec: Hypervector, k: int = 10, threshold: float = 0.25, namespace: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Ranked retrieval by cosine similarity score above threshold.

        Namespace filtering (MINIHDC-HARDEN-004 / D-004-1) happens DURING
        candidate selection: records whose metadata namespace does not
        match are excluded before ranking and truncation, so a namespace
        query can never return zero results merely because higher-ranked
        records belong to other namespaces. namespace=None (default)
        disables filtering; existing callers are unaffected.
        """
        if query_vec.dimension != self.dimension:
            raise ValueError(f"Query vector dimension {query_vec.dimension} != memory dimension {self.dimension}")

        results = []
        for rec_id, item in self.records.items():
            if namespace is not None:
                item_ns = (item.get("metadata") or {}).get("namespace", "default")
                if item_ns != namespace:
                    continue
            score = query_vec.similarity(item["vector"])
            if score >= threshold:
                results.append({
                    "id": rec_id,
                    "score": score,
                    "metadata": item["metadata"]
                })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:k]

    def collision_probability(self, threshold: float) -> float:
        """
        Upper bound on false positive collision risk for N items at threshold tau (Theorem 1).
        P_collision <= 2 * N * exp(-d * tau^2 / 2)
        """
        n = len(self.records)
        if n == 0:
            return 0.0
        exponent = -0.5 * self.dimension * (threshold ** 2)
        bound = 2.0 * n * math.exp(exponent)
        return min(1.0, bound)
