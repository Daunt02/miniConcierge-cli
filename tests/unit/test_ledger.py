import pytest
from mini_concierge.cli.core.hdc import ChronologicalLedger, build_merkle_tree, get_merkle_proof

def test_merkle_tree_empty():
    root, levels = build_merkle_tree([])
    assert root == "0" * 64
    assert levels == []

def test_merkle_tree_root_computation():
    leaves = [
        "hash1",
        "hash2",
        "hash3"
    ]
    root, levels = build_merkle_tree(leaves)
    assert isinstance(root, str)
    assert len(root) == 64
    assert len(levels) == 3 # leaves (3) -> level1 (2) -> root (1)

def test_merkle_proof_generation():
    leaves = [
        "hash1",
        "hash2",
        "hash3",
        "hash4"
    ]
    proof = get_merkle_proof(leaves, 2) # get proof for "hash3"
    assert len(proof) == 2
    # Sibling at level 0 (leaves) for index 2 is index 3 ("hash4")
    assert proof[0] == {"hash": "hash4", "dir": "right"}

def test_chronological_ledger_merkle_integration(tmp_path):
    ledger_file = tmp_path / "merkle_ledger.json"
    ledger = ChronologicalLedger(ledger_path=str(ledger_file))
    
    # Ledger should have 1 block initially (genesis)
    chain = ledger._read_ledger()
    assert len(chain) == 1
    assert chain[0]["merkle_root"] == "0" * 64
    
    # Record executions
    drifts1 = {"test.py": "content1"}
    ledger.record_execution("my_plugin1.tubz", drifts1)
    
    chain = ledger._read_ledger()
    assert len(chain) == 2
    assert chain[1]["merkle_root"] != "0" * 64
    
    # Retrieve and verify Merkle proof
    res = ledger.get_proof("my_plugin1.tubz")
    assert res is not None
    root, proof = res
    assert root == chain[1]["merkle_root"]
    assert len(proof) == 1 # 2 leaves (genesis, HVM_EXECUTION) -> sibling is genesis block hash
