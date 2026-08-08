import pytest
from mini_concierge.cli.core.prng import Xorshift128Plus, get_deterministic_bipolar_vector

def test_xorshift128plus_reproducibility():
    """Verify that same seed produces identical sequences across instances."""
    seed = 0xDEADBEEF12345678
    p1 = Xorshift128Plus(seed)
    p2 = Xorshift128Plus(seed)
    
    seq1 = [p1.next_uint64() for _ in range(100)]
    seq2 = [p2.next_uint64() for _ in range(100)]
    
    assert seq1 == seq2
    assert len(set(seq1)) > 90  # High entropy

def test_deterministic_bipolar_vector():
    """Verify hypervector length, bipolar elements {-1, 1}, and strict determinism."""
    v1 = get_deterministic_bipolar_vector("concierge", d=1024)
    v2 = get_deterministic_bipolar_vector("concierge", d=1024)
    
    assert len(v1) == 1024
    assert v1 == v2
    assert set(v1).issubset({-1, 1})
    
    # Verify different tokens yield different vectors
    v3 = get_deterministic_bipolar_vector("different_token", d=1024)
    assert v1 != v3
