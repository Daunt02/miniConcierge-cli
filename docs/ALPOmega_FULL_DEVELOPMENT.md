# ALPOmega Full Development

Target: 392 unique ALPOmega symbols.
Authority split: miniMuse performs corpus acquisition and evidence synthesis; miniConcierge owns execution.

Pipeline:
miniMuse corpus scan -> source inventory -> evidence extraction -> conflict/quarantine analysis
-> 392-symbol canonical registry -> registry hash -> miniConcierge handoff -> C0-C4 execution.

Non-negotiable:
1. Every symbol has at least one source reference.
2. Every source reference carries a content hash.
3. Duplicate token claims merge only when family/type semantics agree.
4. Family conflicts are quarantined.
5. Canonicalization fails below exactly 392 unique symbols.
6. The miniConcierge pipe rejects an incomplete registry.
7. Registry identity is the SHA-256 of canonical JSON.
8. No placeholder symbols are generated to satisfy the 392 count.
