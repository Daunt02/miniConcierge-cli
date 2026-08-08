import pytest
import sqlite3
from mini_concierge.cli.core.vector_store import HdcVectorStore

def test_decay_eviction_sweep(tmp_path):
    db_file = tmp_path / "test_decay.db"
    
    # max_blocks = 3 (Genesis + 2 execution blocks allowed before decay triggers)
    with HdcVectorStore(db_path=str(db_file), max_blocks=3) as store:
        # 1. Insert genesis block (block 0)
        genesis = {
            "block_index": 0,
            "block_hash": "genesis_hash_0000000000000000",
            "timestamp": "2026-08-07T00:00:00Z",
            "event_type": "GENESIS",
            "metadata": {"tubz_source": "genesis", "drifts": {}}
        }
        store.upsert_block(genesis, current_step=0)
        
        # 2. Insert Block 1
        b1 = {
            "block_index": 1,
            "block_hash": "block1_hash_1111111111111111",
            "timestamp": "2026-08-07T01:00:00Z",
            "event_type": "HVM_EXECUTION",
            "metadata": {"tubz_source": "pack1.tubz", "drifts": {"f1.txt": {}}}
        }
        store.upsert_block(b1, current_step=1)
        
        # 3. Insert Block 2
        b2 = {
            "block_index": 2,
            "block_hash": "block2_hash_2222222222222222",
            "timestamp": "2026-08-07T02:00:00Z",
            "event_type": "HVM_EXECUTION",
            "metadata": {"tubz_source": "pack2.tubz", "drifts": {"f2.txt": {}}}
        }
        store.upsert_block(b2, current_step=2)
        
        # Currently we have 3 blocks. Sweep limit is 3. No eviction should have occurred.
        cursor = store.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM blocks")
        assert cursor.fetchone()[0] == 3
        
        # 4. Insert Block 3 at step 100 (which is a large delta step from step 1 and 2)
        # This will trigger the decay sweep since count (4) > max_blocks (3).
        # Gamma is 0.01.
        # Block 1 decay factor: exp(-0.01 * (100 - 1)) = exp(-0.99) = 0.371
        # Block 2 decay factor: exp(-0.01 * (100 - 2)) = exp(-0.98) = 0.375
        # Since theta is 0.2, they shouldn't be evicted yet, but updated.
        b3 = {
            "block_index": 3,
            "block_hash": "block3_hash_3333333333333333",
            "timestamp": "2026-08-07T03:00:00Z",
            "event_type": "HVM_EXECUTION",
            "metadata": {"tubz_source": "pack3.tubz", "drifts": {"f3.txt": {}}}
        }
        store.upsert_block(b3, current_step=100)
        
        # Check count remains 4 because weights are still above 0.2
        cursor.execute("SELECT COUNT(*) FROM blocks")
        assert cursor.fetchone()[0] == 4
        
        # 5. Insert Block 4 at step 250 (which is a massive delta step).
        # Block 1 decay factor: exp(-0.01 * (250 - 1)) = exp(-2.49) = 0.08 (which is < 0.2 threshold)
        # Block 2 decay factor: exp(-0.01 * (250 - 2)) = exp(-2.48) = 0.08 (which is < 0.2 threshold)
        # Block 3 decay factor: exp(-0.01 * (250 - 100)) = exp(-1.5) = 0.22 (which is >= 0.2 threshold)
        # Block 1 and 2 should be evicted! Genesis (block 0) must remain!
        b4 = {
            "block_index": 4,
            "block_hash": "block4_hash_4444444444444444",
            "timestamp": "2026-08-07T04:00:00Z",
            "event_type": "HVM_EXECUTION",
            "metadata": {"tubz_source": "pack4.tubz", "drifts": {"f4.txt": {}}}
        }
        store.upsert_block(b4, current_step=250)
        
        # Check active blocks: Genesis (0), Block 3, and Block 4 should be active.
        # Block 1 and 2 are evicted.
        cursor.execute("SELECT block_index FROM blocks")
        active_indices = [row[0] for row in cursor.fetchall()]
        assert 0 in active_indices
        assert 1 not in active_indices
        assert 2 not in active_indices
        assert 3 in active_indices
        assert 4 in active_indices
