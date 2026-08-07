"""
miniHDC Interop Layer
Handles FFI bindings to the C# SIMD-optimized miniHDC kernel via ctypes.
Provides safe fallbacks to pure Python simulation when the native binary is not present.
"""

import ctypes
import os
import sys
from typing import List, Optional, Tuple

# Configuration
DIMENSION = 10000

# Try to load the native C# shared library
_lib: Optional[ctypes.CDLL] = None
_lib_path: Optional[str] = None

# Search paths for the shared library
possible_names = ["miniHDC_kernel.dll", "libminiHDC_kernel.so", "libminiHDC_kernel.dylib"]
search_dirs = [
    os.path.dirname(os.path.abspath(__file__)),
    os.getcwd(),
    os.path.join(os.getcwd(), "bin"),
]

for name in possible_names:
    for d in search_dirs:
        path = os.path.join(d, name)
        if os.path.exists(path):
            try:
                _lib = ctypes.CDLL(path)
                _lib_path = path
                break
            except Exception:
                pass
    if _lib:
        break


# Define function signatures if library is loaded
if _lib:
    try:
        # void Bind(const uint8_t* a, const uint8_t* b, uint8_t* out, int32_t dimension);
        _lib.Bind.argtypes = [
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.c_int32
        ]
        _lib.Bind.restype = None

        # void Permute(const uint8_t* in_vec, uint8_t* out, int32_t dimension, int32_t shift);
        _lib.Permute.argtypes = [
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.c_int32,
            ctypes.c_int32
        ]
        _lib.Permute.restype = None

        # void Bundle(const uint8_t** inputs, const float* weights, uint8_t* out, int32_t num_vectors, int32_t dimension);
        _lib.Bundle.argtypes = [
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte)),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.c_int32,
            ctypes.c_int32
        ]
        _lib.Bundle.restype = None
    except AttributeError as e:
        # Invalid signatures or library structure
        _lib = None


def has_native_kernel() -> bool:
    """Returns True if the native C# SIMD-optimized kernel is loaded."""
    return _lib is not None


def get_kernel_path() -> Optional[str]:
    """Returns the loaded library path or None."""
    return _lib_path


# --- Python Fallback Implementations ---

def _fallback_bind(a: bytes, b: bytes) -> bytes:
    """Fallback binary XOR binding logic."""
    return bytes(x ^ y for x, y in zip(a, b))


def _fallback_permute(vec: bytes, shift: int) -> bytes:
    """Fallback cyclic permutation shift logic."""
    shift = shift % len(vec)
    if shift == 0:
        return vec
    return vec[shift:] + vec[:shift]


def _fallback_bundle(vectors: List[bytes], weights: List[float]) -> bytes:
    """Fallback majority bundling superposition logic."""
    if not vectors:
        return bytes([0] * DIMENSION)
    
    # Calculate weighted counts for each bit position
    dim = len(vectors[0])
    accumulator = [0.0] * dim
    
    for vec, weight in zip(vectors, weights):
        for idx in range(dim):
            # Map uint8 byte representation to a bipolar value representation (e.g. bits are bundled)
            # For strict byte-level bundling, we bundle the bits of the byte arrays.
            # However, for simplicity and alignment with Theorem 1 concentration bounds,
            # we do majority voting of the byte components (byte > 127 as 1, else -1).
            val = 1.0 if vec[idx] > 127 else -1.0
            accumulator[idx] += val * weight
            
    # Quantize back to binary 0/255 uint8 representation
    return bytes(255 if x >= 0 else 0 for x in accumulator)


# --- Public API Wrapper Routing ---

def bind_vectors(a: bytes, b: bytes) -> bytes:
    """Binds two 10k-dimension byte array hypervectors."""
    if len(a) != DIMENSION or len(b) != DIMENSION:
        raise ValueError(f"Vectors must be exactly {DIMENSION} bytes.")
        
    if _lib:
        out = (ctypes.c_ubyte * DIMENSION)()
        arr_a = (ctypes.c_ubyte * DIMENSION).from_buffer(bytearray(a))
        arr_b = (ctypes.c_ubyte * DIMENSION).from_buffer(bytearray(b))
        _lib.Bind(arr_a, arr_b, out, DIMENSION)
        return bytes(out)
    else:
        return _fallback_bind(a, b)


def permute_vector(vec: bytes, shift: int) -> bytes:
    """Permutes a 10k-dimension byte array hypervector by shift."""
    if len(vec) != DIMENSION:
        raise ValueError(f"Vector must be exactly {DIMENSION} bytes.")
        
    if _lib:
        out = (ctypes.c_ubyte * DIMENSION)()
        arr_in = (ctypes.c_ubyte * DIMENSION).from_buffer(bytearray(vec))
        _lib.Permute(arr_in, out, DIMENSION, shift)
        return bytes(out)
    else:
        return _fallback_permute(vec, shift)


def bundle_vectors(vectors: List[bytes], weights: Optional[List[float]] = None) -> bytes:
    """Bundles multiple 10k-dimension byte array hypervectors with weights."""
    if not vectors:
        raise ValueError("Cannot bundle empty vector list.")
    for vec in vectors:
        if len(vec) != DIMENSION:
            raise ValueError(f"All vectors must be exactly {DIMENSION} bytes.")
            
    if weights is None:
        weights = [1.0] * len(vectors)
    if len(vectors) != len(weights):
        raise ValueError("Number of vectors and weights must match.")
        
    if _lib:
        # Prepare inputs array pointer list
        input_buffers = [ (ctypes.c_ubyte * DIMENSION).from_buffer(bytearray(v)) for v in vectors ]
        inputs_type = ctypes.POINTER(ctypes.c_ubyte) * len(vectors)
        inputs_arr = inputs_type(*(ctypes.cast(b, ctypes.POINTER(ctypes.c_ubyte)) for b in input_buffers))
        
        weights_arr = (ctypes.c_float * len(weights))(*weights)
        out = (ctypes.c_ubyte * DIMENSION)()
        
        _lib.Bundle(inputs_arr, weights_arr, out, len(vectors), DIMENSION)
        return bytes(out)
    else:
        return _fallback_bundle(vectors, weights)
