# MiniConcierge.Api — FIX-001-S1

First .NET vertical slice for MC-MASTER-COMPLETION-001: mission intake →
persist in PostgreSQL → read back, with data surviving an API restart.

**Slice-only security posture (read this first):** this API has **no
authentication** and binds to **localhost only** (`http://127.0.0.1:5199`).
That is acceptable for a local development slice and is **not** a production
design. Authorization (miniGovern) is a follow-on slice. Do not expose this
API beyond 127.0.0.1 without it.

## Endpoints (3 only)

- `POST /missions` — body `{ "objective": "...", "scope": "...",
  "acceptanceCriteria": "..." }` (`objective` required). Optional
  `Idempotency-Key` header: a retry with the same key returns the mission
  already accepted (same id) instead of creating a second row. Returns `201`.
- `GET /missions/{id}` — `200` with the mission, `404` when unknown.
- `GET /missions` — list, newest first.

## Prerequisites

- .NET SDK 8.0.x (`DOTNET_ROOT=~/workspace/dotnet` in this VM).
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
dotnet run --project src/MiniConcierge.Api
# Listens on http://127.0.0.1:5199
```

## Self-test (AC1–AC8)

```sh
export PGPASSWORD='<password>'
curl -s -X POST http://127.0.0.1:5199/missions \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: slice-smoke-001' \
  -d '{"objective":"Prove the FIX-001-S1 round-trip"}'
# -> 201 with an id; note the id
curl -s http://127.0.0.1:5199/missions/<id>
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
dotnet test tests/MiniConcierge.Api.Tests
```

Integration tests run against the real local PostgreSQL (no mocks, no
Testcontainers — Docker is unavailable in this environment). The test
fixture truncates `missions` in `miniconcierge_fix001_test` before each test
class and never touches `miniconcierge_fix001`.

## Out of scope in S1

No Vue/React frontend, no miniGovern / miniQueue / miniJudge / miniHDC, no
auth provider, no GitHub integration, no Python workers, no inference, no CI
workflow changes, no deploy. Each is a separate slice with its own
authorization.
