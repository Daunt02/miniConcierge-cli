# Roadmap

Where the work stands and what comes next. Dates are as recorded in the
cited documents; this page does not re-date them.

## The MVP definition (locked Oct 10, 2026)

One real intake travels membrane → parse → governed execution → sealed
receipt → ledger audit, end to end, third-party-verifiable, all in
scratch. Due Oct 31, 2026.

Acceptance: **MVP_CONDITIONALLY_ACCEPTED (Oct 18, 2026)** — 10/10
criteria DEMONSTRATED under four conditions. The four slice receipts in
`receipts/` are the evidence for that acceptance; see `VERIFY.md` for
how to check them. Conditional acceptance is not production readiness
and does not authorize commercial use.

## The release roadmap (ratified Oct 18, 2026)

Source: `MINISUITE-RELEASE-ROADMAP-2026-10-17.md` (miniSuite release
roadmap, ratified by Benjamin Oct 18, 2026). Its phases are sequencing,
not authorization: each phase needs its own authorization, and
completion of one phase does not authorize the next. Stage 2/3 targets
and pricing in that document are hypotheses for interviews and pilots,
not commitments. Competitor claims, prices, dates, and probability
judgments in it are the draft's hypotheses, not verified facts.

| Phase | Window | Work | Exit gate |
|---|---|---|---|
| A — Establish a trustworthy baseline | Oct 17–19, 2026 | Locate the canonical, accessible source repository and exact commit; reconcile MVP requirements with code, tests, and mission receipts; list remaining blockers | A reproducible baseline and a bounded list of remaining blockers |
| B — Complete the execution path | Oct 20–24, 2026 | Integrate intake, parsing, authorization, sandboxed execution; expired/missing/invalid/out-of-scope authority cannot permit execution; receipt + ledger provenance preserved | Integrated workflow runs end to end in scratch-only conditions with negative cases enforced |
| C — Prove the result independently | Oct 25–28, 2026 | Newly authorized full execution; verify sealed receipt and ledger from persisted evidence; test replay, expiry, tampering, partial failure, restart/reload; record limitations, never silently waive failed checks | Reproducible evidence accepted by an independent verifier |
| D — Package the proof | Oct 29–31, 2026 | Document installation, execution, verification, failure recovery; repeatable demonstration and machine-readable evidence artifacts; explicit capability matrix (implemented / tested / unimplemented) | Another engineer can reproduce the demonstrated result without relying on verbal assurances |

What stays out of the MVP: the MiniCube execution-runtime project;
any requirement for miniMuse to be present for core operation; new
standalone products without a demonstrated dependency; unproven
advanced retrieval or hypervector features not necessary for the
vertical slice; enterprise dashboards, broad multi-tenant deployment,
expansive integrations; a generalized autonomous self-improvement
loop. Rule: complete the governed execution spine before adding more
architecture.

## CLI releases in this tree (from CHANGELOG.md)

- **v2.36.0 — ΔDeterminism (Deterministic Hardening & Drift Finalization).**
  MC-090 EventLog (append-only, canonicalized, typed execution stream;
  EventLog hash is the authoritative run hash); MC-040 AdapterManifest
  (adapter version + schema-hash pinning); MC-041
  EnvironmentFingerprint; MC-042 ModelConfig (deterministic model
  settings, temperature 0 / top_p 1); MC-050 DriftPoint (typed drift
  taxonomy); MC-070 PolicyCompiler (compiled EffectivePolicy with
  Effect Algebra); Actor Message Protocol finalization; Acceptance
  Check DSL; ScrapeAllowed snapshot modes. Backward compatible with
  v2.35 capsules. TRANSACT effects remain disabled. Formal (TLA+)
  verification deferred.
- **Unreleased — v2.36.2 Phase 1 (miniSLM L1-cache / ΔDeterminism +
  Gemma3 hardening).** MC-D2 TUB config-hash; MC-D3 EvidenceIndex;
  MC-D4/D5 miniSLM L1 cache; MC-D6 ModelConfigValidator; MC-A1 Gemma3
  profile; MC-A2 prompt-template registry; MC-A3 overflow decay; MC-A4
  vocabulary freeze; MC-A6 citations; P0-6 EventLog v2 semantics.
  Tests: `test_phase1_slm_hardening.py`, `test_p06_eventlog_semantics.py`.
- **v0.1.0 (2026-06-23).** Functional CLI namespaces: `pack`,
  `execution`, `ledger`, `civ`, `worker`, `minibuild`, `matrix`; sealed
  WORM TUBz capsules; HMAC verification; local sandbox HVM execution
  simulation; compliance receipt engine; spectral gap detector.

## Commercial validation — not yet done

Before any commercial claim is made, all of the following must exist
(positioning brief §12):

1. Accepted positioning — done (POSITIONING-002 accepted Dec 7, 2026).
2. Exactly one selected wedge — done (AI/dev operations, Dec 7, 2026).
3. ≥30 qualified prospects — done as a discovery list (Dec 7, 2026);
   the list itself is internal and is not published here.
4. Live, verifiable public evidence surface — **this repository is
   that surface. It closes only after live verification from outside
   the build environment.**
5. Pricing and packaging — does not exist.
6. Window — the MUSE-OUTREACH-001 window (Nov 9–Dec 8, 2026) slipped
   to Dec 31, 2026 by Benjamin's ruling.
7. First pilot — a future outcome, not a current result.

No external contact may occur before the evidence surface is live and
verified. No customer commitment has been made.

## Next: fabric v1 review — Dec 31, 2026

The next dated review is the **fabric v1 review, due Dec 31, 2026**.
Its scope is the capability fabric (taxonomy, adapters, and the
evidence surface) as it stands at that date — not a relaunch of the
MVP, and not an authorization to build anything new. Any work
following from it needs its own authorization.

## What is not on this roadmap

- Commercial deployment, pricing, or a launch date. None exists.
- Third-party audit. Required before commercial claims (positioning
  brief §13); not commissioned.
- Hardware-attested keys and external anchoring in production.
- MiniCube integration as an execution substrate, and miniQueue wiring
  into the execution path. Both need their own defined slices and
  authorizations.
