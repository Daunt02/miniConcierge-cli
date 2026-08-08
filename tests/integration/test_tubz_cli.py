"""
Integration tests for CabDriver binary TUBz subcommands.
"""

import os
import json
import uuid
import pytest
from typer.testing import CliRunner

from mini_concierge.cli.commands.tubz_cmd import app
from miniHDC.tubz import write_tubz, MiniHDCStore, U64_PER_VECTOR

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

    with open(env_file, "r") as f:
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
