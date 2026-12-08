# Architecture

Curated from the canonical positioning brief `MINICONCIERGE-POSITIONING-002`
(accepted Dec 7, 2026), §5 and §11. This page describes the architecture as
it actually stands. It supersedes the old `architecture.md` ("Architecture
Freeze"), which described a Chat-UI / PlannerAgent / ExecutorAgent /
VerifierAgent product that is not what this tree is; that file is not
published.

## One line

miniConcierge is a governed mission execution and verification system:
bounded work under explicit authority, with inspectable evidence of what
ran, under whose authority, and with what result.

## The lifecycle

```
INTAKE → SPECIFICATION → ELIGIBILITY → QUEUING → GOVERNANCE →
EXPLICIT AUTHORIZATION → BOUNDED EXECUTION → VERIFICATION → EVIDENCE → COMPLETION
```

These states are not interchangeable. The distinctions the system enforces
where it can:

- **Specified does not mean authorized.** `govern()` returns ALLOW / DENY /
  REVIEW; outward capabilities are DENIED by standing policy;
  authorization-required nodes need a consumed single-use token.
- **Registered does not mean implemented.** The ontology registry records
  "no directory, code, or artifact exists anywhere" for unbuilt items. Do
  not cite a registry entry as an implementation.
- **Eligible does not mean authorized.** ADMITTED requires `govern()` ALLOW
  plus token consumption for authorization-required nodes; REVIEW never
  executes.
- **Authorized does not mean successfully executed.** Token consumption is
  not execution: preconditions can DEFER, ceilings terminate
  (CEILING-EXCEEDED), nonzero return codes and missing outputs fail
  verification.
- **Execution does not mean verified completion.** SEALED only after verify
  passes and outputs hash; receipts are re-checked against the ledger
  before a seal is confirmed.
- **A receipt does not independently establish the truth of its claims.**
  The kernel spec bans "cryptographically proven"; the correct claim is
  "the substrate attests." Unanchored roots are labeled
  LOCAL_BOOKKEEPING. A full-chain rewrite is undetectable without
  off-device anchoring.
- **A successful response does not establish that an external side effect
  occurred.** Declared local outputs only are verified. An API claiming
  success is out of scope by design; outward effects are refused rather
  than verified.

## Components by actual ownership and implementation

| Component | Status (Nov 11, 2026) | Role |
|---|---|---|
| miniGovern | Synthetic prototype (158/158 tests); mints no authority anywhere | Assigned sole authorization authority by directive (normative, not yet descriptive). Live enforcement is the human operator + MiniCube single-use tokens |
| miniMuse | Implemented; orchestration only | Optional intake/planning/observation interface. Never an authority; never a mandatory boot dependency. Auto-auth deny-by-default |
| miniQueue | Spec DRAFT (design-only); slice-1/2 code exists and passes tests | Mission ordering and dispatch. Never mints authority. Not wired into the MiniCube/miniMuse execution path |
| miniSLM | Code in this repo; no runnable model artifact; proposals only | Local reasoning / decomposition / adaptation. Proposals are not authorization. Not a mandatory kernel dependency |
| miniHDC | Implemented code (hypervector math + FFI); subsystem classification | Reasoning substrate with its own separate hash-chained ledger. Not a kernel subsystem in the authorized sense |
| miniHistory | Name-only as a standalone module | Immutable event history — contract to be defined; no repository; no mission on record |
| miniEvidence | Specified, no code | Canonical evidence intake/integrity/provenance contract — to be defined |
| miniRecord | Specified, no code | Append-only durable execution record contract — to be defined |
| MiniCube | Implemented; C0–C6 verified on-device per receipts | The live execution substrate. Excluded from accepted MVP scope (with a narrow carve-out: the governance/ledger/workload modules under `miniCube/cubed/` remain in scope) |
| Kernel v0.2 §1–§4 | Verified as software models | Normative models (oracle, lattice, harness, sagas/approvals/anchoring). Not wired into the live path |
| s5-scheduler | Scheduler DECLARED, NOT BUILT; breaker module implemented but unwired | Mission batch-stage advancement (declared surface); circuit-breaker enforcement module (no live caller established) |
| DAG execution | Two separate implementations | MiniCube `run_dag` (sequential DAGs); miniConcierge-cli `ExecutionDag` (pydantic, node cap 25, fanout cap 3). No single "DAG engine" |

Kernel v0.2 status: §0 threat model and trust root VERIFIED; §1
constitutional test suite VERIFIED Nov 6 (oracle + 20 falsifying tests);
§2 authority lattice VERIFIED Nov 4 as a standalone model (leases,
delegation, budgets; 30/30 tests); §3 record/replay harness EXECUTED
18/18 (verification status disputed between records); §4 execution
integrity EXECUTED 18/18 (verification held); §5 (marketplace,
reputation, governance economics) deferred. All four sections exist as
software models with software-HMAC receipts (zero hardware trust
weight), single-process, in-memory — not as a production kernel, and
none is wired into the live execution path.

## Data structures

There is no single canonical mission/execution/event/receipt data
structure. What exists:

- **MiniCube 9-field workload contract** (W-1..W-9) — the only enforced
  carrier; validated by `workload.py:validate()`.
- **MiniCube receipts** — 24-column SQLite rows, hash-chained
  (`receipt_id, seq, prev_hash, receipt_hash, …`, 12 closed types, 16
  closed verdicts). The only receipt chain that gates execution.
- **Kernel receipts** — dicts with HMAC-SHA256 under labeled software
  keys; workload digest = SHA-256(canonical workload ‖ inputs); fresh
  UUIDv4 execution_id per execution. Models, not production.
- **miniQueue records** — `QueueEntry` / `AuthorizationRecord` /
  `ClaimRecord` (spec §3, design-only); slice-2 scope envelope.
- **Retired terms:** `EcosystemRun` (defined nowhere) and
  `ExecutionEnvelope` (named only as something NOT created) are retired
  from positioning until and unless defined.

## Mission protocol vs execution environment

The mission protocol (lifecycle, authorization, receipts, evidence) is
distinct from its execution environment (the substrate that runs work).
Today the protocol exists mostly as verified software models (kernel
v0.2) and design (miniQueue spec), while the execution environment that
actually runs work is MiniCube — which is excluded from the accepted
scope. That split is the central architectural fact: the protocol and
the environment are not yet joined in the accepted scope.

## MVP boundary

### In accepted MVP scope

- miniConcierge Mission Protocol Kernel (kernel v0.2 §0–§4 models;
  §5 deferred).
- miniGovern as sole authorization authority (normative assignment;
  implementation is the open gap).
- miniMission lifecycle.
- miniQueue ordering/dispatch (never an authority issuer).
- Sealed receipt + hash-chained ledger + independent audit (as code;
  operational wiring is open).
- The governance/ledger/workload modules under `miniCube/cubed/` only
  (D-004/R6-A carve-out — **PROVISIONAL**: the exact ruling text was
  not located; only a paraphrase exists. See positioning brief OD-03).
- miniMuse as optional intake/planning/observation only, never a boot
  dependency.
- MVP definition (locked Oct 10, 2026): one real intake travels
  membrane → parse → governed execution → sealed receipt → ledger
  audit, end to end, third-party-verifiable, all in scratch.
  Acceptance: MVP_CONDITIONALLY_ACCEPTED (Oct 18, 2026), 10/10 criteria
  DEMONSTRATED under four conditions.

### Explicitly out of MVP scope

- MiniCube execution-runtime project (implementation, installation,
  runtime admission, integration) — excluded. Its relationship to
  miniConcierge is an architectural integration possibility, not an
  accepted dependency.
- HBound, WeUP, TelEvents, RWND, Poole, and unrelated product expansion.
- Kernel §5: marketplace, reputation, governance economics (deferred
  until the kernel is proven).
- miniMuse as a mandatory component or an authority (excluded by
  definition).
- Any dependency whose absence would block acceptance.

### Post-MVP (not in scope, not authorized)

- MiniCube integration as an execution substrate.
- miniQueue wiring into the execution path.
- Hardware-attested keys and external anchoring in production.
- Third-party audit.
- Commercial deployment.

## Known limitations

See `README.md` (status section) and the positioning brief §10. The
material ones for architecture: no governed execution path inside
accepted MVP scope; no canonical evidence/event store (three parallel
receipt stores, ownership undecided); receipts software-keyed and
unanchored; independent verifier exists as code but has no production
call path; no external side-effect verification; authorization identity
is unauthenticated (OS-user-asserted); no concurrency ceiling; circuit
breaker implemented but unwired; s5 scheduler declared, not built.
