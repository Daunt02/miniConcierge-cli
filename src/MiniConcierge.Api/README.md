# MiniConcierge.Api — FIX-001-S1 + R4 (miniGovern authority) + R5 (execution runtime) + R6 (evidence verification)

First .NET vertical slice for MC-MASTER-COMPLETION-001: mission intake →
persist in PostgreSQL → read back, with data surviving an API restart.

R4 adds the authorization authority (miniGovern) in the API: real identity,
durable authority records, Ed25519-signed grants issued by the authority
only, and the enforcement point at the API boundary. Every endpoint now
requires a valid session (no valid session → 401, state unchanged).

R5 adds the execution runtime (miniQueue in the API + a local Python
worker): authorized dispatch, atomic claim, step receipts, HOLD/resume/
abort, retry/dead-letter, fan-out, and the queue — all against real
PostgreSQL, all gated on the R4 authority. The SIMULATED path stays only
as an explicit labeled simulation mode; every R5 run is `executionKind:
'LIVE'`.

R6 adds real evidence verification (miniEvidence in the API): durable
capsules and evidence items, real Ed25519 signing with a distinct
evidence key, a Merkle root computed over real artifact digests, a
verification path that actually recomputes and checks (never asserts),
and the C4 completion-gate conjunct enforced at RUNNING → COMPLETED —
a run completes only with C4 ALLOW. No run completes without a sealed,
verified capsule.

**Slice-only security posture (read this first):** this API binds to
**localhost only** (`http://127.0.0.1:5199`). That is a slice-only property
and is **not** a production design. Do not expose this API beyond 127.0.0.1
without a hosting decision (O5/O6, separate).

## Endpoints

### Missions (S1, now session-authenticated)

- `POST /missions` — body `{ "objective": "...", "scope": "...",
  "acceptanceCriteria": "..." }` (`objective` required). Optional
  `Idempotency-Key` header: a retry with the same key returns the mission
  already accepted (same id) instead of creating a second row. Returns `201`.
  Requires an authenticated session; the principal is recorded as the
  mission's origin. Mission creation does NOT require a grant (intake
  precedes authorization).
- `GET /missions/{id}` — `200` with the mission, `404` when unknown or in
  another tenant. R5: the mission read includes its run links (`runs`:
  run id + status + execution kind + grant id + C4 seal-pending state +
  step index); the gate decisions are on the run read
  (`GET /api/v2/runs/{id}`). R6: each run link also carries the latest
  capsule id (`capsuleId`, null while unsealed).
- `GET /missions` — list, newest first, tenant-scoped (each mission with
  its run links).

### Authorization (R4, base /api/v2/)

- `POST /api/v2/auth/sessions` — dev bootstrap: create a principal +
  session. Env-gated (`MINIGOVERN_DEV_BOOTSTRAP=true`) and localhost-only.
  The ONLY endpoint that accepts a role parameter (roles are assigned by
  the authority at session creation). Returns the session token once.
- `GET /api/v2/auth/session` — resolve the current session → principal.
- `POST /api/v2/auth/requests` — create an authorization request.
- `GET /api/v2/auth/requests` — list requests (tenant-scoped; approvers see
  their tenant's requests).
- `POST /api/v2/auth/requests/{id}/approve` — approve (approver role; the
  requester may never approve their own request; dual approval when
  required).
- `POST /api/v2/auth/requests/{id}/deny` — deny (reason recorded).
- `POST /api/v2/auth/grants/issue` — miniGovern only: issue a signed grant.
  Requires C1 ALLOW + dual approval if required. Returns the SIGNED grant.
- `GET /api/v2/auth/grants/{id}` — read one grant (incl. derived status,
  signature validity, and the authority's public key).
- `POST /api/v2/auth/grants/{id}/revoke` — revoke (reason recorded; bumps
  `consentVersion`; writes the revocation ledger entry).
- `GET /api/v2/policy/active` — read the active policy (version + hash).

### Execution runtime (R5, base /api/v2/)

- `POST /api/v2/runs/dispatch` — dispatch an authorized mission. Body
  `{ "missionId", "grantId", "priority": 50, "steps": [{ "name", "action":
  "log"|"digest"|"write", "input" }] }`; the `Idempotency-Key` header is
  REQUIRED (a replay returns the existing run, `200`; a fresh dispatch
  `201`). The grant is revalidated server-side at the moment of the call
  (C1 via the seam + C3); the caller must be the grantee. An invalid
  grant refuses the dispatch (403, error code `grant-invalid`, specific
  reason in `reasonCode`, e.g. `grant-expired`) and moves the mission to
  BLOCKED (or AWAITING_APPROVAL when the spec changed).
- `GET /api/v2/runs/{id}` — read one run (tenant-scoped).
- `POST /api/v2/runs/{id}/steps` — worker step report (role `worker`).
  Body `{ "stepIndex", "status": "completed"|"failed", "logText",
  "artifacts": [{ "name", "contentBase64" }], "failureKind",
  "failureReason", "workerId", "receipt" }`. The receipt is the one the
  API derived at dispatch, echoed verbatim; it must verify against the
  STORED grant (a client-supplied grant is refused, 403). Every report
  extends the claim lease (the step report IS the heartbeat).
- `POST /api/v2/runs/{id}/hold` — HOLD a RUNNING run with exact state
  (step index, partial outputs, receipts so far). Optional body
  `{ "partialOutputs": <any JSON value> }`.
- `POST /api/v2/runs/{id}/resume` — resume a HOLD run: a live lease
  resumes to RUNNING on the same worker; a lapsed lease resumes to
  QUEUED for re-claim. A revoked/expired grant blocks resume (403) and
  the mission goes BLOCKED.
- `POST /api/v2/runs/{id}/abort` — abort (QUEUED/RUNNING/HOLD/RETRYING →
  CANCELLED). Fail-safe: NO grant revalidation — a revoked grant must
  never trap a run in HOLD. Requires the grantee or an approver.
- `GET /api/v2/queue/items` — the queue (tenant-scoped): ordered by
  priority DESC / enqueued ASC, positions recomputed live. The list is
  the admission record — eligible AND ineligible items, each with its
  reason; it does not reorder the queue.
- `POST /api/v2/queue/claim` — worker claim (role `worker`). Body
  `{ "grantId", "workerId" }`. Atomic: one statement, one row, one
  worker (`FOR UPDATE SKIP LOCKED`); a lost race changes no state. The
  grant is revalidated FOR ITS GRANTEE (the worker is not the grantee)
  + C3 + CAS consent-version match; a refusal rolls the claim back (the
  run stays QUEUED) and is recorded as `RUN_CLAIM_REFUSED`.

### Evidence verification (R6, base /api/v2/)

- `POST /api/v2/runs/{id}/seal` — request the C4 seal for a run whose
  steps passed and receipts are captured. Invokes the C4 check (seal +
  verification path); on ALLOW creates (or returns) the capsule and
  completes the run; on DENY the run does NOT complete (stays RUNNING,
  `c4SealPending` true, refusal recorded) and the response is `409`
  with the decision + reason code + diagnostics. Requires the grantee
  or an approver.
- `GET /api/v2/capsules/{id}` — read one capsule (Merkle root, digest,
  signature, keyId, verification status + latest verification).
- `GET /api/v2/capsules?missionId=` — list capsules for a mission,
  newest first.
- `POST /api/v2/capsules/{id}/verify` — run the verification path on a
  capsule (recompute leaves + root, verify the signature, replay from
  stored records). Returns `200` with the real verdict (`VERIFIED` or
  `FAILED` — a FAILED verification is a result, not an error) and
  persists the attempt (verification record + hash-chained ledger entry
  + outbox row, same transaction). Replay has no separate endpoint: it
  is an operation of the verification service, exercised through this
  endpoint and the acceptance tests.
- `GET /api/v2/evidence/public-key` — the evidence public key
  (`keyId` + base64 public key), so any consumer can verify a capsule
  signature without the API's help.

## R4 slice decisions (recorded)

### O7 — session scheme: opaque server-side sessions
The session token is `sess_` + base64url(32 random bytes). Only its SHA-256
hash is stored (`principals.session_token_hash`); the raw token is returned
once at creation and never stored. Rationale: revocation is a single row
update (a revoked session authorizes nothing from that call on); no token
parsing; no key confusion with the grant-signing keys; expiry is enforced
server-side on every call (default 8h, `Authority:SessionLifetimeHours`).
A signed-JWT scheme was not chosen: it would need a separate revocation
story (denylist) to satisfy R4-AC9's spirit, and the server-side session
already provides one.

### Ed25519 mechanism: BouncyCastle.Cryptography 2.7.0
`Ed25519Signer` / `Ed25519PrivateKeyParameters` /
`Ed25519PublicKeyParameters`, restored from the local NuGet cache (no
network dependency). Real Ed25519; no timestamp in the signature input; the
signature covers the canonical grant body; any consumer can verify a grant
against miniGovern's public key (returned with every grant read).

### Key provisioning (dev)
Generate a 32-byte seed and keep it out of the repo:

```sh
openssl rand 32 | base64 | tr -d '\n' > ~/.secrets/minigovern-dev-ed25519.key
chmod 600 ~/.secrets/minigovern-dev-ed255.key
export MINIGOVERN_KEY_FILE="$HOME/.secrets/minigovern-dev-ed255.key"
# or: export MINIGOVERN_ED25519_PRIVATE_KEY="$(cat ~/.secrets/minigovern-dev-ed255.key)"
```

A committed or default credential is a defect, not a shortcut. The API
fails fast at startup when no key is configured (an ephemeral key would
break signature verification across restarts). The key must never appear in
the repo, the client bundle, or logs.

### The C1/C3 seam — NOT the port
`IAuthorizationEvaluator` is the frozen seam the evaluator port (E1,
separate slice) plugs into. The shipped implementation
(`AuthorizationEvaluator`, version `r4-seam-1`) is the authority's minimal
issuance-check implementation: grant-required for WRITE/TRANSACT, expiry,
revocation, policy version, spec binding, dual approval, forbidden
capabilities, `transactEnabled` default false. It is labeled in code as the
seam, not the port. The port slice replaces its internals behind the frozen
interface and adopts the grant↔receipt mapping by reference.

### Grant ↔ receipt
The grant is the issuance record (durable, signed) — it is the authority.
The receipt (`AuthorizationReceipt`) is the execution-time artifact derived
from a valid grant at dispatch/claim time. A receipt without a stored,
valid grant behind it verifies as false. The receipt is NEVER the authority.

### Outbox relay (deferred)
`outbox_rows` accumulate with `published_at_utc` null until the relay slice
exists. The atomic-write rule holds (state change + outbox row in the same
transaction); publication is deferred, not hidden.

## R5 slice decisions (recorded)

### Worker identity: R4's opaque session (O7), role "worker"
The worker authenticates with a session token provisioned by an operator
via `POST /api/v2/auth/sessions` with roles `["worker"]` (dev bootstrap),
placed in the worker's env as `MINICONCIERGE_WORKER_SESSION_TOKEN` — never
committed, never logged. Revocation is the existing session revocation (a
revoked/expired worker session claims nothing — the middleware 401s before
any handler runs). Rationale: it reuses R4's verified session authority —
no new secret scheme, no new table, real revocation, least-privilege via
the role check. Operational limit: a long-running worker needs its token
re-provisioned when the 8h session lifetime expires. The worker never
holds the authority's signing key, never issues or verifies grants, never
presents a client-supplied grant, never dispatches, never touches the
database directly.

### Claim lease + heartbeat
`Queue:ClaimLeaseSeconds` 60, `Queue:HeartbeatIntervalSeconds` 15 (the
step report IS the heartbeat — there is no separate heartbeat endpoint
among the scope's 8). Rationale: local workers, steps bounded-fast; 60s
is 4x the heartbeat, so a step that takes under a minute never loses its
lease, and a crashed worker's run is re-queued within a minute (lazy
sweep on the claim path).

### Retry policy
`Queue:MaxStepRetries` 3 (4 executions max per step), `Queue:MaxExecutionDurationSeconds`
3600. A transient failure within the limit moves the run to RETRYING with
a NEW idempotency key (`idem_<missionId>_<attempt>`); at the limit, or on
a permanent failure, the run dead-letters (`RUN_DEAD_LETTERED` + terminal
ledger entry).

### C4 completion gate: ENFORCED (R6)
A run completes only when its steps pass, its receipts are captured,
AND the C4 check ALLOWs. The completion transition calls the C4 check
(seal + verification path); without ALLOW the run does NOT complete —
it stays RUNNING with all steps done, `c4SealPending` true, and the
refusal recorded (reason + diagnostics on the run's gate decisions and
in a `C4_COMPLETION_REFUSED` outbox row). No state is lost: the
operator repairs the evidence and re-requests the seal via
`POST /api/v2/runs/{id}/seal`. The R5 deferral ("DEFINED, NOT YET
ENFORCED", `c4Enforced: false`, `c4SealPending: true` on completion)
is superseded by R6.

### GitHub Actions is NOT the execution engine
GitHub Actions is CI + repository-native jobs only. There is no Actions
execution workflow in this slice; the runtime is the API + the local
Python worker (`src/MiniConcierge.Worker/`).

### The Python worker
`src/MiniConcierge.Worker/` — `worker.py` (claim loop + step driver,
stdlib only), `executor.py` (the closed action set: `log` / `digest` /
`write` — the worker performs exactly the declared action and receipts
it; domain task execution is a future slice), `config.py` (env-only;
required values fail fast, never default). See its README for the claim
protocol and provisioning.

## R6 slice decisions (recorded)

### Ed25519 mechanism: REUSE R4's BouncyCastle 2.7.0 (demonstrated, not re-decided)
The same primitive R4 proved for grants signs and verifies capsule
digests in the API on this VM (sign a capsule digest, verify it with
the public key, verify a forged signature fails — see the R6 receipt's
mechanism demonstration). No timestamp in any signature input: the
signed payload is the capsule digest only, and Ed25519 is
deterministic — the same digest always produces the same signature.
If the mechanism had proved unsuitable for any R6 need, the slice
would have been BLOCKED on that question, not substituted with a
timestamped hash (the audit's C4 finding forbids exactly that).

### Evidence key provisioning (dev)
Generate a DISTINCT 32-byte seed for the evidence key (never reuse
miniGovern's grant-signing key — a grant-signing key that also seals
capsules would let a capsule signature be mistaken for a grant, and
vice versa) and keep it out of the repo:

```sh
openssl rand 32 | base64 | tr -d '\n' > ~/.secrets/minievidence-dev-ed25519.key
chmod 600 ~/.secrets/minievidence-dev-ed255.key
export MINIEVIDENCE_KEY_FILE="$HOME/.secrets/minievidence-dev-ed255.key"
# or: export MINIEVIDENCE_ED25519_PRIVATE_KEY="$(cat ~/.secrets/minievidence-dev-ed255.key)"
```

The key id is `minievidence-ed25519-primary` (config `Evidence:KeyId`).
A committed or default credential is a defect, not a shortcut. The API
fails fast at startup when no evidence key is configured. The key must
never appear in the repo, the client bundle, or logs. The public key is
published via `GET /api/v2/evidence/public-key`.

### Key rotation: capsules stay verifiable under their stored public key
The capsule stores the evidence public key that signed it. The
verification path verifies against the capsule's STORED key, not the
currently configured key — so a capsule sealed under a retired key
still verifies after rotation. Rotation freezes the old keyId for NEW
seals only; old capsules are never re-sealed automatically. A dual-key
verification window is future work.

### C4 refusal semantics: the run STAYS RUNNING
On a C4 DENY at completion the run stays RUNNING (all steps complete),
the reason + diagnostics are recorded, `c4SealPending` stays true, and
no state is lost. BLOCKED was not chosen: it would conflate a
repairable verification failure with an authorization failure (R5's
meaning of BLOCKED) and would need a separate unblock path; RUNNING
keeps the seal-retry path open without inventing a new status. A
RUNNING run with all steps complete cannot accept further step reports
(step-not-found) and is subject to the claim-lease sweep (re-queued on
lease expiry) — the seal endpoint accepts RUNNING, QUEUED, and
COMPLETED-with-pending runs.

### Digest-anchored leaves (honest limitation)
R5 stores step log digests and artifact digests, not the log text or
artifact bytes — the bytes the API received at step-report time are not
persisted. Step/artifact Merkle leaves are therefore digest-anchored:
the leaf IS the stored digest, and verification re-reads the stored
digest from the `run_steps` row. Tampering a stored digest still fails
verification (the recomputed root differs). A general content store
that makes leaf bytes re-readable is R3's remaining work (general
evidence store), not this slice. The recomputable leaves (intake
receipt, DAG spec, gate decisions) ARE recomputed from stored rows at
verify time, and replay recomputes the capsule's input/policy/output
hashes from stored records — tampering a stored record fails replay.

### The C4 check — NOT the port
`IEvidenceVerifier` is the frozen C4 evaluation interface the
evaluator port (E1, separate slice) plugs into. The shipped
implementation (`EvidenceVerificationService` + `C4EvaluationService`,
version `miniEvidence-c4-v1`) is the evidence-verification
implementation: mandatory-digest checks + seal + the verification path
+ ALLOW/DENY. It is labeled in code as the evidence-verification
implementation, not the port. The port slice replaces its internals
behind the frozen interface and adopts it by reference.

### Replay has no separate endpoint
Replay is an operation of the verification service (recompute
input/policy/output hashes from stored records), exercised through the
verify endpoint and the acceptance tests. A separate endpoint would
duplicate the verify path's contract and invite callers to treat
replay as a substitute for verification.

## Out of scope in R4

R7–R9. The evaluator port (E1). The outbox relay. Vue/React, Netlify,
the v03 cockpit. O5/O6 hosting. The charter amendment. CI workflow
changes. (R5 execution runtime and R6 evidence verification are no
longer out of scope — they are these slices.)

## Prerequisites

- .NET SDK 8.0.x (`DOTNET_ROOT=~/workspace/dotnet` in this VM). The repo
  pins SDK 8.0.427 via `global.json`.
- PostgreSQL 16, cluster `16 main` on port 5432 (started with
  `pg_ctlcluster 16 main start`).

## Provisioning (as done for this slice)

```sh
# Start the cluster (needs the postgres system user; run as root or via sudo)
pg_ctlcluster 16 main start

# One-time: least-privilege role + databases (replace <password>)
su postgres -c "psql -c \"CREATE ROLE miniconcierge_api LOGIN PASSWORD '<password>';\" \
  -c \"CREATE DATABASE miniconcierge_fix001 OWNER miniconcierge_api;\" \
  -c \"CREATE DATABASE miniconcierge_fix001_test OWNER miniconcierge_api;\""
```

The connection string is **never committed**. Set it per shell:

```sh
export PGPASSWORD='<password>'
# or: export MINICONCIERGE_API_CONNECTION='Host=127.0.0.1;Port=5432;Database=miniconcierge_fix001;Username=miniconcierge_api;Password=<password>'
```

## Run

```sh
export DOTNET_ROOT=~/workspace/dotnet PATH=~/workspace/dotnet:$PATH
export PGPASSWORD='<password>'
export MINIGOVERN_KEY_FILE="$HOME/.secrets/minigovern-dev-ed25519.key"
export MINIEVIDENCE_KEY_FILE="$HOME/.secrets/minievidence-dev-ed25519.key"
export MINIGOVERN_DEV_BOOTSTRAP=true   # only for local dev bootstrap
dotnet run --project src/MiniConcierge.Api
# Listens on http://127.0.0.1:5199
```

## Self-test (AC1–AC8, S1 regression — now session-authenticated)

```sh
export PGPASSWORD='<password>'
export MINIGOVERN_DEV_BOOTSTRAP=true
# 1. Create a session (dev bootstrap) and keep the token:
TOKEN=$(curl -s -X POST http://127.0.0.1:5199/api/v2/auth/sessions \
  -H 'Content-Type: application/json' \
  -d '{"displayName":"dev","tenantId":"dev-tenant","roles":["requester","approver"]}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["sessionToken"])')
# 2. Unauthenticated call -> 401:
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:5199/missions \
  -H 'Content-Type: application/json' -d '{"objective":"x"}'
# -> 401
# 3. Authenticated round-trip:
curl -s -X POST http://127.0.0.1:5199/missions \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: slice-smoke-001' \
  -d '{"objective":"Prove the FIX-001-S1 round-trip"}'
# -> 201 with an id; note the id
curl -s http://127.0.0.1:5199/missions/<id> -H "Authorization: Bearer $TOKEN"
# -> identical payload
# Stop the API (Ctrl-C), restart it, GET again -> identical payload.
# Row check (direct, not via the API):
PGPASSWORD='<password>' psql -h 127.0.0.1 -U miniconcierge_api \
  -d miniconcierge_fix001 -c "SELECT id, objective FROM missions;"
```

## Tests

```sh
export DOTNET_ROOT=~/workspace/dotnet PATH=~/workspace/dotnet:$PATH
export PGPASSWORD='<password>'   # tests use database miniconcierge_fix001_test
export MINIGOVERN_ED25519_PRIVATE_KEY='<base64 32-byte seed>'  # tests need a signing key
export MINIEVIDENCE_ED25519_PRIVATE_KEY='<base64 32-byte seed>'  # distinct evidence test key
export MINIGOVERN_DEV_BOOTSTRAP=true
dotnet test tests/MiniConcierge.Api.Tests
```

Integration tests run against the real local PostgreSQL (no mocks, no
Testcontainers — Docker is unavailable in this environment). The test
fixture truncates the authority tables + `missions` in
`miniconcierge_fix001_test` before each test class and never touches
`miniconcierge_fix001`. R5 adds `R5ExecutionTests` (17 tests: full LIVE
run, idempotency, admission refusal, claim race, lease expiry, receipt +
worker binding, retry/dead-letter, HOLD/resume/abort, fan-out, queue
ordering, mission run links, R4 regression) — they build clean but **cannot execute on this
VM**: `dotnet test` fails to connect its testhost after 90s (the AC12
environmental block recorded in R4; reproduced for R5, 0 tests executed).
The live-API evidence in the R5 receipt (curl sequence, worker end-to-end,
restart survival, `psql` read-backs) is recorded as live-API evidence,
never as `dotnet test` evidence.

## Out of scope in S1

No Vue/React frontend, no miniGovern / miniQueue / miniJudge / miniHDC, no
auth provider, no GitHub integration, no inference, no CI workflow
changes, no deploy. Each is a separate slice with its own authorization.
(The Python worker is R5, not S1.)
