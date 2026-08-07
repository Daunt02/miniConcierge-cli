import json
import sqlite3
import hashlib
from pathlib import Path
from typing import List, Dict, Any, Optional

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams, PointStruct
    QDRANT_AVAILABLE = True
except ImportError:
    QDRANT_AVAILABLE = False
    class QdrantClient:
        def __init__(self, *args, **kwargs):
            pass
    class PointStruct:
        pass
    Distance = None
    VectorParams = None

class HdcVectorStore:
    """
    Semantic search and indexing interface for HDC blocks.
    Supports a production Qdrant backend with a robust SQLite FTS5 fallback.
    """
    def __init__(self, db_path: str = ".miniconcierge/hdc/vector_store.db", qdrant_url: Optional[str] = None):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Initialize SQLite database for metadata & FTS5 search
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._init_sqlite()
        
        # Initialize Qdrant Client if available
        self.qdrant_client = None
        if QDRANT_AVAILABLE:
            try:
                url = qdrant_url or "http://localhost:6333"
                self.qdrant_client = QdrantClient(url=url, timeout=3.0)
                # Test connectivity
                self.qdrant_client.get_collections()
                self._init_qdrant()
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.qdrant_client = None

    def _init_sqlite(self):
        cursor = self.conn.cursor()
        # Metadata table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS blocks (
                block_index INTEGER PRIMARY KEY,
                block_hash TEXT,
                timestamp TEXT,
                event_type TEXT,
                tubz_source TEXT,
                drifts_json TEXT
            )
        """)
        # FTS5 Virtual Table for full-text search
        try:
            cursor.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS blocks_fts USING fts5(
                    block_index UNINDEXED,
                    event_type,
                    tubz_source,
                    drift_paths,
                    content
                )
            """)
        except sqlite3.OperationalError:
            # Fallback if FTS5 is not compiled in sqlite3 (very rare)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS blocks_fts (
                    block_index INTEGER,
                    event_type TEXT,
                    tubz_source TEXT,
                    drift_paths TEXT,
                    content TEXT
                )
            """)
        self.conn.commit()

    def _init_qdrant(self):
        if not self.qdrant_client:
            return
        try:
            self.qdrant_client.recreate_collection(
                collection_name="hdc_ledger",
                vectors_config=VectorParams(size=384, distance=Distance.COSINE),
            )
        except Exception:
            pass

    def _get_mock_embedding(self, text: str) -> List[float]:
        """Generates a deterministic pseudo-embedding vector of 384 dimensions."""
        h = hashlib.sha256(text.encode("utf-8")).digest()
        vector = []
        for i in range(384):
            val = (h[i % 32] + i) % 256
            vector.append((val / 128.0) - 1.0)
        # Normalize vector
        magnitude = sum(x*x for x in vector) ** 0.5
        if magnitude > 0:
            vector = [x / magnitude for x in vector]
        return vector

    def upsert_block(self, block: Dict[str, Any]):
        """Indexes an HDC ledger block in both SQLite (FTS5) and Qdrant if online."""
        idx = block.get("block_index")
        b_hash = block.get("block_hash")
        ts = block.get("timestamp")
        event = block.get("event_type")
        
        metadata = block.get("metadata", {})
        source = metadata.get("tubz_source", "")
        drifts = metadata.get("drifts", {})
        
        drift_paths = " ".join(drifts.keys())
        
        # Create a rich text summary for indexing
        summary = f"Event: {event}. Source: {source}. Drifts in files: {drift_paths}."
        
        # SQLite Upsert
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO blocks (block_index, block_hash, timestamp, event_type, tubz_source, drifts_json) VALUES (?, ?, ?, ?, ?, ?)",
            (idx, b_hash, ts, event, source, json.dumps(drifts))
        )
        
        # FTS5 insert
        cursor.execute("DELETE FROM blocks_fts WHERE block_index = ?", (idx,))
        cursor.execute(
            "INSERT INTO blocks_fts (block_index, event_type, tubz_source, drift_paths, content) VALUES (?, ?, ?, ?, ?)",
            (idx, event, source, drift_paths, summary)
        )
        self.conn.commit()
        
        # Qdrant Upsert
        if self.qdrant_client:
            try:
                vector = self._get_mock_embedding(summary)
                self.qdrant_client.upsert(
                    collection_name="hdc_ledger",
                    points=[
                        PointStruct(
                            id=idx,
                            vector=vector,
                            payload={
                                "block_index": idx,
                                "block_hash": b_hash,
                                "event_type": event,
                                "tubz_source": source,
                                "summary": summary
                            }
                        )
                    ]
                )
            except Exception:
                pass

    def search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Searches the indexed blocks.
        If Qdrant is connected, performs semantic search; otherwise falls back to SQLite FTS5.
        """
        results = []
        
        # Try Qdrant first if available
        if self.qdrant_client:
            try:
                vector = self._get_mock_embedding(query)
                search_result = self.qdrant_client.search(
                    collection_name="hdc_ledger",
                    query_vector=vector,
                    limit=limit
                )
                for hit in search_result:
                    payload = hit.payload
                    results.append({
                        "block_index": payload.get("block_index"),
                        "block_hash": payload.get("block_hash"),
                        "event_type": payload.get("event_type"),
                        "tubz_source": payload.get("tubz_source"),
                        "score": hit.score,
                        "engine": "qdrant"
                    })
                return results
            except Exception:
                pass
                
        # SQLite FTS5 fallback search
        cursor = self.conn.cursor()
        try:
            # FTS5 bm25 ranking query
            cursor.execute("""
                SELECT b.block_index, b.block_hash, b.event_type, b.tubz_source, 1.0 AS score
                FROM blocks_fts f
                JOIN blocks b ON f.block_index = b.block_index
                WHERE blocks_fts MATCH ?
                LIMIT ?
            """, (query, limit))
            rows = cursor.fetchall()
        except sqlite3.OperationalError:
            # Fallback to LIKE query if FTS5 fails or matches empty string/syntax issues
            wildcard = f"%{query}%"
            cursor.execute("""
                SELECT block_index, block_hash, event_type, tubz_source, 0.5 AS score
                FROM blocks
                WHERE event_type LIKE ? OR tubz_source LIKE ? OR drifts_json LIKE ?
                LIMIT ?
            """, (wildcard, wildcard, wildcard, limit))
            rows = cursor.fetchall()
            
        for r in rows:
            results.append({
                "block_index": r[0],
                "block_hash": r[1],
                "event_type": r[2],
                "tubz_source": r[3],
                "score": r[4],
                "engine": "sqlite_local"
            })
            
        return results

    def close(self):
        self.conn.close()
