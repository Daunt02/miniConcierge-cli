"""
tests/unit/test_build_engine.py — Unit tests for cli.core.build_engine

Covers: compile_tubz_artifact, inspect_tubz_geometry
"""
from __future__ import annotations

import zipfile
import json
import pytest
from pathlib import Path

from mini_concierge.cli.core.build_engine import compile_tubz_artifact, inspect_tubz_geometry
from mini_concierge.cli.exceptions import SandboxError

def test_compile_tubz_artifact_success(tmp_path, monkeypatch):
    """Compiling a valid directory builds a sealed .tubz artifact containing a manifest."""
    # compile_tubz_artifact writes {src.name}_v{version}.tubz CWD-relative by
    # contract; isolate CWD so the test does not write into the repo root.
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "src_dir"
    src.mkdir()
    (src / "dummy.txt").write_text("Hello World", encoding="utf-8")
    
    result = compile_tubz_artifact(str(src), "1.0.0")
    out_path = Path(result["output_path"])
    
    assert out_path.exists()
    assert result["build_duration_sec"] >= 0
    assert "manifest" in result
    
    # Check WORM manifest keys inside ZIP
    with zipfile.ZipFile(out_path, "r") as z:
        assert "TUB_MANIFEST.json" in z.namelist()
        manifest = json.loads(z.read("TUB_MANIFEST.json").decode("utf-8"))
        assert manifest["version"] == "1.0.0"
        assert manifest["status"] == "SEALED_WORM"

def test_compile_tubz_missing_source(tmp_path):
    """Compiling a non-existent source directory raises SandboxError."""
    with pytest.raises(SandboxError):
        compile_tubz_artifact(str(tmp_path / "nonexistent"), "1.0.0")

def test_inspect_tubz_geometry_success(tmp_path, monkeypatch):
    """Introspecting a tubz capsule returns its manifest and geometric structures."""
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "src_dir"
    src.mkdir()
    (src / "run.py").write_text("pass", encoding="utf-8")
    
    comp_res = compile_tubz_artifact(str(src), "2.0.0")
    tubz_file = comp_res["output_path"]
    
    inspection = inspect_tubz_geometry(tubz_file)
    assert "manifest" in inspection
    assert "geometry" in inspection
    assert "payload/run.py" in inspection["geometry"]

def test_inspect_tubz_missing_artifact(tmp_path):
    """Inspecting a missing tubz capsule raises SandboxError."""
    with pytest.raises(SandboxError):
        inspect_tubz_geometry(str(tmp_path / "ghost.tubz"))
