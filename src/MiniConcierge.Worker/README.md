# miniConcierge R5 Worker

A local Python worker that claims runs atomically from the miniConcierge
API and executes ONLY authorized work, producing receipts (log bytes +
artifact digests). Standard library only — no third-party dependencies,
$0 new spend.

## What the worker is

The execution side of R5. The API (miniGovern authority + miniQueue
dispatch) decides what is authorized; the worker performs the declared
steps and receipts them. It never authorizes anything.

## Provisioning (operator)

1. Create a worker session (dev bootstrap; the authority assigns roles —
   a client never self-assigns one):

   ```bash
   export MINIGOVERN_DEV_BOOTSTRAP=true
   curl -s -X POST http://127.0.0.1:5199/api/v2/auth/sessions \
     -H 'Content-Type: application/json' \
     -d '{"roles":["worker"]}'
   # -> { "sessionId": "...", "token": "...", "roles": ["worker"], ... }
   ```

2. Place the token and the grant scope in the worker's environment
   (env only — never committed, never logged):

   ```bash
   export MINICONCIERGE_WORKER_SESSION_TOKEN='<token>'
   export MINICONCIERGE_WORKER_GRANT_ID='<grant id the worker claims under>'
   export MINICONCIERGE_API_URL='http://127.0.0.1:5199'
   export MINICONCIERGE_WORKER_ID='worker-01'   # optional label
   ```

3. Run:

   ```bash
   python3 worker.py            # claim loop until Ctrl-C
   python3 worker.py --once     # claim and execute one run, then exit
   ```

Revocation is the existing session revocation (a revoked/expired token
claims nothing). A long-running worker needs its token re-provisioned
when the 8h session lifetime expires — that is an operational limit of
reusing R4's session authority, not a worker defect.

## Claim protocol

1. `POST /api/v2/queue/claim {grantId, workerId}` with the session token.
   - `200` — run + receipt (the receipt the API derived at dispatch).
   - `404` — no eligible run; poll again after `MINICONCIERGE_WORKER_POLL_SECONDS` (default 5).
   - `403` — claim refused (the grant is invalid); back off 30s and retry.
2. Execute the run's steps in order with the closed action set
   (`executor.py`): `log` / `digest` / `write`. The worker performs
   exactly the declared action and receipts it. Domain task execution
   (agents, tools, commands) is a future slice, NOT R5.
3. `POST /api/v2/runs/{id}/steps {stepIndex, status, logText, artifacts,
   workerId, receipt}` — the receipt is echoed verbatim; the API
   verifies it against the STORED grant. Each step report extends the
   claim lease (the step report IS the heartbeat in R5 — there is no
   separate heartbeat endpoint among the scope's 8).
4. A lost step-report response: the worker GETs the run first — the
   run's `stepIndex` shows what landed — before re-reporting. It never
   re-executes a step blindly.
5. A transient step failure within the API's retry limit (3 retries,
   4 executions max) moves the run to RETRYING; the worker re-executes
   the step. A permanent failure, or the limit reached, dead-letters
   the run; the worker stops that run.
6. HOLD: a run held by an operator mid-execution refuses step reports
   (409) — the worker stops that run; the run resumes on the same
   worker's live lease or is re-claimed, with its exact step index
   preserved.

## Lease

- Claim lease: 60s (API setting `Queue:ClaimLeaseSeconds`), heartbeat
  interval 15s (`Queue:HeartbeatIntervalSeconds` — the step report is
  the heartbeat). 60s is 4x the heartbeat: a step that takes under a
  minute never loses its lease; a crashed worker's run is re-queued
  within a minute.
- Max run duration: 3600s (API setting `Queue:MaxExecutionDurationSeconds`).

## What the worker never does

- Hold the authority's signing key; issue or verify grants; present a
  client-supplied grant (it presents the receipt the API derived).
- Dispatch (it never calls the dispatch endpoint).
- Touch the database directly (the API is the only store).
- Log its session token (config has a redacted view).

## Files

- `worker.py` — claim loop + step driver (urllib, stdlib only).
- `executor.py` — the closed action set (`log` / `digest` / `write`).
- `config.py` — env-only config; required values fail fast, never default.
- `requirements.txt` — empty by design (stdlib only); pytest is for the tests.
- `tests/` — pytest: executor / config / protocol (fake transport, no live API).
