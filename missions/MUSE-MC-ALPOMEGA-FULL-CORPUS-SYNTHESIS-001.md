# MUSE-MC-ALPOMEGA-FULL-CORPUS-SYNTHESIS-001

## Mission
Perform the full governed development of ALPOmega for miniMuse and establish the first deterministic handoff boundary into Daunt02/miniConcierge-cli.

## Objective
Search the entirety of the accessible Daunt02 GitHub corpus for every document, source file, generated artifact, whitepaper, converted text, historical specification, grammar, CSV/JSON schema, runtime implementation, test, issue/PR discussion, and artifact that materially references ALPOmega / ALPomega / ALPω / AlpOmega, ΩΣ-CIV, the 392-symbol lexical system, HDC/VSA substrate, DIG/DIGESTCAPSULE, grammar, type signatures, policy system, flow verbs, metrics, resources, labels, or runtime integration.

Do NOT assume that the current miniConcierge repository contains the authoritative 392-row table merely because a document references Appendix C or token_signatures.csv.

## Authority
- miniMuse: epistemic acquisition, corpus enumeration, evidence extraction, conflict analysis, proposed synthesis.
- Human: canonization authority for disputed or unresolved claims.
- miniConcierge-cli: execution authority.
- No source may silently become canonical.
- No missing symbol may be fabricated.

## Blueprint
REPOSITORY ENUMERATION → ALPOMEGA SEARCH → DOCUMENT INVENTORY → SOURCE RETRIEVAL → SYMBOL EXTRACTION → FAMILY CLASSIFICATION → TYPE-SIGNATURE EXTRACTION → SOURCE LINEAGE → DUPLICATE RECONCILIATION → CONFLICT QUARANTINE → 392-SYMBOL COMPLETENESS CHECK → CANONICAL REGISTRY CANDIDATE → SHA-256 REGISTRY IDENTITY → miniConcierge HANDOFF → C0–C4 GOVERNED EXECUTION

## Constraints
1. Search all accessible Daunt02 repositories, not only miniConcierge-cli.
2. Search aliases independently: ALPOmega, ALPomega, ALPω, AlpOmega, ALP Omega, ΩΣ-CIV, 392 tokens, 392 symbols, lexical family, token_signatures, JSON-EBNF, HDC, VSA.
3. Enumerate repositories first and retain the repository list as an acquisition receipt.
4. Search source and documentation surfaces.
5. Inspect relevant files; search snippets are not sufficient evidence.
6. Include historical commits/branches when accessible and materially relevant.
7. Classify evidence as FACT, OBSERVATION, INTERPRETATION, or ASSUMPTION.
8. Every extracted symbol requires token, family, definition when available, type signature when available, repository, path, ref/commit, evidence hash, and locator when available.
9. Merge duplicate symbol claims only when semantic identity is established.
10. Family, signature, or semantic conflicts enter QUARANTINE.
11. Never resolve conflicts by majority vote.
12. Never create placeholders to reach 392.
13. COMPLETE means exactly 392 unique source-backed symbols are verified.
14. If fewer than 392 are recovered, produce the exact missing-symbol set and acquisition gaps.
15. Do not execute arbitrary ALPOmega discovered during acquisition.

## Required DAG
Phase A: repository enumeration → receipt ALPOMEGA-CORPUS-REPO-INVENTORY-001.
Phase B: lexical search across every repository and alias → receipt ALPOMEGA-CORPUS-SEARCH-001.
Phase C: retrieve actual high-signal files.
Phase D: extract candidate symbols across S / O / D / P / F / M / R / L.
Phase E: build candidate → evidence → corroboration → conflict → canonical-candidate identity DAG.
Phase F: hard gate unique_verified_symbols == 392.
Phase G: emit alpomega_registry_candidate.json using schema ALPOmega.SymbolRegistry.v1.
Phase H: emit miniConcierge.ALPOmega.Registry.v1 as READ_ONLY_REGISTRY_HANDOFF.

## Verification
- exactly 392 unique symbols
- zero missing symbols
- zero unclassified symbols
- zero unresolved family conflicts
- every symbol has at least one source
- every source has a content hash
- deterministic ordering
- deterministic canonical JSON
- deterministic registry SHA-256
- duplicates collapse to one canonical row
- conflicts remain quarantined
- incomplete registry cannot pass handoff

## Artifact Set
1. ALPOMEGA-CORPUS-REPO-INVENTORY-001.json
2. ALPOMEGA-CORPUS-SEARCH-001.json
3. ALPOMEGA-SYMBOL-EVIDENCE-001.json
4. ALPOMEGA-CONFLICT-QUARANTINE-001.json
5. ALPOMEGA-SYMBOL-RECONCILIATION-001.json
6. alpomega_registry_candidate.json
7. ALPOMEGA-SYNTHESIS-RECEIPT-001.json
8. miniConcierge.ALPOmega.Registry.v1.json

## miniConcierge Integration Contract
The Python substrate must remain an adapter boundary rather than a second execution engine.
Required interfaces: ALPOmegaSynthesizer for source-backed evidence, deterministic merge, conflict rejection, canonical registry, registry hash, and incomplete-synthesis hard failure; MiniConciergePipe for completeness gating, canonical serialization, payload hashing, injected-sink submission, and verifiable receipt.
The pipe must not fabricate, execute, or reinterpret symbols.

## Mission State
DRAFT → REVIEW → SUBMITTED → AUTHORIZED → EXECUTING → VERIFIED → RECORDED
miniMuse may stop at DRAFT/REVIEW/SUBMITTED. miniConcierge controls AUTHORIZED onward.

## Final Output
Return a human-readable receipt containing repository count, ALPOmega-relevant document count, symbol candidates, unique verified symbols, family distribution, conflicts, missing symbols, registry hash, artifact paths, and miniConcierge handoff disposition.
Do not claim COMPLETE unless the 392-symbol hard gate passes.