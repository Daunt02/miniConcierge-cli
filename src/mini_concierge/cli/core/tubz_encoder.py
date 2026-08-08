import hashlib
import random
import re
from typing import List

from mini_concierge.cli.core.prng import get_deterministic_bipolar_vector

def get_base_vector(token: str, d: int = 1024, use_xorshift: bool = False) -> List[int]:
    """Generates a deterministic bipolar base hypervector for a token."""
    if use_xorshift:
        return get_deterministic_bipolar_vector(token, d=d)
        
    sha = hashlib.sha256(token.encode('utf-8')).digest()
    seed_val = int.from_bytes(sha, byteorder='big')
    # Use a local Random instance to preserve determinism
    rng = random.Random(seed_val)
    return [rng.choice([-1, 1]) for _ in range(d)]

def permute(vector: List[int], shift: int) -> List[int]:
    """Performs a cyclic shift (permutation) on a hypervector."""
    d = len(vector)
    shift = shift % d
    if shift == 0:
        return list(vector)
    return vector[-shift:] + vector[:-shift]

def bind(v1: List[int], v2: List[int]) -> List[int]:
    """Binds two hypervectors using element-wise multiplication (XOR in bipolar)."""
    return [x * y for x, y in zip(v1, v2)]

def bundle(vectors: List[List[int]]) -> List[int]:
    """Superimposes multiple hypervectors via element-wise addition and thresholding."""
    if not vectors:
        return [0] * 1024
    d = len(vectors[0])
    sums = [0] * d
    for v in vectors:
        for i in range(d):
            sums[i] += v[i]
    return [1 if s >= 0 else -1 for s in sums]

def cosine_similarity(v1: List[int], v2: List[int]) -> float:
    """Computes cosine similarity between two bipolar hypervectors."""
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot_product = sum(x * y for x, y in zip(v1, v2))
    # Bipolar vectors always have norm = sqrt(d)
    d = len(v1)
    return dot_product / float(d)

def encode_text(text: str, n: int = 3, d: int = 1024) -> List[int]:
    """
    Tokenizes text, performs sliding window n-gram sequence permutation/binding,
    and returns a bundled document-level hypervector.
    """
    # Clean and tokenize
    words = re.findall(r'\b\w+\b', text.lower())
    if not words:
        return [0] * d
        
    # If the text is shorter than n, pad it with the last word
    while len(words) < n:
        words.append(words[-1] if words else "pad")
        
    n_gram_vectors = []
    for i in range(len(words) - n + 1):
        window = words[i : i + n]
        # Encode window sequence: rho^(n-1)(w_0) * ... * rho^0(w_{n-1})
        seq_vec = get_base_vector(window[-1], d)
        for k in range(n - 1):
            word = window[k]
            shift = n - 1 - k
            word_vec = get_base_vector(word, d)
            permuted_vec = permute(word_vec, shift)
            seq_vec = bind(seq_vec, permuted_vec)
        n_gram_vectors.append(seq_vec)
        
    return bundle(n_gram_vectors)
