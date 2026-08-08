import pytest
from mini_concierge.cli.core.tubz_encoder import (
    get_base_vector,
    permute,
    bind,
    bundle,
    cosine_similarity,
    encode_text
)

def test_deterministic_base_vector():
    v1 = get_base_vector("test_token")
    v2 = get_base_vector("test_token")
    v3 = get_base_vector("different_token")
    
    assert len(v1) == 1024
    assert all(x in (-1, 1) for x in v1)
    
    # Same token must yield identical hypervector
    assert v1 == v2
    
    # Different tokens must be quasi-orthogonal
    sim = cosine_similarity(v1, v3)
    assert abs(sim) < 0.15

def test_permutations_and_binding():
    v1 = get_base_vector("token_a")
    v2 = get_base_vector("token_b")
    
    # Test permutation properties
    v1_shifted = permute(v1, 1)
    assert len(v1_shifted) == 1024
    assert v1_shifted != v1
    # Shifting back should match
    assert permute(v1_shifted, -1) == v1
    
    # Test binding orthogonality
    bound = bind(v1, v2)
    assert abs(cosine_similarity(bound, v1)) < 0.15
    assert abs(cosine_similarity(bound, v2)) < 0.15

def test_bundling():
    v1 = get_base_vector("a")
    v2 = get_base_vector("b")
    v3 = get_base_vector("c")
    
    bundled = bundle([v1, v2, v3])
    assert len(bundled) == 1024
    assert all(x in (-1, 1) for x in bundled)
    
    # Bundled vector should have high similarity to its constituents
    assert cosine_similarity(bundled, v1) > 0.3
    assert cosine_similarity(bundled, v2) > 0.3
    assert cosine_similarity(bundled, v3) > 0.3

def test_encode_text_similarity():
    text = "Find top AI orchestration frameworks"
    v_doc = encode_text(text)
    
    # Encode a matching sequence "ai orchestration frameworks"
    # To check inclusion, we see if the subsequence is strongly matched
    sub = "ai orchestration frameworks"
    v_sub = encode_text(sub)
    
    sim = cosine_similarity(v_doc, v_sub)
    # The similarity of sub-n-grams to document vector should be significantly positive
    assert sim > 0.15
