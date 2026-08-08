"""
tests/unit/test_fractal_manager.py — Unit tests for cli.core.fractal_manager

Covers: seal_worm_capsule, extract_tubz
"""
from __future__ import annotations

import json
import pytest
from pathlib import Path

from mini_concierge.cli.core.fractal_manager import seal_worm_capsule, extract_tubz
from mini_concierge.cli.exceptions import SandboxError, IntegrityError

def test_seal_worm_capsule_success(tmp_path):
    """seal_worm_capsule creates a valid signed archive and manifest."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("print('f')", encoding="utf-8")
    
    out_tubz = tmp_path / "out.tubz"
    manifest = seal_worm_capsule(str(src), str(out_tubz), "1.2.3")
    
    assert out_tubz.exists()
    assert manifest["version"] == "1.2.3"
    assert "signature" in manifest

def test_seal_worm_capsule_missing(tmp_path):
    """Sealing a missing source directory raises SandboxError."""
    with pytest.raises(SandboxError):
        seal_worm_capsule(str(tmp_path / "ghost"), str(tmp_path / "out.tubz"), "1.0.0")

def test_extract_tubz_success(tmp_path):
    """extract_tubz successfully extracts sealed files after signature check."""
    src = tmp_path / "src"
    src.mkdir()
    nested_dir = src / "nested"
    nested_dir.mkdir(parents=True, exist_ok=True)
    (nested_dir / "b.py").write_text("pass", encoding="utf-8")
    
    out_tubz = tmp_path / "out.tubz"
    seal_worm_capsule(str(src), str(out_tubz), "1.0.0")
    
    dest = tmp_path / "dest"
    res = extract_tubz(str(out_tubz), str(dest))
    
    assert res is True
    assert (dest / "nested" / "b.py").exists()
    assert (dest / "nested" / "b.py").read_text(encoding="utf-8") == "pass"

def test_extract_tubz_missing(tmp_path):
    """Extracting a missing archive raises SandboxError."""
    with pytest.raises(SandboxError):
        extract_tubz(str(tmp_path / "ghost.tubz"), str(tmp_path / "dest"))
