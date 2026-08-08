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

@patch("mini_concierge.cli.core.vector_store.QDRANT_AVAILABLE", True)
def test_qdrant_indexing_and_search(tmp_path):
    mock_client = MagicMock()
    # Mock collection list call to simulate successful connection
    mock_client.get_collections.return_value = MagicMock()

    db_file = tmp_path / "test_vector.db"

    with patch("mini_concierge.cli.core.vector_store.QdrantClient", return_value=mock_client), \
         patch("mini_concierge.cli.core.vector_store.VectorParams", MagicMock()), \
         patch("mini_concierge.cli.core.vector_store.Distance", MagicMock()), \
         patch("mini_concierge.cli.core.vector_store.PointStruct", MagicMock()):
        with HdcVectorStore(db_path=str(db_file), qdrant_url="http://mockhost:6333") as store:
            # Verify qdrant recreation of collection was invoked
            assert store.qdrant_client is not None
            mock_client.recreate_collection.assert_called_once()
            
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
            
            # Test upsert
            store.upsert_block(block)
            mock_client.upsert.assert_called_once()
            
            # Test mock search
            mock_hit = MagicMock()
            mock_hit.score = 0.95
            mock_hit.payload = {
                "block_index": 2,
                "block_hash": block["block_hash"],
                "event_type": "HVM_EXECUTION",
                "tubz_source": "qdrant_pack.tubz"
            }
            mock_client.search.return_value = [mock_hit]
            
            results = store.search("qdrant search query")
            assert len(results) == 1
            assert results[0]["block_index"] == 2
            assert results[0]["score"] == 0.95
            assert results[0]["engine"] == "qdrant"
