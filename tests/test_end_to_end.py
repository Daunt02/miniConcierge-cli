import json
from pathlib import Path

import pytest

from mini_concierge.cli.core.fractal_manager import seal_worm_capsule, extract_tubz
from mini_concierge.cli.core.hvm import HolographicVirtualMachine
from mini_concierge.cli.core.hdc import ChronologicalLedger


def test_seal_extract_execute_and_ledger(tmp_path: Path):
    # 1. Create a fake pack directory with a plugin that writes to a file
    src = tmp_path / "my_pack"
    src.mkdir()
    plugin = src / "plugin.py"
    plugin.write_text("""
print('Hello from test capsule')
with open('virtual_out.txt','w',encoding='utf-8') as f:
    f.write('state drift content')
""", encoding="utf-8")

    # 2. Seal the pack into a .tubz
    tubz_path = tmp_path / "my_pack_v1.0.0.tubz"
    manifest = seal_worm_capsule(str(src), str(tubz_path), "1.0.0")
    assert tubz_path.exists()
    assert manifest.get("geometry_hash")

    # 3. Extract into a new directory and verify geometry
    extracted = tmp_path / "extracted"
    extract_tubz(str(tubz_path), str(extracted))
    assert (extracted / "plugin.py").exists()

    # 4. Execute plugin code inside HVM
    code = (extracted / "plugin.py").read_text(encoding="utf-8")
    hvm = HolographicVirtualMachine()
    hvm.execute_plugin(code, {"__name__": "__main__", "__inproc__": True})

    # Expect a single intercepted drift
    assert hvm.state_drifts == 1
    assert "virtual_out.txt" in hvm.virtual_fs

    # 5. Record execution to a ledger in the temp path
    ledger_file = tmp_path / ".miniconcierge" / "hdc_ledger.json"
    ledger = ChronologicalLedger(str(ledger_file))
    ledger.record_execution(str(tubz_path), hvm.virtual_fs)

    chain = ledger._read_ledger()
    assert len(chain) >= 2  # genesis + our block

    last = chain[-1]
    meta = last.get("metadata", {})
    assert meta.get("state_drifts_count") == 1

    # 6. Verify the chain integrity
    assert ledger.verify_chain() is True
