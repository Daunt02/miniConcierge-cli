import pytest
from miniHDC.interop import (
    DIMENSION,
    bind_vectors,
    permute_vector,
    bundle_vectors,
    has_native_kernel
)

def test_has_native_kernel_bool():
    # Verify we can query if native kernel is loaded (should be False in pure python env)
    status = has_native_kernel()
    assert isinstance(status, bool)

def test_bind_fallback_parity():
    # Make dummy 10k-dimension byte arrays
    a = bytes([1] * DIMENSION)
    b = bytes([2] * DIMENSION)
    
    # Expected XOR output: 1 ^ 2 = 3
    res = bind_vectors(a, b)
    assert len(res) == DIMENSION
    assert all(x == 3 for x in res)

def test_bind_invalid_length():
    with pytest.raises(ValueError):
        bind_vectors(bytes([1] * 500), bytes([2] * DIMENSION))

def test_permute_fallback_parity():
    # Cyclic shift test
    # e.g. for shift=2: [0, 1, 2, ...] -> [2, 3, 4, ..., 0, 1]
    input_data = bytes(i % 256 for i in range(DIMENSION))
    shift = 5
    
    res = permute_vector(input_data, shift)
    assert len(res) == DIMENSION
    assert res[0] == input_data[5]
    assert res[-1] == input_data[4]

def test_permute_invalid_length():
    with pytest.raises(ValueError):
        permute_vector(bytes([1] * 999), 1)

def test_bundle_fallback_parity():
    # Test majority bundling superposition fallback logic
    v1 = bytes([255] * DIMENSION) # All +1
    v2 = bytes([0] * DIMENSION)   # All -1
    v3 = bytes([255] * DIMENSION) # All +1
    
    # Superposition: v1 + v2 + v3 = 1 - 1 + 1 = +1 => should result in 255
    res = bundle_vectors([v1, v2, v3])
    assert len(res) == DIMENSION
    assert all(x == 255 for x in res)

def test_bundle_invalid_length():
    with pytest.raises(ValueError):
        bundle_vectors([bytes([0] * 100)])
