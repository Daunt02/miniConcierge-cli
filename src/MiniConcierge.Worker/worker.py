"""The R5 worker: claims runs atomically from the API, executes ONLY
authorized work, and produces receipts.

Protocol (see README.md):
  1. Claim: POST /api/v2/queue/claim {grantId, workerId} with the worker's
     session token (Bearer). 200 -> run + receipt. 404 no-eligible-run ->
     poll. 403 claim-refused -> back off (the grant is invalid).
  2. Execute the run's steps in order with the closed action set
     (executor.py). Each step report extends the claim lease (the step
     report IS the heartbeat in R5 — there is no separate heartbeat
     endpoint among the scope's 8).
  3. Report: POST /api/v2/runs/{id}/steps {stepIndex, status, logText,
     artifacts, workerId, receipt} — the receipt is the one the API
     derived at dispatch, echoed verbatim. A lost response: GET the run
     before re-reporting (the run's stepIndex shows what landed).
  4. Retry: a transient step failure within the API's retry limit moves
     the run to RETRYING; the worker re-executes the step. A permanent
     failure (or the limit reached) dead-letters the run; the worker
     stops that run.
  5. HOLD: a run held by an operator mid-execution refuses step reports
     (409) — the worker stops that run and claims the next one later.

What the worker never does: hold the authority's signing key; issue or
verify grants; present a client-supplied grant (it presents the receipt
the API derived); dispatch (it never calls the dispatch endpoint);
touch the database directly; log its session token.

Standard library only (urllib) — no third-party dependencies.
"""

import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.request

from config import WorkerConfig, WorkerConfigError
from executor import ExecutorError, execute_step

# Back-off after a refused claim (the grant is invalid; polling fast
# would spam the API). The worker keeps polling — a renewed grant makes
# the claim succeed again.
CLAIM_REFUSED_BACKOFF_SECONDS = 30


class ApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"API {status}: {body}")
        self.status = status
        self.body = body


class TransportError(Exception):
    """A network-level failure (not an API response)."""


class UrllibTransport:
    """The real HTTP transport (urllib, stdlib only)."""

    def __init__(self, api_url, session_token, timeout_seconds=30):
        self.api_url = api_url
        self.session_token = session_token
        self.timeout_seconds = timeout_seconds

    def request(self, method, path, body=None):
        url = self.api_url + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {self.session_token}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8") if exc.fp else ""
            try:
                parsed = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            raise ApiError(exc.code, parsed)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TransportError(str(exc))


class Worker:
    def __init__(self, config, transport=None, sleep=time.sleep, log=print):
        self.config = config
        self.transport = transport or UrllibTransport(config.api_url, config.session_token)
        self.sleep = sleep
        self.log = log

    # -- claim / execute one run; returns True when a run was worked on --

    def run_once(self):
        try:
            claimed = self.transport.request(
                "POST",
                "/api/v2/queue/claim",
                {"grantId": self.config.grant_id, "workerId": self.config.worker_id},
            )
        except ApiError as exc:
            if exc.status == 404:
                self.log("no eligible run; polling.")
                return False
            if exc.status == 403:
                self.log(f"claim refused ({exc.body}); backing off.")
                self.sleep(CLAIM_REFUSED_BACKOFF_SECONDS)
                return False
            raise
        status, body = claimed
        run = body["run"]
        receipt = body["receipt"]
        self.log(f"claimed run {run['id']} (mission {run['missionId']}, {len(run['steps'])} steps).")
        self.execute_run(run, receipt)
        return True

    def execute_run(self, run, receipt):
        run_id = run["id"]
        steps = sorted(run["steps"], key=lambda s: s["stepIndex"])
        step_index = run.get("stepIndex", 0)
        while step_index < len(steps):
            step = steps[step_index]
            try:
                log_text, artifacts = execute_step(
                    {
                        "name": step["name"],
                        "action": step["action"],
                        "actionInput": step.get("actionInput"),
                        "stepIndex": step["stepIndex"],
                    },
                    self.config.artifact_dir,
                    run_id,
                )
            except ExecutorError as exc:
                self.log(f"step {step_index} ({step['name']}) failed [{exc.failure_kind}]: {exc}")
                updated = self.report_step(
                    run_id,
                    step_index,
                    "failed",
                    f"step {step['name']} failed: {exc}",
                    [],
                    receipt,
                    failure_kind=exc.failure_kind,
                    failure_reason=str(exc),
                )
                if updated is None:
                    return  # lost contact; stop this run, claim the next one later
                status = updated.get("status")
                if status == "RETRYING":
                    self.log(f"run {run_id} retrying step {step_index}.")
                    self.sleep(1)
                    continue  # re-execute the same step
                self.log(f"run {run_id} ended as {status}.")
                return
            updated = self.report_step(
                run_id,
                step_index,
                "completed",
                log_text,
                artifacts,
                receipt,
            )
            if updated is None:
                return  # lost contact; stop this run, claim the next one later
            status = updated.get("status")
            if status == "REFUSED":
                # The API refused the report (lease expired, run held,
                # receipt unverified): the run is not ours to continue.
                self.log(f"run {run_id} step report refused; stopping.")
                return
            steps = sorted(updated.get("steps", steps), key=lambda s: s["stepIndex"])
            if status == "COMPLETED":
                self.log(f"run {run_id} COMPLETED.")
                return
            if status in ("DEAD_LETTER", "CANCELLED"):
                self.log(f"run {run_id} ended as {status}.")
                return
            if status == "HOLD":
                self.log(f"run {run_id} is HOLD; stopping.")
                return
            step_index = updated.get("stepIndex", step_index + 1)

    def report_step(self, run_id, step_index, status, log_text, artifacts, receipt,
                    failure_kind=None, failure_reason=None):
        """Report one step. Returns the updated run dict, or None when the
        report's outcome could not be established (lost contact)."""
        body = {
            "stepIndex": step_index,
            "status": status,
            "logText": log_text,
            "artifacts": [
                {"name": name, "contentBase64": base64.b64encode(content).decode("ascii")}
                for name, content in artifacts
            ],
            "failureKind": failure_kind,
            "failureReason": failure_reason,
            "workerId": self.config.worker_id,
            "receipt": receipt,
        }
        try:
            code, resp = self.transport.request(
                "POST", f"/api/v2/runs/{run_id}/steps", body
            )
            return resp["run"] if "run" in resp else resp
        except ApiError as exc:
            # The API refused the report (409 invalid-transition /
            # lease-expired / receipt-unverified, 403 worker-mismatch):
            # the run is not ours to continue. Stop this run.
            self.log(f"step report refused ({exc.status}): {exc.body}")
            return {"status": "REFUSED"}
        except TransportError as exc:
            # Lost contact: the report may or may not have landed. GET
            # the run before re-reporting — the run's stepIndex shows
            # what landed.
            self.log(f"lost contact during step report ({exc}); re-reading the run.")
            try:
                code, resp = self.transport.request("GET", f"/api/v2/runs/{run_id}")
            except (ApiError, TransportError) as exc2:
                self.log(f"could not re-read run {run_id} ({exc2}); stopping.")
                return None
            run = resp["run"] if "run" in resp else resp
            landed = run.get("stepIndex", 0)
            if landed > step_index:
                self.log(f"step {step_index} landed (run at step {landed}).")
                return run
            self.log(f"step {step_index} did not land; the worker will re-report on the next claim.")
            return None

    def run_forever(self):
        self.log(f"worker {self.config.worker_id} starting (api {self.config.api_url}).")
        self.log(f"config: {self.config.redacted()}")
        try:
            while True:
                try:
                    worked = self.run_once()
                except (ApiError, TransportError) as exc:
                    self.log(f"claim loop error: {exc}")
                    worked = False
                if not worked:
                    self.sleep(self.config.poll_seconds)
        except KeyboardInterrupt:
            self.log("worker stopping.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="miniConcierge R5 worker (claim + execute).")
    parser.add_argument("--once", action="store_true",
                        help="claim and execute one run, then exit")
    parser.add_argument("--api-url", default=None,
                        help="override MINICONCIERGE_API_URL")
    args = parser.parse_args(argv)
    try:
        config = WorkerConfig()
    except WorkerConfigError as exc:
        print(f"worker config error: {exc}", file=sys.stderr)
        return 2
    if args.api_url:
        config.api_url = args.api_url.rstrip("/")
    worker = Worker(config)
    if args.once:
        try:
            worker.run_once()
        except (ApiError, TransportError) as exc:
            print(f"worker error: {exc}", file=sys.stderr)
            return 1
        return 0
    worker.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
