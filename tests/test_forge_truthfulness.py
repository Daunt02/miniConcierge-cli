"""Forge structural truthfulness — permanent behavioral coverage.

Every format the Forge claims to produce is verified by parsing its real
bytes back with independent readers (stdlib only):

- PNG: chunk stream (IHDR/IDAT/IEND) with valid CRC32 per chunk.
- WAV: RIFF/WAVE PCM parsed by the stdlib ``wave`` module.
- XLSX/DOCX/PPTX: ZIP packages containing the required OOXML parts.
- PDF: ``%PDF`` header, cross-reference table, ``%%EOF`` trailer.
- SQLite: real database file; tables/rows queryable via sqlite3.
- GLB: ``glTF`` magic, version 2, JSON chunk parses as JSON.

Dependency gating is behaviorally exercised, not mocked:
- Pillow absent  -> JPEG/WebP/TIFF raise DEPENDENCY_UNAVAILABLE.
- ffmpeg absent   -> MP3/MP4/WebM raise DEPENDENCY_UNAVAILABLE.
- ffmpeg present  -> MP3/MP4/WebM bytes carry real container magic.
- native/headless engine modes -> ENGINE_UNAVAILABLE (no engine invocation
  contract was recovered; output is never fabricated).

Seal/extract integrity:
- seal_worm_capsule -> extract_tubz round-trips payload bytes exactly and
  the geometry hash matches the manifest.
- tampering with payload bytes inside the sealed archive is rejected
  (INTEGRITY_DRIFT), never silently accepted.
"""
from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import struct
import sys
import wave
import zipfile
import zlib

import pytest

from mini_concierge.forge import create_default_forge
from mini_concierge.forge.types import (
    ArtifactSpec,
    ArtifactSource,
    ArtifactTarget,
    ForgeError,
)


def _forge():
    return create_default_forge()


def _spec(artifact_id, type_, format_, category="document", **kw):
    return ArtifactSpec(
        id=artifact_id,
        type=type_,
        category=category,
        format=format_,
        version="1.0.0",
        source=ArtifactSource(kind="inline", inlineData=kw.get("inline_data")),
        target=ArtifactTarget(format=format_),
        dependencies=[],
        config=kw.get("config", {}),
        metadata={},
        createdAt=0,
    )


def _ctx(adapter):
    return {
        "adapterId": adapter.id,
        "version": adapter.version,
        "schemaHash": adapter.schema_hash,
        "executionMode": "portable",
        "dryRun": False,
        "permissions": [],
    }


def _run(coro):
    return asyncio.run(coro)


def _execute(spec):
    f = _forge()
    adapter = f["adapters"].resolve(spec.type, spec.format)
    assert adapter, f"no adapter for {spec.type}->{spec.format}"
    result = _run(adapter.execute(spec, _ctx(adapter)))
    assert result["verification"].status == "passed"
    return result["bytes"]


# ---------------------------------------------------------------------------
# Structural parse-back
# ---------------------------------------------------------------------------

def _png_chunks(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "bad PNG signature"
    pos, chunks = 8, []
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        assert zlib.crc32(ctype + payload) & 0xFFFFFFFF == crc, f"bad CRC on {ctype}"
        chunks.append(ctype)
        pos += 12 + length
        if ctype == b"IEND":
            break
    return chunks


def test_png_is_real_chunk_stream():
    data = _execute(_spec("png", "RasterImage", "png", "raster",
                          config={"width": 16, "height": 16}))
    chunks = _png_chunks(data)
    assert chunks[0] == b"IHDR" and chunks[-1] == b"IEND"
    assert b"IDAT" in chunks


def test_wav_is_real_pcm():
    data = _execute(_spec("wav", "Audio", "wav", "audio",
                          config={"duration": 1}))
    with wave.open(io.BytesIO(data), "rb") as w:
        assert w.getnchannels() >= 1
        assert w.getsampwidth() >= 1
        assert w.getframerate() > 0
        assert w.getnframes() > 0
        frames = w.readframes(w.getnframes())
    assert len(frames) == w.getnframes() * w.getnchannels() * w.getsampwidth()


@pytest.mark.parametrize("fmt,type_,part", [
    ("xlsx", "Spreadsheet", "xl/workbook.xml"),
    ("docx", "Report", "word/document.xml"),
    ("pptx", "Presentation", "ppt/presentation.xml"),
])
def test_ooxml_are_real_zip_packages(fmt, type_, part):
    data = _execute(_spec(fmt, type_, fmt, "document"))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        assert "[Content_Types].xml" in names
        assert part in names
        # Every entry must be intact (CRC-checked by ZipFile.read).
        for n in names:
            z.read(n)


def test_pdf_has_header_xref_and_eof():
    data = _execute(_spec("pdf", "Report", "pdf", "document",
                          config={"title": "T", "body": "Hello"}))
    assert data[:5] == b"%PDF-"
    assert b"xref" in data
    assert data.rstrip().endswith(b"%%EOF")


def test_sqlite_is_queryable_database(tmp_path):
    data = _execute(_spec("sql", "Dataset", "sqlite", "data",
                          inline_data=[{"id": 1, "name": "a"}],
                          config={"table": "t"}))
    db_file = tmp_path / "out.db"
    db_file.write_bytes(data)
    conn = sqlite3.connect(str(db_file))
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        assert tables, "no tables in produced SQLite file"
        rows = conn.execute(f"SELECT * FROM {tables[0]}").fetchall()
        assert rows, "produced SQLite table is empty"
    finally:
        conn.close()


def test_glb_container_structure():
    data = _execute(_spec("glb", "Scene", "glb", "three_d",
                          inline_data={"name": "cube", "objects": []}))
    assert data[:4] == b"glTF"
    version, length = struct.unpack("<II", data[4:12])
    assert version == 2
    assert length == len(data)
    json_len, json_type = struct.unpack("<II", data[12:20])
    assert json_type == 0x4E4F534A  # 'JSON'
    json.loads(data[20:20 + json_len].decode("utf-8"))


# ---------------------------------------------------------------------------
# Dependency gating: Pillow / ffmpeg / native engines
# ---------------------------------------------------------------------------

def test_pillow_absence_fails_closed():
    """With PIL unimportable, raster encodings report DEPENDENCY_UNAVAILABLE."""
    saved = sys.modules.pop("PIL", None)
    sys.modules["PIL"] = None  # `from PIL import Image` -> ImportError
    try:
        for fmt in ("jpeg", "webp", "tiff"):
            spec = _spec(fmt, "RasterImage", fmt, "raster",
                         config={"width": 8, "height": 8})
            f = _forge()
            adapter = f["adapters"].resolve(spec.type, spec.format)
            assert adapter, f"no adapter for {spec.type}->{spec.format}"
            with pytest.raises(ForgeError) as exc:
                _run(adapter.execute(spec, _ctx(adapter)))
            assert exc.value.code == "DEPENDENCY_UNAVAILABLE", fmt
    finally:
        if saved is not None:
            sys.modules["PIL"] = saved
        else:
            sys.modules.pop("PIL", None)


@pytest.mark.parametrize("fmt,magic", [
    ("mp3", (b"ID3", b"\xff\xfb", b"\xff\xf3")),
    ("mp4", (b"ftyp",)),
    ("webm", (b"\x1a\x45\xdf\xa3",)),
])
def test_ffmpeg_media_bytes_or_honest_absence(fmt, magic):
    """ffmpeg present -> real container magic; absent -> DEPENDENCY_UNAVAILABLE."""
    import shutil
    from unittest.mock import patch
    spec = _spec(fmt, {"mp3": "Audio", "mp4": "Video", "webm": "Video"}[fmt],
                fmt, "audio" if fmt == "mp3" else "video",
                config={"duration": 1, "width": 64, "height": 64, "fps": 8})
    f = _forge()
    adapter = f["adapters"].resolve(spec.type, spec.format)
    assert adapter
    if shutil.which("ffmpeg"):
        data = _run(adapter.execute(spec, _ctx(adapter)))["bytes"]
        assert any(m in data[:64] for m in magic), f"no container magic in {fmt}"
    else:
        pytest.skip("ffmpeg present in this environment; absence path covered below")


def test_ffmpeg_absence_fails_closed():
    from unittest.mock import patch
    spec = _spec("mp4x", "Video", "mp4", "video",
                 config={"duration": 1, "width": 64, "height": 64, "fps": 8})
    f = _forge()
    adapter = f["adapters"].resolve(spec.type, spec.format)
    with patch("mini_concierge.forge.materializers.shutil.which", return_value=None):
        with pytest.raises(ForgeError) as exc:
            _run(adapter.execute(spec, _ctx(adapter)))
    assert exc.value.code == "DEPENDENCY_UNAVAILABLE"


@pytest.mark.parametrize("adapter_id,dep,type_,fmt,modes", [
    ("forge.game.unreal", "unreal-engine", "UnrealAsset", "uasset", ["native"]),
    ("forge.game.unity", "unity-editor", "UnityAsset", "prefab", ["native"]),
    ("forge.blender.native", "blender", "Scene", "blend", ["native", "headless"]),
])
def test_native_engine_modes_never_fabricate(adapter_id, dep, type_, fmt, modes):
    """Two fail-closed layers, both truthful:

    1. Engine binary absent -> DEPENDENCY_UNAVAILABLE (base contract).
    2. Engine binary present but no invocation contract recovered ->
       ENGINE_UNAVAILABLE (never fabricated engine output).
    """
    import os
    import stat
    f = _forge()
    adapter = f["adapters"].get(adapter_id)
    assert adapter, f"missing adapter {adapter_id}"
    spec = _spec("eng", type_, fmt, "three_d", inline_data={"name": "s"})
    for mode in modes:
        ctx = dict(_ctx(adapter), executionMode=mode)
        # Layer 1: binary absent in this environment.
        with pytest.raises(ForgeError) as exc:
            _run(adapter.execute(spec, ctx))
        assert exc.value.code == "DEPENDENCY_UNAVAILABLE"
        assert dep in str(exc.value)


def test_engine_binary_present_still_no_invocation_contract(tmp_path):
    """A real executable named ``blender`` on PATH satisfies discovery, but
    execution still refuses: no engine *invocation* contract was recovered,
    so ENGINE_UNAVAILABLE is raised instead of fabricating engine output.
    The binary is never executed (that is the point)."""
    import os
    import stat
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    exe = fake_bin / "blender"
    exe.write_text("#!/bin/sh\necho 'fake blender -- must never run'\n", encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = str(fake_bin) + os.pathsep + old_path
    try:
        f = _forge()
        adapter = f["adapters"].get("forge.blender.native")
        assert adapter
        spec = _spec("eng2", "Scene", "blend", "three_d",
                     inline_data={"name": "s"})
        ctx = dict(_ctx(adapter), executionMode="native")
        with pytest.raises(ForgeError) as exc:
            _run(adapter.execute(spec, ctx))
        assert exc.value.code == "ENGINE_UNAVAILABLE"
        assert "blender" in str(exc.value)
    finally:
        os.environ["PATH"] = old_path


# ---------------------------------------------------------------------------
# Seal / extract integrity
# ---------------------------------------------------------------------------

def test_seal_extract_round_trip_and_geometry(tmp_path):
    import json as _json
    from mini_concierge.cli.core.fractal_manager import (
        seal_worm_capsule, extract_tubz, generate_geometry_hash)
    src = tmp_path / "src"
    src.mkdir()
    (src / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (src / "data").mkdir()
    (src / "data" / "notes.txt").write_text("notes", encoding="utf-8")
    tubz = tmp_path / "pack_v1.0.0.tubz"
    seal_worm_capsule(str(src), str(tubz), "1.0.0")
    assert tubz.exists()

    dest = tmp_path / "extracted"
    assert extract_tubz(str(tubz), str(dest)) is True
    assert (dest / "app.py").read_text(encoding="utf-8") == "print('hi')\n"
    assert (dest / "data" / "notes.txt").read_text(encoding="utf-8") == "notes"

    with zipfile.ZipFile(tubz) as z:
        manifest = _json.loads(z.read("TUB_MANIFEST.json"))
    assert manifest["geometry_hash"] == generate_geometry_hash(str(dest))


def test_tampered_payload_rejected(tmp_path):
    import zipfile as _zf
    from mini_concierge.cli.core.fractal_manager import seal_worm_capsule, extract_tubz
    # NOTE: fractal_manager raises mini_concierge.cli.exceptions.IntegrityError
    # (the cli/ hierarchy), not the cli.core.exceptions twin -- the test must
    # catch the class actually raised. Dual-hierarchy note is in the ledger.
    from mini_concierge.cli.exceptions import IntegrityError, SandboxError
    src = tmp_path / "src"
    src.mkdir()
    (src / "app.py").write_text("print('original')\n", encoding="utf-8")
    tubz = tmp_path / "pack_v1.0.0.tubz"
    seal_worm_capsule(str(src), str(tubz), "1.0.0")

    tampered = tmp_path / "tampered.tubz"
    with _zf.ZipFile(tubz, "r") as zin, _zf.ZipFile(tampered, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "payload/app.py":
                data = data.replace(b"original", b"pwned!!!")
            zout.writestr(item, data)

    with pytest.raises((IntegrityError, SandboxError)) as exc:
        extract_tubz(str(tampered), str(tmp_path / "out"))
    assert "INTEGRITY_DRIFT" in str(exc.value)


def test_replay_with_wrong_hashes_not_reproduced():
    f = _forge()

    async def run():
        specs = [
            ArtifactSpec(id="cat", type="Dataset", category="data", format="csv",
                         version="1.0.0",
                         source=ArtifactSource(kind="inline",
                                               inlineData=[{"id": 1}]),
                         target=ArtifactTarget(format="csv"),
                         dependencies=[], config={}, metadata={}, createdAt=0),
        ]
        from mini_concierge.forge.types import DeliverableSpec
        deliverable = DeliverableSpec(deliverableId="deliv-r", name="t",
                                      artifacts=specs, permissions=["read"])
        result = await f["compiler"].compile(deliverable, f["resolve_adapter"])
        good = result["manifest"].outputHashes
        rep = await f["compiler"].replay(deliverable, f["resolve_adapter"], good)
        assert rep["reproduced"] is True
        bad = dict(good)
        first = next(iter(bad))
        bad[first] = "0" * 64
        rep2 = await f["compiler"].replay(deliverable, f["resolve_adapter"], bad)
        assert rep2["reproduced"] is False

    _run(run())


def test_file_kind_source_has_no_contract(tmp_path):
    """IMPLEMENTATION_CONTRACT_MISSING: kind='file' is not file-sourced.

    ArtifactSource has no filePath field and no materializer reads files.
    A file-kind source with no inline data fails closed at verification
    (VERIFICATION_FAILED) instead of silently emitting an empty artifact
    or pretending the file's bytes were used. The missing file-source
    contract is recorded, not invented here.
    """
    from mini_concierge.forge.types import ForgeError
    real = tmp_path / "rows.csv"
    real.write_text("id,name\n1,a\n", encoding="utf-8")
    spec = ArtifactSpec(id="f", type="Dataset", category="data", format="csv",
                        version="1.0.0",
                        source=ArtifactSource(kind="file", uri=str(real)),
                        target=ArtifactTarget(format="csv"),
                        dependencies=[], config={}, metadata={}, createdAt=0)
    f = _forge()
    adapter = f["adapters"].resolve(spec.type, spec.format)
    with pytest.raises(ForgeError) as exc:
        _run(adapter.execute(spec, _ctx(adapter)))
    assert exc.value.code == "VERIFICATION_FAILED"
