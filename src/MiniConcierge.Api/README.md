# MiniConcierge.Api — FIX-001-S1 + R4 (miniGovern authority)

First .NET vertical slice for MC-MASTER-COMPLETION-001: mission intake →
persist in PostgreSQL → read back, with data surviving an API restart.

R4 adds the authorization authority (miniGovern) in the API: real identity,
durable authority records, Ed25519-signed grants issued by the authority
only, and the enforcement point at the API boundary. Every endpoint now
requires a valid session (no valid session → 401, state unchanged).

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
  another tenant.
- `GET /missions` — list, newest first, tenant-scoped.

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
export MINIGOVERN_DEV_BOOTSTRAP=true
dotnet test tests/MiniConcierge.Api.Tests
```

Integration tests run against the real local PostgreSQL (no mocks, no
Testcontainers — Docker is unavailable in this environment). The test
fixture truncates the authority tables + `missions` in
`miniconcierge_fix001_test` before each test class and never touches
`miniconcierge_fix001`.

## Out of scope in S1

No Vue/React frontend, no miniGovern / miniQueue / miniJudge / miniHDC, no
auth provider, no GitHub integration, no Python workers, no inference, no CI
workflow changes, no deploy. Each is a separate slice with its own
authorization.

## Out of scope in R4

R5 execution runtime (dispatch/hold/resume/abort, lifecycle state machine)
— R4 defines the dispatch gate contract only. R6 evidence verification.
R7–R9. The evaluator port (E1). The outbox relay. Vue/React, Netlify, the
v03 cockpit. O5/O6 hosting. The charter amendment. CI workflow changes.
