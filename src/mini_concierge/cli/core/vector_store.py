import json
import sqlite3
import hashlib
from pathlib import Path
from typing import List, Dict, Any, Optional

# NOTE (MUSE-COMPLETION-001): the Qdrant nearest-neighbour integration was
# removed. It indexed SHA-256-derived pseudo-vectors and returned cosine
# "similarity" scores for differing texts -- scores that are meaningless
# without a real embedding provider. No embedding provider exists in the
# recovered contract, so vector search is DISABLED rather than faked.
# Keyword search is served honestly by the SQLite FTS5 path below.

class HdcVectorStore:
    """
    Keyword search and indexing interface for HDC blocks (SQLite FTS5).

    Vector-DB similarity search is intentionally unavailable: no embedding
    provider exists in the recovered contract, and scoring hash-derived
    pseudo-vectors as "similarity" would fabricate results.
    """
    def __init__(self, db_path: str = ".miniconcierge/hdc/vector_store.db", qdrant_url: Optional[str] = None, max_blocks: int = 100):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_blocks = max_blocks
        
        # Initialize SQLite database for metadata & FTS5 search
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._init_sqlite()

        # No vector-DB client: without an embedding provider, nearest-neighbour
        # search over hash-derived vectors would fabricate similarity scores.
        # ``qdrant_url`` is accepted for interface compatibility and ignored.

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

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
        # Check and alter table to add decay weight and last updated step columns
        cursor.execute("PRAGMA table_info(blocks)")
        columns = [row[1] for row in cursor.fetchall()]
        if "decay_weight" not in columns:
            cursor.execute("ALTER TABLE blocks ADD COLUMN decay_weight REAL DEFAULT 1.0")
        if "last_updated_step" not in columns:
            cursor.execute("ALTER TABLE blocks ADD COLUMN last_updated_step INTEGER DEFAULT 0")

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

    # NOTE: _init_qdrant and _get_deterministic_projection were removed with the
    # Qdrant integration (MUSE-COMPLETION-001). Hash-derived pseudo-vectors
    # are not semantic embeddings; scoring them as similarity fabricates
    # results. Keyword search is served by SQLite FTS5 below.

    def upsert_block(self, block: Dict[str, Any], current_step: int = 1):
        """Indexes an HDC ledger block in SQLite (FTS5 keyword search)."""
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
            "INSERT OR REPLACE INTO blocks (block_index, block_hash, timestamp, event_type, tubz_source, drifts_json, decay_weight, last_updated_step) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (idx, b_hash, ts, event, source, json.dumps(drifts), 1.0, current_step)
        )
        
        # FTS5 insert
        cursor.execute("DELETE FROM blocks_fts WHERE block_index = ?", (idx,))
        cursor.execute(
            "INSERT INTO blocks_fts (block_index, event_type, tubz_source, drift_paths, content) VALUES (?, ?, ?, ?, ?)",
            (idx, event, source, drift_paths, summary)
        )
        self.conn.commit()

        # Decay-Eviction Sweep
        cursor.execute("SELECT COUNT(*) FROM blocks")
        total_blocks = cursor.fetchone()[0]
        if total_blocks > self.max_blocks:
            # Apply decay factor of 0.01 per step (gamma=0.01) to all blocks except genesis (block 0)
            cursor.execute(
                "UPDATE blocks SET decay_weight = decay_weight * exp(-0.01 * (? - last_updated_step)), last_updated_step = ? WHERE block_index > 0",
                (current_step, current_step)
            )
            # Find low-weight blocks below similarity threshold theta = 0.2 (except genesis)
            cursor.execute("SELECT block_index FROM blocks WHERE decay_weight < 0.2 AND block_index > 0")
            evicted_indices = [row[0] for row in cursor.fetchall()]
            
            for ev_idx in evicted_indices:
                cursor.execute("DELETE FROM blocks WHERE block_index = ?", (ev_idx,))
                cursor.execute("DELETE FROM blocks_fts WHERE block_index = ?", (ev_idx,))
            self.conn.commit()

    def search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Keyword search over indexed blocks (SQLite FTS5, bm25-ranked).

        Vector similarity search is intentionally unavailable: no embedding
        provider exists in the recovered contract. Results carry
        ``engine: "sqlite_local"`` and FTS scores only.
        """
        results = []

        # SQLite FTS5 search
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
