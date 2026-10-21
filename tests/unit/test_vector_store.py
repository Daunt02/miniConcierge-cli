import pytest
from unittest.mock import MagicMock, patch
from mini_concierge.cli.core.vector_store import HdcVectorStore

def test_sqlite_fallback_indexing_and_search(tmp_path):
    db_file = tmp_path / "test_vector.db"
    
    block = {
        "block_index": 1,
        "block_hash": "abcdef1234567890" * 4,
        "timestamp": "2026-08-07T00:00:00Z",
        "event_type": "HVM_EXECUTION",
        "metadata": {
            "tubz_source": "test_pack.tubz",
            "drifts": {
                "config.py": {"size_bytes": 100, "content_hash": "hash_val"}
            }
        }
    }
    
    with HdcVectorStore(db_path=str(db_file)) as store:
        # Test Upsert
        store.upsert_block(block)
        
        # Test local fallback Search
        results = store.search("test_pack.tubz")
        assert len(results) >= 1
        assert results[0]["block_index"] == 1
        assert results[0]["event_type"] == "HVM_EXECUTION"
        assert results[0]["engine"] == "sqlite_local"
        
        # Test search query matching config.py
        results_by_file = store.search("config.py")
        assert len(results_by_file) >= 1
        assert results_by_file[0]["block_index"] == 1

def test_vector_search_is_sqlite_fts_no_fabricated_scores(tmp_path):
    """Truthfulness contract: with no embedding provider, search is SQLite
    FTS keyword search. ``qdrant_url`` is accepted for interface compatibility
    but ignored -- no vector client is created and no fabricated similarity
    scores are ever returned."""
    db_file = tmp_path / "test_vector.db"

    block = {
        "block_index": 2,
        "block_hash": "1234567890abcdef" * 4,
        "timestamp": "2026-08-07T01:00:00Z",
        "event_type": "HVM_EXECUTION",
        "metadata": {
            "tubz_source": "qdrant_pack.tubz",
            "drifts": {}
        }
    }

    with HdcVectorStore(db_path=str(db_file), qdrant_url="http://mockhost:6333") as store:
        assert not hasattr(store, "qdrant_client"), "no vector client may exist"
        store.upsert_block(block)

        results = store.search("HVM_EXECUTION")
        assert len(results) == 1
        assert results[0]["block_index"] == 2
        assert results[0]["engine"] == "sqlite_local"

        # A query matching nothing returns no rows -- never fabricated neighbours.
        assert store.search("zzz_no_such_term_xyz") == []
