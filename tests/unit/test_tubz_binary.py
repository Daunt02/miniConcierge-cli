"""
Unit tests for binary TUBz serialization, snapshot deserialization, and MiniHDCStore.
"""

import os
import uuid

import pytest

from miniHDC.tubz import U64_PER_VECTOR, MiniHDCStore, read_tubz, write_tubz


def test_tubz_binary_roundtrip(tmp_path):
    bundle_uuid = uuid.uuid4()
    tick = 1001
    sample_vectors = [
        [i + j for i in range(U64_PER_VECTOR)]
        for j in range(5)
    ]

    out_file = str(tmp_path / "test_bundle.tubz")

    # 1. Write binary bundle
    written_path = write_tubz(
        bundle_uuid=bundle_uuid,
        tick=tick,
        vectors=sample_vectors,
        out_path=out_file,
    )

    assert os.path.exists(written_path)
    assert os.path.getsize(written_path) == 256 + (5 * 1280)

    # 2. Read binary bundle into a verified snapshot
    handle = read_tubz(written_path)

    assert handle.header.bundle_uuid == bundle_uuid
    assert handle.header.tick == tick
    assert handle.header.vector_count == 5
    assert handle.header.vector_dim == 10240

    # 3. Test O(1) vector lookups
    vec0 = handle.get_vector(0)
    assert len(vec0) == U64_PER_VECTOR
    assert vec0[0] == 0
    assert vec0[159] == 159

    vec4 = handle.get_vector(4)
    assert vec4[0] == 4
    assert vec4[159] == 163

    # Out of bounds check
    with pytest.raises(IndexError, match="INDEX_OUT_OF_BOUNDS"):
        handle.get_vector(5)

    handle.close()


def test_tubz_store_integration(tmp_path):
    store = MiniHDCStore.get_instance()
    store.clear()

    bundle_uuid = uuid.uuid4()
    sample_vectors = [[42] * U64_PER_VECTOR]
    out_file = str(tmp_path / "store_test.tubz")

    write_tubz(bundle_uuid=bundle_uuid, tick=50, vectors=sample_vectors, out_path=out_file)
    handle = read_tubz(out_file)

    store.add_bundle(str(bundle_uuid), handle)

    retrieved_vec = store.get_vector(str(bundle_uuid), 0)
    assert retrieved_vec[0] == 42

    bundles_list = store.list_bundles()
    assert len(bundles_list) == 1
    assert bundles_list[0]["uuid"] == str(bundle_uuid)

    store.clear()


def test_tubz_hash_mismatch(tmp_path):
    bundle_uuid = uuid.uuid4()
    sample_vectors = [[1] * U64_PER_VECTOR]
    out_file = str(tmp_path / "corrupt.tubz")

    write_tubz(bundle_uuid=bundle_uuid, tick=1, vectors=sample_vectors, out_path=out_file)

    # Corrupt payload byte
    with open(out_file, "r+b") as f:
        f.seek(260)
        f.write(b"\xFF")

    with pytest.raises(ValueError, match="TUBZ_HASH_MISMATCH"):
        read_tubz(out_file)
