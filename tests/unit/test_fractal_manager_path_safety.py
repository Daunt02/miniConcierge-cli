"""
tests/unit/test_fractal_manager_path_safety.py — TUBZ-EXTRACTOR-PATH-SAFETY-001

Path-safety tests for cli.core.fractal_manager.extract_tubz.

extract_tubz now validates EVERY payload/ member (two-pass, ported M12
``assert_archive_safe`` / M04 ``canon_path`` semantics) after signature
verification and before writing any file.

Groups (per the slice definition in
missions/TUBZ-ECOSYSTEM-FOUNDATION-AUDIT-001, Deliverable 7):
  G1 — traversal battery: signed packs carrying malicious payload members
       are refused with a typed IntegrityError and zero bytes written.
  G2 — valid-pack regression: real corpus packs and freshly sealed packs
       extract identically under the fixed code and the pre-fix code
       recovered from git HEAD.
  G3 — ordering: a bad-signature traversal pack fails at signature
       verification, not at path validation.
(G4 — the M12 attack-battery mapping — is recorded in the slice receipt;
the extraction-applicable M12 cases are exactly the G1 tests below.)
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

from mini_concierge.cli.core.crypto import generate_keypair, sign_payload
from mini_concierge.cli.core.fractal_manager import extract_tubz, seal_worm_capsule
from mini_concierge.cli.exceptions import IntegrityError

REPO_ROOT = Path(__file__).resolve().parents[2]
FRACTAL_REL = "src/mini_concierge/cli/core/fractal_manager.py"

REG = 0o100644       # regular file, rw-r--r--
SYMLINK = 0o120777   # symlink, rwxrwxrwx
FIFO = 0o010644      # fifo / named pipe


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

@pytest.fixture()
def throwaway_keys(monkeypatch):
    """Point crypto.sign_payload/verify_payload at a throwaway Ed25519 pair."""
    priv_pem, pub_pem = generate_keypair()
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", priv_pem.decode())
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", pub_pem.decode())
    return priv_pem, pub_pem


def _craft_pack(path: Path, payload_members, *, sign: bool = True) -> Path:
    """Build a WORM-format pack mirroring seal_worm_capsule's manifest.

    payload_members: list of (member_name, data_bytes, unix_mode).
    The manifest signature covers json.dumps(manifest_without_signature,
    sort_keys=True), exactly as seal_worm_capsule constructs it, so a
    pack built here passes extract_tubz's signature verification.
    """
    manifest = {
        "version": "9.9.9-test",
        "geometry_hash": "0" * 64,
        "timestamp": "2026-01-01T00:00:00+00:00",
        "seal_algorithm": "Ed25519",
        "status": "SEALED_WORM",
        "hypervector_dimension": 1024,
        "hypervector_hash": "0" * 64,
        "sentinel_telemetry": {},
    }
    if sign:
        manifest["signature"] = sign_payload(
            json.dumps(manifest, sort_keys=True).encode("utf-8"))
    else:
        manifest["signature"] = "00" * 64  # well-formed hex, invalid signature
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("TUB_MANIFEST.json", json.dumps(manifest, indent=2))
        for name, data, mode in payload_members:
            zi = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            zi.create_system = 3
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = mode << 16
            zf.writestr(zi, data)
    return path


def _tree(root: Path):
    """(files->bytes, symlinks->target, dirs) snapshot of a directory tree."""
    files, links, dirs = {}, {}, set()
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            links[rel] = os.readlink(p)
        elif p.is_dir():
            dirs.add(rel)
        elif p.is_file():
            files[rel] = p.read_bytes()
    return files, links, dirs


def _load_original_fractal_manager(tmp_path: Path):
    """Import extract_tubz as of git HEAD (the pre-fix implementation)."""
    src = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "show", f"HEAD:{FRACTAL_REL}"],
        capture_output=True, text=True, check=True).stdout
    mod_path = tmp_path / "fractal_manager_original.py"
    mod_path.write_text(src, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(
        "fractal_manager_original", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# G1 — traversal battery (signed packs, malicious payload members)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("member,data,mode,code", [
    # classic zip-slip: escapes two levels above the destination
    ("payload/../../evil.txt", b"evil", REG, "PATH_TRAVERSAL"),
    # absolute remainder: dest / "/abs/path" would discard the destination
    ("payload//abs/path", b"evil", REG, "ABSOLUTE_PATH"),
    # backslash-masked traversal (backslash treated as a separator)
    ("payload/..\\..\\evil.txt", b"evil", REG, "PATH_TRAVERSAL"),
    # a '..' chain that would stay inside is still refused: M04 canon_path
    # rejects every '..' segment, and the port keeps that rule verbatim
    ("payload/sub/../evil.txt", b"evil", REG, "PATH_TRAVERSAL"),
    # symlink member pointing outside the destination
    ("payload/link", b"/etc/passwd", SYMLINK, "SYMLINK"),
    # special file (fifo) member
    ("payload/fifo", b"", FIFO, "SPECIAL_FILE"),
])
def test_g1_malicious_member_refused_zero_writes(
        tmp_path, throwaway_keys, member, data, mode, code):
    area = tmp_path / "area"
    dest = area / "a" / "b" / "dest"
    dest.mkdir(parents=True)
    (area / "sentinel.txt").write_bytes(b"keep")
    # A good member comes FIRST in the archive: if extraction were
    # single-pass it would be written before the malicious member is seen.
    pack = _craft_pack(tmp_path / "pack.tubz", [
        ("payload/good.txt", b"good", REG),
        (member, data, mode),
    ])
    abs_existed = Path("/abs/path").exists()
    before = _tree(area)
    with pytest.raises(IntegrityError) as excinfo:
        extract_tubz(str(pack), str(dest))
    assert f"[{code}]" in str(excinfo.value)
    # Two-pass guarantee: zero files written inside or outside the dest.
    assert _tree(area) == before
    assert list(dest.rglob("*")) == []
    assert Path("/abs/path").exists() == abs_existed


def test_g1_preexisting_symlink_escape_refused(tmp_path, throwaway_keys):
    """A member resolving through a pre-existing dest symlink is contained-checked."""
    dest = tmp_path / "dest"
    dest.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (dest / "inner").symlink_to(outside, target_is_directory=True)
    pack = _craft_pack(tmp_path / "pack.tubz", [
        ("payload/inner/evil.txt", b"evil", REG),
    ])
    with pytest.raises(IntegrityError) as excinfo:
        extract_tubz(str(pack), str(dest))
    assert "[CONTAINMENT]" in str(excinfo.value)
    assert list(outside.rglob("*")) == []


# --------------------------------------------------------------------------
# G2 — valid-pack regression (fixed code vs pre-fix code from git HEAD)
# --------------------------------------------------------------------------

def test_g2_corpus_packs_match_original(tmp_path, monkeypatch):
    """Real ZIP-v1 corpus packs extract byte-identically, before and after."""
    key_pub = REPO_ROOT / ".miniconcierge" / "keys" / "testkey1" / "public.pem"
    if not key_pub.exists():
        pytest.skip("testkey1 public key not present in this checkout")
    monkeypatch.delenv("MINICONCIERGE_PRIVATE_KEY_PEM", raising=False)
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", key_pub.read_text())
    original = _load_original_fractal_manager(tmp_path)
    for name in ("dummy_pack_v1.0.0.tubz", "dummy_pack_v2.0.0.tubz"):
        pack = REPO_ROOT / name
        if not pack.exists():
            pytest.skip(f"corpus pack {name} not present in this checkout")
        dest_new, dest_old = tmp_path / f"new_{name}", tmp_path / f"old_{name}"
        assert extract_tubz(str(pack), str(dest_new)) is True
        assert original.extract_tubz(str(pack), str(dest_old)) is True
        assert _tree(dest_new) == _tree(dest_old)
        # The repo-root copies of both packs carry this payload (the
        # mc-core-002 copies of the same filenames carry a different one).
        assert set(_tree(dest_new)[0]) == {
            "alpomega_intent.py", "malicious_intent.py", "test.txt"}


def test_g2_sealed_pack_roundtrip_matches_original(tmp_path, throwaway_keys):
    """Packs produced by the real seal path extract identically after the fix."""
    original = _load_original_fractal_manager(tmp_path)
    for label, files in (
        ("one", {"a.py": "print('a')\n"}),
        ("two", {"b.py": "pass\n", "sub/c.txt": "nested\n"}),
    ):
        src = tmp_path / f"src_{label}"
        for rel, text in files.items():
            f = src / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        pack = tmp_path / f"sealed_{label}.tubz"
        seal_worm_capsule(str(src), str(pack), "1.0.0")
        dest_new, dest_old = tmp_path / f"snew_{label}", tmp_path / f"sold_{label}"
        assert extract_tubz(str(pack), str(dest_new)) is True
        assert original.extract_tubz(str(pack), str(dest_old)) is True
        assert _tree(dest_new) == _tree(dest_old)


# --------------------------------------------------------------------------
# G3 — ordering: signature verification precedes path validation
# --------------------------------------------------------------------------

def test_g3_bad_signature_fails_at_signature_step(tmp_path, throwaway_keys):
    area = tmp_path / "area"
    dest = area / "dest"
    dest.mkdir(parents=True)
    pack = _craft_pack(tmp_path / "pack.tubz", [
        ("payload/../../evil.txt", b"evil", REG),
    ], sign=False)
    before = _tree(area)
    with pytest.raises(IntegrityError) as excinfo:
        extract_tubz(str(pack), str(dest))
    msg = str(excinfo.value)
    assert "signature mismatch" in msg
    assert "Unsafe payload member" not in msg
    assert _tree(area) == before
