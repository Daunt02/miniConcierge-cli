"""
miniSLM Encoder - Local Semantic Prompt & Content Encoding Engine
Produces deterministic normalized dense vectors from text inputs using
hash-projected token feature spaces per miniSLM FRD v1.0 & TRD v1.0/v2.0.
"""

import math
import hashlib
from typing import List, Optional
from miniHDC.engine import Hypervector


class SemanticEncoder:
    """
    Deterministic semantic encoder for prompt and text content.
    Maps text to a 10,000-dimension uint8 hypervector space.
    """

    def __init__(self, dimension: int = 10000, model_version: str = "miniSLM-3.0"):
        self.dimension = dimension
        self.model_version = model_version

    def encode(self, prompt: str, seed: Optional[int] = 42) -> bytes:
        """
        Encodes source prompt into a deterministic 10k-dimension uint8 vector (bytes).
        """
        if seed is None:
            seed = 42

        # Deterministic tokenization
        tokens = prompt.lower().split()
        if not tokens:
            tokens = [prompt.lower()]

        # Accumulate projection sign counts
        counts = [0.0] * self.dimension

        for token in tokens:
            # For each token, seed a deterministic hash value
            token_bytes = f"{self.model_version}:{seed}:{token}".encode("utf-8")
            # Feed the hash into a deterministic PRNG for projection
            # Let's derive 10000 projection bits (either +1 or -1) deterministically
            for chunk_idx in range((self.dimension + 31) // 32):
                chunk_seed = f"{token_bytes.hex()}:{chunk_idx}".encode("utf-8")
                h = hashlib.sha256(chunk_seed).digest()
                # Each byte in h provides 8 bits of projection values
                for byte_idx in range(len(h)):
                    b = h[byte_idx]
                    for bit_idx in range(8):
                        d = chunk_idx * 256 + byte_idx * 8 + bit_idx
                        if d < self.dimension:
                            # 1 if bit is set, else -1
                            bit_val = 1.0 if (b & (1 << bit_idx)) else -1.0
                            counts[d] += bit_val

        # Perform majority voting and pack into uint8 bytes (0 or 255)
        return bytes(255 if x >= 0 else 0 for x in counts)

