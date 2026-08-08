# ALPω C0-C4 Governance Gate Pipeline & Memory Substrate

## 1. Multi-Agent Roles
- **CabDriver (Sovereign Proposer):** Acoustic receiver mapping human intent to ALPω DAG proposals.
- **BusDriver (Deterministic Executor):** Coral graph navigator executing task operations deterministically.
- **Sentinel (Policy Enforcement Gateway):** Gatekeeper blocking unauthorized depth access.

## 2. Checkpoint Gate Pipeline Matrix
```
RAW_INPUT ──> [C0_SCHEMA] ──> [C1_PLAN] ──> [C2_SIM] ──> [C3_VERIFY] ──> [C4_SEAL (DIGESTCAPSULE)]
```

- **C0_SCHEMA (Intake Validation):** EBNF syntax, lexical family check, and token sanity.
- **C1_PLAN (Semantic Resolution):** Policy stack authorization (`ALLOW`/`DENY`, `noselfsend`, `no_self_approve`).
- **C2_SIM (Speculative Bounding):** Entropy quarantine and measurement assertions ($\nabla \text{drift} < 0.20$).
- **C3_VERIFY (Quorum Approval):** Multi-agent consensus verification and WORM ledger hash pre-check.
- **C4_SEAL (Immutable Payload):** Cryptographic Ed25519 payload signing and DIGESTCAPSULE generation.

## 3. Token Unit Boxes (TUBz) Abyssal Substrate
- **TUB Structure:** $\text{TUB} = \langle \text{span}, \text{hv}, \text{hooks}, \text{seal} \rangle$
- **Context Hypervector ($\text{hv}$):** $D = 16\text{k}-64\text{k}$ bit-packed hypervector.
- **Sonar Sketches ($\text{hooks}$):** 128-bit SimHash sketch for $O(k)$ candidate filtering.
- **Cryptographic Anchor ($\text{seal}$):** $\text{tubSeal} = H(\text{canonicalTUBBytes} \parallel \text{ConfigHash})$.
