import os
import zipfile
from pathlib import Path

from cli.core.build_engine import compile_tubz_artifact


def test_minibuild_compiles_pack(tmp_path):
    src = Path("prompt_packs/v1.0.0")
    assert src.exists()

    result = compile_tubz_artifact(str(src), "v1.0.0")
    out_path = Path(result["output_path"])

    # Artifact should exist
    assert out_path.exists(), f"Expected artifact at {out_path}"

    # Verify manifest inside the tubz
    with zipfile.ZipFile(out_path, 'r') as z:
        assert "TUB_MANIFEST.json" in z.namelist()
        manifest = z.read("TUB_MANIFEST.json")
        assert b'"version": "v1.0.0"' in manifest
        assert b'SEALED_WORM' in manifest


def test_minibuild_compiles_v0100(tmp_path):
    src = Path("prompt_packs/v0.0.100")
    assert src.exists()

    result = compile_tubz_artifact(str(src), "v0.0.100")
    out_path = Path(result["output_path"])

    assert out_path.exists()
    with zipfile.ZipFile(out_path, 'r') as z:
        assert "TUB_MANIFEST.json" in z.namelist()
        manifest = z.read("TUB_MANIFEST.json")
        assert b'"version": "v0.0.100"' in manifest
        assert b'SEALED_WORM' in manifest
