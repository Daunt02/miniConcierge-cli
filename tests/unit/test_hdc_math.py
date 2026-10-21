import math

import pytest

from miniHDC.engine import HDCMemory, Hypervector


def test_hypervector_creation_and_normalization():
    hv = Hypervector([3.0, 4.0])
    assert hv.dimension == 2
    norm = math.sqrt(sum(x * x for x in hv.data))
    assert pytest.approx(norm) == 1.0
    assert pytest.approx(hv.data[0]) == 0.6
    assert pytest.approx(hv.data[1]) == 0.8


def test_random_reproducibility():
    hv1 = Hypervector.random(dimension=1024, seed=42)
    hv2 = Hypervector.random(dimension=1024, seed=42)
    hv3 = Hypervector.random(dimension=1024, seed=99)

    assert hv1.data == hv2.data
    assert hv1.data != hv3.data
    assert hv1.dimension == 1024


def test_binding_and_similarity():
    hv_a = Hypervector.random(dimension=1024, seed=1)
    hv_b = Hypervector.random(dimension=1024, seed=2)

    bound = hv_a.bind(hv_b)
    assert bound.dimension == 1024
    # Bound vector is quasi-orthogonal to original vectors
    assert abs(hv_a.similarity(bound)) < 0.15
    assert abs(hv_b.similarity(bound)) < 0.15


def test_bundling():
    hv1 = Hypervector.random(dimension=1024, seed=10)
    hv2 = Hypervector.random(dimension=1024, seed=20)
    hv3 = Hypervector.random(dimension=1024, seed=30)

    bundled = Hypervector.bundle([hv1, hv2, hv3])
    assert bundled.dimension == 1024
    # Superposition preserves positive similarity to component vectors
    assert hv1.similarity(bundled) > 0.4
    assert hv2.similarity(bundled) > 0.4
    assert hv3.similarity(bundled) > 0.4


def test_quantization_roundtrip():
    hv = Hypervector.random(dimension=1024, seed=77)
    quantized, scale = hv.quantize_int8()
    assert len(quantized) == 1024
    assert all(isinstance(x, int) for x in quantized)

    reconstructed = Hypervector.dequantize_int8(quantized, scale)
    # Cosine similarity between original and reconstructed should be > 0.99
    sim = hv.similarity(reconstructed)
    assert sim > 0.99


def test_hdc_memory_operations():
    mem = HDCMemory(dimension=1024)
    v1 = Hypervector.random(dimension=1024, seed=100)
    v2 = Hypervector.random(dimension=1024, seed=200)

    mem.insert("doc-1", v1, {"category": "test"})
    mem.insert("doc-2", v2, {"category": "demo"})

    # Query with v1 should return doc-1 as top result
    results = mem.query(v1, k=5, threshold=0.1)
    assert len(results) >= 1
    assert results[0]["id"] == "doc-1"
    assert results[0]["score"] > 0.99

    # Collision probability check
    prob = mem.collision_probability(threshold=0.3)
    assert prob < 0.01
