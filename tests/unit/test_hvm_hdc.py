"""
tests/unit/test_hvm_hdc.py — Unit tests for Holographic Virtual Machine (HVM)
file redirection/state isolation and miniHDC Chronological Ledger block chain validation.
"""
from __future__ import annotations

import json
import pytest

from mini_concierge.cli.core.hvm import HolographicVirtualMachine
from mini_concierge.cli.core.hdc import ChronologicalLedger


def test_hvm_file_redirection(tmp_path):
    """
    HVM execution intercepts write open calls and redirects writes
    to its virtual filesystem, preserving host state.
    """
    hvm = HolographicVirtualMachine()

    # Real file content
    real_file = tmp_path / "host_file.txt"
    real_file.write_text("host content", encoding="utf-8")

    # Let's execute Python code that writes and reads files inside HVM
    entrypoint = f"""
with open('virtual_file.txt', 'w') as f:
    f.write('virtual content')

with open(r'{real_file}', 'r') as f:
    content = f.read()

# Try writing to host file, redirecting it to virtual fs
with open(r'{real_file}', 'w') as f:
    f.write('hologram content')
"""
    globals_dict = {"__inproc__": True}
    result = hvm.execute_plugin(entrypoint, globals_dict)

    # 1. State drifts count should be 2 (virtual_file.txt write, host_file.txt write)
    if isinstance(result, dict):
        assert result.get("state_drifts") == 2
    else:
        assert hvm.state_drifts == 2

    # 2. Virtual fs should contain the redirected writes
    assert hvm.virtual_fs["virtual_file.txt"] == "virtual content"
    assert hvm.virtual_fs[str(real_file)] == "hologram content"

    # 3. The actual host file remains untouched!
    assert real_file.read_text(encoding="utf-8") == "host content"


def test_hdc_ledger_lifecycle(tmp_path):
    """
    ChronologicalLedger initializes with a genesis block, records execution drifts,
    and cryptographically validates the append-only block chain.
    """
    ledger_file = tmp_path / "hdc_ledger.json"
    ledger = ChronologicalLedger(ledger_path=str(ledger_file))

    # 1. Verification of ledger file existence and genesis block structure
    assert ledger_file.exists()
    chain = ledger._read_ledger()
    assert len(chain) == 1
    assert chain[0]["block_index"] == 0
    assert chain[0]["event_type"] == "GENESIS"
    assert chain[0]["prev_hash"] == "0" * 64

    # 2. Record HVM execution drifts
    drifts = {
        "virtual_file.txt": "virtual content",
        "host_file.txt": "hologram content",
    }
    ledger.record_execution(tubz_path="my_plugin.tubz", drifts=drifts)

    # Verify block addition
    chain = ledger._read_ledger()
    assert len(chain) == 2
    last_block = chain[-1]
    assert last_block["block_index"] == 1
    assert last_block["event_type"] == "HVM_EXECUTION"
    assert last_block["metadata"]["tubz_source"] == "my_plugin.tubz"
    assert last_block["metadata"]["state_drifts_count"] == 2
    assert "virtual_file.txt" in last_block["metadata"]["drifts"]

    # 3. Cryptographic integrity validation of the chain
    assert ledger.verify_chain() is True


def test_hdc_ledger_integrity_fault(tmp_path):
    """
    Tampering with a block in the canonical federated HDC chain triggers a
    PermissionError on verification -- and the tampered canonical store is
    never healed from the legacy mirror.
    """
    ledger_file = tmp_path / "hdc_ledger.json"
    ledger = ChronologicalLedger(ledger_path=str(ledger_file))

    drifts = {"file.txt": "content"}
    ledger.record_execution(tubz_path="plugin.tubz", drifts=drifts)

    # Tamper with a canonical federated block directly
    block_files = sorted((tmp_path / "hdc_ledger_blocks").glob("block_*.json"))
    assert len(block_files) >= 2
    with open(block_files[1], 'r', encoding='utf-8') as f:
        block = json.load(f)
    block["metadata"]["tubz_source"] = "tampered.tubz"
    with open(block_files[1], 'w', encoding='utf-8') as f:
        json.dump(block, f, indent=2)

    # Verify that integrity verification catches the fault
    with pytest.raises(PermissionError, match="HDC INTEGRITY FAULT"):
        ledger.verify_chain()

    # The legacy mirror was not used to heal the canonical store.
    legacy = json.loads(ledger_file.read_text())
    assert legacy[1]["metadata"]["tubz_source"] == "plugin.tubz"


def test_hdc_legacy_mirror_tamper_quarantined(tmp_path):
    """
    Tampering with the legacy mirror does not touch canonical federated
    data: the mirror is quarantined as evidence and re-mirrored from the
    canonical chain, and verification still passes.
    """
    ledger_file = tmp_path / "hdc_ledger.json"
    ledger = ChronologicalLedger(ledger_path=str(ledger_file))
    ledger.record_event("EVT", {"x": 1})

    chain = ledger._read_ledger()
    chain[1]["metadata"]["x"] = 999
    with open(ledger_file, 'w', encoding='utf-8') as f:
        json.dump(chain, f, indent=2)

    assert ledger.verify_chain() is True
    assert len(list(tmp_path.glob("hdc_ledger_CONFLICT_*.json"))) == 1
    assert len(list(tmp_path.glob("hdc_ledger_conflicts.jsonl"))) == 1
    # Canonical data intact; mirror re-synced from it.
    assert ledger._read_ledger()[1]["metadata"]["x"] == 1
    assert json.loads(ledger_file.read_text())[1]["metadata"]["x"] == 1
