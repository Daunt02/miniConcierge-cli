# MemoryContract

**Memory Classes:**
1. **Transient**: Cleared immediately upon execution completion or failure.
2. **Session**: Retained for the duration of user session (Expiration: 2 hours).
3. **Persistent**: Long-term storage (Expiration: 90 days).

**PII Detection:**
All memory writes are scanned against the following regex patterns. Matches are flagged and redacted:
- SSN: `\b\d{3}-\d{2}-\d{4}\b`
- Credit Card: `\b(?:\d[ -]*?){13,16}\b`
- Email: `\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b`

**Deduplication:**
- Hash Check: SHA-256 hash collision matching.
- Semantic Match: Vector cosine similarity > 0.95 rejects new write as duplicate.

**Retrieval Scoring:**
- Formula: `(RecencyScore * 0.4) + (SemanticSimilarityScore * 0.6)`

**Write-Barrier:**
Memory writes are strictly prohibited during Plan Generation or DAG Compilation. Writes are only authorized during `Execution` or `Verification` phases.
