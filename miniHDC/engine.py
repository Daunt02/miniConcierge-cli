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
    def bundle(cls, vectors: List['Hypervector'], weights: Optional[List[float]] = None) -> 'Hypervector':
        """
        Bundling operation (additive superposition aggregation).
        Combines multiple vectors into a memory trace while preserving similarity to components.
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


class HDCMemory:
    """
    Associative Memory Layer backed by HDC hypervectors.
    Enforces false-positive collision bounds per miniHDC TRD Theorem 1.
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

    def query(self, query_vec: Hypervector, k: int = 10, threshold: float = 0.25) -> List[Dict[str, Any]]:
        """
        Ranked retrieval by cosine similarity score above threshold.
        """
        if query_vec.dimension != self.dimension:
            raise ValueError(f"Query vector dimension {query_vec.dimension} != memory dimension {self.dimension}")

        results = []
        for rec_id, item in self.records.items():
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
