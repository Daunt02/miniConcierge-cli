"""C4 vacuous-pass fix — verification tests for `pack verify`.

Maps to C4-VACUOUS-PASS-FIX-PROPOSAL-2026-11-11.md:
  conditions I / M / V / E / S (section 2),
  failure shapes (section 3),
  negative/adversarial tests N-1..N-10 (section 4),
  acceptance criteria AC-C4L-1..AC-C4L-11 (section 6).

Notes on the mapping:
  - N-6 as written in the proposal expects `pack verify --all` to be a usage
    error. The executor chose the `--all` implementation for the invocation
    form (proposal section 1: the choice is the executor's), so `--all` is
    now the VALID form. The usage-error control is therefore demonstrated by
    an unknown option (test_n6_unknown_option_usage_error) and by the
    missing-argument case (test_n7_missing_version_argument); see the C4
    receipt for the recorded reasoning.
  - Condition I and N-3 exercise the same tampering operation (stored
    manifest hash altered); both are asserted as separate tests for explicit
    mapping.
  - Condition M and N-4 likewise share the payload-tampering operation.
  - The workflow step (condition E / N-8) is exercised via CliRunner with a
    monkeypatched PACK_SET, plus the real repo pack set
    (test_repo_pack_set_verifies) which runs the exact `--all` form the
    workflow invokes, from the repository root.
"""

import json
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from typer.testing import CliRunner

from mini_concierge.cli.commands import pack as pack_mod
from mini_concierge.cli.commands.pack import app as pack_app
from mini_concierge.cli.core.fractal_manager import seal_worm_capsule

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_FILE = REPO_ROOT / ".github" / "workflows" / "pack-verification.yml"

runner = CliRunner()


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def keypair_env(monkeypatch):
    """Fresh Ed25519 keypair delivered via env, as seal/verify resolve keys."""
    priv = Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", priv_pem)
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", pub_pem)
    return {"private": priv_pem, "public": pub_pem}


def _seal(tmp_path, version, files=None):
    """Seal a source dir into a .tubz; return (tubz_path, manifest_hash)."""
    src = tmp_path / f"src-{version}"
    src.mkdir(parents=True, exist_ok=True)
    for name, content in (files if files is not None else {"hello.txt": "hello pack\n", "data.txt": "payload data 123\n"}).items():
        target = src / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    tubz_path = tmp_path / f"pack-{version}.tubz"
    manifest = seal_worm_capsule(str(src), str(tubz_path), version)
    return tubz_path, manifest["geometry_hash"]


def _read_manifest(tubz_path):
    with zipfile.ZipFile(tubz_path, "r") as zipf:
        return json.loads(zipf.read("TUB_MANIFEST.json"))


def _rewrite_zip(tubz_path, mutate):
    """Rewrite a .tubz in place, applying mutate(name, data) -> (name, data|None)."""
    with zipfile.ZipFile(tubz_path, "r") as zin:
        entries = [(info, zin.read(info.filename)) for info in zin.infolist()]
    with zipfile.ZipFile(tubz_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for info, data in entries:
            out = mutate(info.filename, data)
            if out is None:
                continue
            name, new_data = out
            zout.writestr(name, new_data)


def _tamper_payload(tubz_path, new_content="TAMPERED PAYLOAD\n"):
    """Modify one payload file inside the sealed capsule (manifest untouched)."""
    def mutate(name, data):
        if name.startswith("payload/") and name.endswith(".txt"):
            return name, new_content.encode("utf-8")
        return name, data
    _rewrite_zip(tubz_path, mutate)


def _tamper_manifest_hash(tubz_path, new_hash):
    """Alter the stored manifest geometry_hash (signature now stale)."""
    def mutate(name, data):
        if name == "TUB_MANIFEST.json":
            manifest = json.loads(data)
            manifest["geometry_hash"] = new_hash
            return name, json.dumps(manifest, indent=2).encode("utf-8")
        return name, data
    _rewrite_zip(tubz_path, mutate)


def _drop_manifest_field(tubz_path, field):
    def mutate(name, data):
        if name == "TUB_MANIFEST.json":
            manifest = json.loads(data)
            manifest.pop(field, None)
            return name, json.dumps(manifest, indent=2).encode("utf-8")
        return name, data
    _rewrite_zip(tubz_path, mutate)


def _break_manifest_json(tubz_path):
    def mutate(name, data):
        if name == "TUB_MANIFEST.json":
            return name, b"{not json"
        return name, data
    _rewrite_zip(tubz_path, mutate)


def _strip_manifest(tubz_path):
    def mutate(name, data):
        if name == "TUB_MANIFEST.json":
            return None
        return name, data
    _rewrite_zip(tubz_path, mutate)


def _invoke(args):
    # pack_app is the `pack` Typer group; the subcommand name comes first.
    return runner.invoke(pack_app, ["verify", *args])


# ---------------------------------------------------------------------------
# Five-condition mapping (proposal section 2)
# ---------------------------------------------------------------------------


def test_condition_V_valid_pack_passes(tmp_path, keypair_env, monkeypatch):
    """V: valid package passes (exit 0, matching hashes printed)."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9", "--manifest-hash", manifest_hash])
    assert res.exit_code == 0, res.output
    assert "[OK]" in res.output
    assert manifest_hash in res.output


def test_condition_V_valid_pack_passes_without_expected_hash(tmp_path, keypair_env, monkeypatch):
    """V: valid package passes with no --manifest-hash (stored hash is the expectation)."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9"])
    assert res.exit_code == 0, res.output
    assert "[OK]" in res.output
    assert manifest_hash in res.output


def test_condition_I_corrupted_stored_hash_fails(tmp_path, keypair_env, monkeypatch):
    """I: invalid package fails — stored manifest hash corrupted, exit 1, both hashes printed."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    _tamper_manifest_hash(tubz_path, "0" * 64)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9", "--manifest-hash", manifest_hash])
    assert res.exit_code == 1, res.output
    assert "[OK]" not in res.output
    assert manifest_hash in res.output  # expected hash printed
    assert "0" * 64 in res.output  # corrupted stored hash printed


def test_condition_M_modified_payload_fails(tmp_path, keypair_env, monkeypatch):
    """M: modified package fails — payload modified after sealing, exit 1, before/after hashes."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    _tamper_payload(tubz_path)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9", "--manifest-hash", manifest_hash])
    assert res.exit_code == 1, res.output
    assert "[OK]" not in res.output
    assert manifest_hash in res.output  # stored (before) hash printed
    assert "INTEGRITY_DRIFT" in res.output


def test_condition_E_workflow_step_propagates(tmp_path, keypair_env, monkeypatch):
    """E: the workflow step (`pack verify --all`) exits 0 on a valid pack and nonzero on an invalid one."""
    valid_path, _ = _seal(tmp_path, "9.9.9")
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(valid_path))])
    res_ok = _invoke(["--all"])
    assert res_ok.exit_code == 0, res_ok.output
    assert "[OK]" in res_ok.output

    bad_path, _ = _seal(tmp_path, "8.8.8")
    _tamper_payload(bad_path)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("8.8.8", str(bad_path))])
    res_bad = _invoke(["--all"])
    assert res_bad.exit_code == 1, res_bad.output
    assert "[OK]" not in res_bad.output
    assert "FAILED" in res_bad.output


def test_condition_S_no_success_substitution_and_usage_error(tmp_path, keypair_env, monkeypatch):
    """S: static audit finds no mask; a usage-error invocation exits 2 with no success message."""
    text = WORKFLOW_FILE.read_text(encoding="utf-8")
    for pattern in ("|| echo", "|| true", "|| :", "continue-on-error"):
        assert pattern not in text, f"mask pattern still present in workflow: {pattern}"
    res = _invoke([])
    assert res.exit_code == 2, res.output
    assert "[OK]" not in res.output


# ---------------------------------------------------------------------------
# Negative / adversarial tests N-1..N-10 (proposal section 4)
# ---------------------------------------------------------------------------


def test_N1_nonexistent_version(tmp_path, keypair_env, monkeypatch):
    """N-1: verify a nonexistent version -> exit 1, 'Pack not found', no [OK]."""
    res = _invoke(["does-not-exist-9.9.9"])
    assert res.exit_code == 1, res.output
    assert "Pack not found" in res.output
    assert "[OK]" not in res.output


def test_N2_empty_pack_fails(tmp_path, keypair_env, monkeypatch):
    """N-2: verify an empty pack (zero payload files) -> exit 1, 'empty', no [OK]."""
    tubz_path, _ = _seal(tmp_path, "9.9.9", files={})
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9"])
    assert res.exit_code == 1, res.output
    assert "empty" in res.output.lower()
    assert "[OK]" not in res.output


def test_N3_tampered_manifest_hash_field(tmp_path, keypair_env, monkeypatch):
    """N-3: tampered manifest hash field -> exit 1, mismatch with both hashes printed."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    _tamper_manifest_hash(tubz_path, "f" * 64)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9", "--manifest-hash", manifest_hash])
    assert res.exit_code == 1, res.output
    assert "[OK]" not in res.output
    assert manifest_hash in res.output
    assert "f" * 64 in res.output


def test_N4_tampered_payload_fails(tmp_path, keypair_env, monkeypatch):
    """N-4: tampered payload (modified after sealing) -> exit 1, mismatch, no [OK]."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    _tamper_payload(tubz_path)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9", "--manifest-hash", manifest_hash])
    assert res.exit_code == 1, res.output
    assert "[OK]" not in res.output
    assert manifest_hash in res.output


def test_N5_wrong_manifest_hash(tmp_path, keypair_env, monkeypatch):
    """N-5: wrong --manifest-hash -> exit 1, mismatch with both hashes printed."""
    tubz_path, manifest_hash = _seal(tmp_path, "9.9.9")
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9", "--manifest-hash", "a" * 64])
    assert res.exit_code == 1, res.output
    assert "[OK]" not in res.output
    assert "a" * 64 in res.output
    assert manifest_hash in res.output


def test_N6_unknown_option_usage_error(tmp_path, keypair_env, monkeypatch):
    """N-6 (adapted): the proposal's old `--all` usage-error case is superseded
    because `--all` is now the valid invocation form. The usage-error control
    is therefore an unknown option -> exit 2, no [OK], no success message."""
    res = _invoke(["9.9.9", "--bogus-option"])
    assert res.exit_code == 2, res.output
    assert "[OK]" not in res.output


def test_N7_missing_version_argument(tmp_path, keypair_env, monkeypatch):
    """N-7: `pack verify` with no version -> usage error, exit 2, no [OK]."""
    res = _invoke([])
    assert res.exit_code == 2, res.output
    assert "[OK]" not in res.output


def test_N8_workflow_negative_control(tmp_path, keypair_env, monkeypatch):
    """N-8: the workflow's verify step as written, run against a tampered
    fixture -> step exits nonzero, no success message emitted."""
    bad_path, _ = _seal(tmp_path, "8.8.8")
    _tamper_payload(bad_path)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("8.8.8", str(bad_path))])
    res = _invoke(["--all"])
    assert res.exit_code == 1, res.output
    assert "[OK]" not in res.output
    assert "FAILED" in res.output


def test_N9_all_with_one_invalid_pack_fails(tmp_path, keypair_env, monkeypatch):
    """N-9: --all over a set with one valid and one tampered pack -> exit 1,
    the failing pack named, no whole-run [OK]. The passing pack's own [OK]
    evidence line is truthful per-pack evidence (not a whole-run success
    claim); the run fails and the FAILED summary names the bad pack."""
    good_path, _ = _seal(tmp_path, "9.9.9")
    bad_path, _ = _seal(tmp_path, "8.8.8")
    _tamper_payload(bad_path)
    monkeypatch.setattr(
        pack_mod, "PACK_SET", [("9.9.9", str(good_path)), ("8.8.8", str(bad_path))]
    )
    res = _invoke(["--all"])
    assert res.exit_code == 1, res.output
    assert "[OK] All" not in res.output
    assert "[OK] Hash verified for 9.9.9" in res.output
    assert "8.8.8" in res.output
    assert "FAILED" in res.output


def test_N10_static_audit_no_mask():
    """N-10: static audit of the workflow file — zero mask matches."""
    text = WORKFLOW_FILE.read_text(encoding="utf-8")
    for pattern in ("|| echo", "|| true", "|| :", "continue-on-error"):
        assert pattern not in text, f"mask pattern still present in workflow: {pattern}"
    assert "pack verify --all" in text
    assert "||" not in text.split("Verify All Prompt Packs", 1)[1]


# ---------------------------------------------------------------------------
# Failure shapes (proposal section 3) — malformed variants
# ---------------------------------------------------------------------------


def test_malformed_manifest_missing_hash_field(tmp_path, keypair_env, monkeypatch):
    """Malformed: manifest geometry_hash field missing -> exit 1, defect named."""
    tubz_path, _ = _seal(tmp_path, "9.9.9")
    _drop_manifest_field(tubz_path, "geometry_hash")
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9"])
    assert res.exit_code == 1, res.output
    assert "Malformed manifest" in res.output
    assert "geometry_hash" in res.output
    assert "[OK]" not in res.output


def test_malformed_manifest_unparseable(tmp_path, keypair_env, monkeypatch):
    """Malformed: manifest unparseable -> exit 1, defect named."""
    tubz_path, _ = _seal(tmp_path, "9.9.9")
    _break_manifest_json(tubz_path)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9"])
    assert res.exit_code == 1, res.output
    assert "Malformed manifest" in res.output
    assert "[OK]" not in res.output


def test_malformed_manifest_missing_file(tmp_path, keypair_env, monkeypatch):
    """Malformed: capsule without TUB_MANIFEST.json -> exit 1, defect named."""
    tubz_path, _ = _seal(tmp_path, "9.9.9")
    _strip_manifest(tubz_path)
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9"])
    assert res.exit_code == 1, res.output
    assert "Malformed manifest" in res.output
    assert "[OK]" not in res.output


def test_version_label_mismatch(tmp_path, keypair_env, monkeypatch):
    """Malformed: manifest version label differs from the requested version -> exit 1."""
    tubz_path, _ = _seal(tmp_path, "8.8.8")
    monkeypatch.setattr(pack_mod, "PACK_SET", [("9.9.9", str(tubz_path))])
    res = _invoke(["9.9.9"])
    assert res.exit_code == 1, res.output
    assert "version label mismatch" in res.output
    assert "[OK]" not in res.output


def test_all_flag_conflicts_with_version(tmp_path, keypair_env, monkeypatch):
    """Usage error: --all combined with a version argument -> exit 2."""
    res = _invoke(["9.9.9", "--all"])
    assert res.exit_code == 2, res.output
    assert "[OK]" not in res.output


def test_all_flag_conflicts_with_manifest_hash(tmp_path, keypair_env, monkeypatch):
    """Usage error: --all combined with --manifest-hash -> exit 2."""
    res = _invoke(["--all", "--manifest-hash", "a" * 64])
    assert res.exit_code == 2, res.output
    assert "[OK]" not in res.output


# ---------------------------------------------------------------------------
# Real enumerated pack set (AC-C4L-10) — the exact form the workflow invokes
# ---------------------------------------------------------------------------


def test_repo_pack_set_verifies(monkeypatch):
    """The workflow's real `--all` form verifies every pack in the enumerated
    set, from the repository root (relative paths + keystore resolution)."""
    monkeypatch.chdir(REPO_ROOT)
    res = _invoke(["--all"])
    assert res.exit_code == 0, res.output
    assert "[OK] All 4 packs verified." in res.output
    for version in ("1.0.0", "2.0.0", "2.35.0"):
        assert version in res.output


def test_repo_single_pack_by_version(monkeypatch):
    """Single-version resolution against the real set: 2.35.0 resolves to the
    alpomega build pack; 1.0.0 resolves first-match to dummy_pack_v1.0.0."""
    monkeypatch.chdir(REPO_ROOT)
    res = _invoke(["2.35.0"])
    assert res.exit_code == 0, res.output
    assert "[OK]" in res.output
    res2 = _invoke(["1.0.0"])
    assert res2.exit_code == 0, res2.output
    assert "[OK]" in res2.output
