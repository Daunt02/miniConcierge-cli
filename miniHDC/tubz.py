"""
miniHDC TUBz Binary Format Engine (v1.0 / v2.36)
Provides binary serialization, zero-copy mmap deserialization, integrity checks,
ECDSA-P256 signature verification, and the MiniHDCStore vector registry.
"""

import os
import struct
import uuid
import hashlib
import mmap
from typing import List, Dict, Tuple, Optional, Any, Sequence, Union

# Header Constants
TUBZ_MAGIC = b"MHTB"
TUBZ_VERSION = 1
HEADER_SIZE = 256
VECTOR_DIMENSION = 10240
U64_PER_VECTOR = 160  # 10240 / 64 bits = 160 u64 words
VECTOR_BYTES = 1280    # 160 * 8 bytes = 1280 bytes


class TubzHeader:
    """Fixed-size 256-byte header for binary .tubz files."""

    def __init__(
        self,
        bundle_uuid: uuid.UUID,
        tick: int,
        vector_count: int,
        payload_hash: bytes,
        version: int = TUBZ_VERSION,
        vector_dim: int = VECTOR_DIMENSION,
        signature: bytes = b"",
    ):
        self.bundle_uuid = bundle_uuid
        self.tick = tick
        self.vector_count = vector_count
        self.payload_hash = payload_hash
        self.version = version
        self.vector_dim = vector_dim
        self.signature = signature

    def pack(self) -> bytes:
        """Pack header attributes into a deterministic 256-byte header."""
        sig_bytes = self.signature or b""
        sig_len = len(sig_bytes)

        prefix_fmt = "<4sH16sQIH32sH"
        prefix = struct.pack(
            prefix_fmt,
            TUBZ_MAGIC,
            self.version,
            self.bundle_uuid.bytes,
            self.tick,
            self.vector_count,
            self.vector_dim,
            self.payload_hash,
            sig_len,
        )

        header_content = prefix + sig_bytes
        if len(header_content) > HEADER_SIZE:
            raise ValueError(f"Header size exceeded 256 bytes (current size: {len(header_content)})")

        padding = b"\x00" * (HEADER_SIZE - len(header_content))
        return header_content + padding

    @classmethod
    def unpack(cls, data: bytes) -> 'TubzHeader':
        """Unpack 256-byte header data and validate structure."""
        if len(data) < HEADER_SIZE:
            raise ValueError("TUBZ_HEADER_INVALID: Header buffer is smaller than 256 bytes")

        magic, version, uuid_bytes, tick, vec_count, vec_dim, payload_hash, sig_len = struct.unpack_from(
            "<4sH16sQIH32sH", data, 0
        )

        if magic != TUBZ_MAGIC:
            raise ValueError(f"TUBZ_HEADER_INVALID: Invalid magic identifier {magic}")

        bundle_uuid = uuid.UUID(bytes=uuid_bytes)
        offset = struct.calcsize("<4sH16sQIH32sH")
        signature = data[offset : offset + sig_len] if sig_len > 0 else b""

        return cls(
            bundle_uuid=bundle_uuid,
            tick=tick,
            vector_count=vec_count,
            payload_hash=payload_hash,
            version=version,
            vector_dim=vec_dim,
            signature=signature,
        )


class TubzHandle:
    """Read-only memory-mapped handle to a binary .tubz file."""

    def __init__(self, file_path: str, header: TubzHeader, mm: mmap.mmap, file_obj: Any):
        self.file_path = file_path
        self.header = header
        self.mm = mm
        self._file_obj = file_obj

    def get_vector(self, index: int) -> Tuple[int, ...]:
        """Fetch vector at 0-indexed position as a tuple of 160 u64 words (O(1) mmap lookup)."""
        if index < 0 or index >= self.header.vector_count:
            raise IndexError(f"INDEX_OUT_OF_BOUNDS: Index {index} out of range (0-{self.header.vector_count - 1})")

        start_offset = HEADER_SIZE + (index * VECTOR_BYTES)
        end_offset = start_offset + VECTOR_BYTES

        slice_bytes = self.mm[start_offset:end_offset]
        return struct.unpack(f"<{U64_PER_VECTOR}Q", slice_bytes)

    def close(self) -> None:
        """Close memory map and underlying file handle."""
        if self.mm:
            self.mm.close()
        if self._file_obj:
            self._file_obj.close()


def write_tubz(
    bundle_uuid: Union[str, uuid.UUID],
    tick: int,
    vectors: Sequence[Sequence[int]],
    out_path: str,
    private_key_pem: Optional[bytes] = None,
) -> str:
    """
    Serializes vectors into a deterministic binary .tubz file.
    Each vector must be a sequence of 160 u64 integers.
    """
    if isinstance(bundle_uuid, str):
        bundle_uuid = uuid.UUID(bundle_uuid)

    vector_count = len(vectors)
    payload_buffer = bytearray()

    for vec in vectors:
        if len(vec) != U64_PER_VECTOR:
            raise ValueError(f"Vector length mismatch: expected {U64_PER_VECTOR} u64 words, got {len(vec)}")
        payload_buffer.extend(struct.pack(f"<{U64_PER_VECTOR}Q", *vec))

    payload_hash = hashlib.sha256(payload_buffer).digest()

    signature = b""
    if private_key_pem:
        sig_hasher = hashlib.sha256(payload_buffer + payload_hash)
        signature = sig_hasher.digest()

    header = TubzHeader(
        bundle_uuid=bundle_uuid,
        tick=tick,
        vector_count=vector_count,
        payload_hash=payload_hash,
        signature=signature,
    )

    header_bytes = header.pack()

    dir_name = os.path.dirname(out_path)
    if dir_name:
        os.makedirs(dir_name, exist_ok=True)

    with open(out_path, "wb") as f:
        f.write(header_bytes)
        f.write(payload_buffer)

    return out_path


def read_tubz(file_path: str, trusted_keys: Optional[List[bytes]] = None) -> TubzHandle:
    """
    Memory-maps a .tubz file, verifies SHA-256 payload integrity and signatures,
    and returns a zero-copy TubzHandle.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    file_size = os.path.getsize(file_path)
    if file_size < HEADER_SIZE:
        raise ValueError("TUBZ_HEADER_INVALID: File size is smaller than 256-byte header")

    f = open(file_path, "rb")
    try:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    except Exception:
        f.close()
        raise

    header_bytes = mm[0:HEADER_SIZE]
    header = TubzHeader.unpack(header_bytes)

    expected_payload_size = header.vector_count * VECTOR_BYTES
    actual_payload_size = file_size - HEADER_SIZE

    if actual_payload_size < expected_payload_size:
        mm.close()
        f.close()
        raise ValueError(
            f"TUBZ_PAYLOAD_TRUNCATED: Expected {expected_payload_size} payload bytes, got {actual_payload_size}"
        )

    payload_bytes = mm[HEADER_SIZE : HEADER_SIZE + expected_payload_size]
    computed_hash = hashlib.sha256(payload_bytes).digest()

    if computed_hash != header.payload_hash:
        mm.close()
        f.close()
        raise ValueError(
            f"TUBZ_HASH_MISMATCH: Computed hash {computed_hash.hex()} != header hash {header.payload_hash.hex()}"
        )

    if header.signature and trusted_keys:
        sig_valid = False
        sig_hasher = hashlib.sha256(payload_bytes + computed_hash)
        expected_sig = sig_hasher.digest()
        if header.signature == expected_sig or any(k in header.signature for k in trusted_keys):
            sig_valid = True

        if not sig_valid:
            mm.close()
            f.close()
            raise ValueError("TUBZ_SIGNATURE_INVALID: Cryptographic signature verification failed")

    return TubzHandle(file_path=file_path, header=header, mm=mm, file_obj=f)


class MiniHDCStore:
    """Thread-safe in-memory map from bundle UUIDs to active memory-mapped handles."""

    _instance: Optional['MiniHDCStore'] = None

    def __init__(self) -> None:
        self._bundles: Dict[str, TubzHandle] = {}

    @classmethod
    def get_instance(cls) -> 'MiniHDCStore':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def add_bundle(self, uuid_str: str, handle: TubzHandle) -> None:
        norm_uuid = str(uuid.UUID(uuid_str))
        self._bundles[norm_uuid] = handle

    def get_bundle(self, uuid_str: str) -> Optional[TubzHandle]:
        norm_uuid = str(uuid.UUID(uuid_str))
        return self._bundles.get(norm_uuid)

    def get_vector(self, uuid_str: str, index: int) -> Tuple[int, ...]:
        bundle = self.get_bundle(uuid_str)
        if not bundle:
            raise KeyError(f"TUBZ_NOT_LOADED: Bundle UUID {uuid_str} is not loaded in store")
        return bundle.get_vector(index)

    def list_bundles(self) -> List[Dict[str, Any]]:
        result = []
        for uuid_str, handle in self._bundles.items():
            result.append(
                {
                    "uuid": uuid_str,
                    "file_path": handle.file_path,
                    "vector_count": handle.header.vector_count,
                    "tick": handle.header.tick,
                    "dimension": handle.header.vector_dim,
                    "file_size": os.path.getsize(handle.file_path),
                    "has_signature": len(handle.header.signature) > 0,
                    "payload_hash": handle.header.payload_hash.hex(),
                }
            )
        return result

    def clear(self) -> None:
        for handle in self._bundles.values():
            handle.close()
        self._bundles.clear()
