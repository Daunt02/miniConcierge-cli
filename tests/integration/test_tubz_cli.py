"""
Integration tests for CabDriver binary TUBz subcommands.
"""

import json
import ntpath
import os

from typer.testing import CliRunner

from mini_concierge.cli.commands.tubz_cmd import app
from miniHDC.tubz import MiniHDCStore

runner = CliRunner()


def test_cli_seal_and_load_flow(tmp_path):
    store = MiniHDCStore.get_instance()
    store.clear()

    out_file = str(tmp_path / "sealed_test.tubz")
    env_file = str(tmp_path / "envelope.json")

    with open(env_file, "w") as f:
        json.dump({"version": "1.0", "tubz_refs": []}, f)

    # 1. Test seal-tubz
    seal_res = runner.invoke(app, ["seal-tubz", "--out", out_file, "--envelope", env_file, "--json"])
    assert seal_res.exit_code == 0
    ref_data = json.loads(seal_res.stdout)
    sealed_uuid = ref_data["uuid"]
    assert "payload_sha256" in ref_data

    with open(env_file) as f:
        env_data = json.load(f)
        assert len(env_data["tubz_refs"]) == 1
        assert env_data["tubz_refs"][0]["uuid"] == sealed_uuid

    # 2. Test list-tubz
    list_res = runner.invoke(app, ["list-tubz", "--json"])
    assert list_res.exit_code == 0
    listed_bundles = json.loads(list_res.stdout)
    assert any(b["uuid"] == sealed_uuid for b in listed_bundles)

    # 3. Test tubz-lookup
    lookup_res = runner.invoke(app, ["tubz-lookup", sealed_uuid, "--index", "0", "--json"])
    assert lookup_res.exit_code == 0
    lookup_data = json.loads(lookup_res.stdout)
    assert lookup_data["uuid"] == sealed_uuid
    assert lookup_data["index"] == 0

    # 4. Test load-tubz
    load_res = runner.invoke(app, ["load-tubz", out_file, "--json"])
    assert load_res.exit_code == 0
    load_data = json.loads(load_res.stdout)
    assert load_data["status"] == "LOADED"
    assert load_data["uuid"] == sealed_uuid

    store.clear()


# ---------------------------------------------------------------------------
# X3 regression — cross-drive relpath (MINICONCIERGE-RELIABILITY-INVESTIGATION-001)
# ---------------------------------------------------------------------------

_HOSTED_TUBZ = (
    r"C:\Users\runneradmin\AppData\Local\Temp\pytest-of-runneradmin"
    r"\pytest-0\test_cli_seal_and_load_flow0\sealed_test.tubz"
)
_HOSTED_CWD = r"D:\a\miniConcierge-cli\miniConcierge-cli"
_HOSTED_TMP_ROOT = r"C:\Users\runneradmin\AppData\Local\Temp\pytest-of-runneradmin"

# Captured before any patching: on Windows os.path IS ntpath, so calling
# ntpath.relpath from inside a patched os.path.relpath recurses.
_REAL_RELPATH = os.path.relpath
_REAL_NT_RELPATH = ntpath.relpath


def _seal(tmp_path):
    store = MiniHDCStore.get_instance()
    store.clear()
    out_file = str(tmp_path / "sealed_test.tubz")
    env_file = str(tmp_path / "envelope.json")
    with open(env_file, "w") as f:
        json.dump({"version": "1.0", "tubz_refs": []}, f)
    res = runner.invoke(
        app, ["seal-tubz", "--out", out_file, "--envelope", env_file, "--json"]
    )
    return res, out_file, env_file


def test_seal_tubz_cross_drive_relpath_fallback(tmp_path, monkeypatch):
    """X3 regression: when os.path.relpath raises the Windows cross-drive
    ValueError (output on C:, CWD on D:), seal-tubz must still succeed and
    record the absolute path as relative_path. Fails pre-fix (exit 2)."""

    def cross_drive_relpath(path, start=None):
        # Simulate only the guarded call site (the sealed output path);
        # every other relpath call delegates to the real implementation.
        if str(path).endswith("sealed_test.tubz"):
            return _REAL_NT_RELPATH(_HOSTED_TUBZ, _HOSTED_CWD)
        return _REAL_RELPATH(path, start)

    monkeypatch.setattr(os.path, "relpath", cross_drive_relpath)
    res, out_file, env_file = _seal(tmp_path)
    assert res.exit_code == 0, res.output
    ref_data = json.loads(res.stdout)
    assert ref_data["relative_path"] == out_file
    with open(env_file) as f:
        env_data = json.load(f)
    assert len(env_data["tubz_refs"]) == 1
    assert env_data["tubz_refs"][0]["uuid"] == ref_data["uuid"]


def test_seal_tubz_same_drive_relpath_preserved(tmp_path, monkeypatch):
    """X3 control: when relpath can compute, relative_path is the computed
    relative path — the cross-drive fallback must not engage."""
    expected = _REAL_NT_RELPATH(_HOSTED_TUBZ, _HOSTED_TMP_ROOT)

    def same_drive_relpath(path, start=None):
        if str(path).endswith("sealed_test.tubz"):
            return _REAL_NT_RELPATH(_HOSTED_TUBZ, _HOSTED_TMP_ROOT)
        return _REAL_RELPATH(path, start)

    monkeypatch.setattr(os.path, "relpath", same_drive_relpath)
    res, out_file, env_file = _seal(tmp_path)
    assert res.exit_code == 0, res.output
    ref_data = json.loads(res.stdout)
    assert ref_data["relative_path"] == expected
