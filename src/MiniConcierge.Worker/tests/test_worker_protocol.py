"""Worker protocol: claim / execute / report against a fake transport
(no live API). Covers: no-work poll, refused claim, in-order execution
with the receipt echoed verbatim, transient retry, permanent dead-letter,
refused step report, lost-contact re-read (landed vs not-landed)."""

import base64

import pytest

from config import WorkerConfig
from worker import ApiError, TransportError, Worker

ENV = {
    "MINICONCIERGE_WORKER_SESSION_TOKEN": "tok-test",
    "MINICONCIERGE_WORKER_GRANT_ID": "grant-1",
    "MINICONCIERGE_WORKER_ID": "worker-test",
    "MINICONCIERGE_WORKER_ARTIFACT_DIR": "/tmp/worker-test-artifacts",
}


def make_run(steps):
    return {
        "id": "run-1",
        "missionId": "mission-1",
        "status": "RUNNING",
        "stepIndex": 0,
        "steps": steps,
    }


def step(i, action="log", name=None, input_text="hello"):
    return {
        "id": f"s{i}",
        "stepIndex": i,
        "name": name or f"step-{i}",
        "action": action,
        "actionInput": input_text,
        "status": "PENDING",
    }


class FakeTransport:
    """Scripted transport: each entry is (method, path, response) where
    response is (status, body) or an exception to raise."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        assert self.script, f"unexpected request {method} {path}"
        exp_method, exp_path, response = self.script.pop(0)
        assert (method, path) == (exp_method, exp_path), (
            f"expected {exp_method} {exp_path}, got {method} {path}"
        )
        if isinstance(response, Exception):
            raise response
        return response


def make_worker(script):
    sleeps = []
    worker = Worker(
        WorkerConfig(dict(ENV)),
        transport=FakeTransport(script),
        sleep=sleeps.append,
        log=lambda *a: None,
    )
    return worker, sleeps


def test_no_eligible_run_returns_false():
    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", ApiError(404, {"error": {"code": "no_eligible_run"}})),
    ])
    assert worker.run_once() is False


def test_refused_claim_backs_off():
    worker, sleeps = make_worker([
        ("POST", "/api/v2/queue/claim", ApiError(403, {"error": {"code": "claim_refused"}})),
    ])
    assert worker.run_once() is False
    assert sleeps == [30]


def test_claim_executes_steps_in_order_and_echoes_receipt(tmp_path):
    receipt = {"receiptId": "r1", "signature": "sig", "payload": {"a": 1}}
    run = make_run([step(0, input_text="one"), step(1, input_text="two")])
    completed_run = dict(run, status="COMPLETED", stepIndex=2)

    def step_report(i, text):
        return (
            "POST",
            "/api/v2/runs/run-1/steps",
            (200, {"run": dict(run, status="RUNNING", stepIndex=i + 1)}),
        )

    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
        step_report(0, "one"),
        ("POST", "/api/v2/runs/run-1/steps", (200, {"run": completed_run})),
    ])
    assert worker.run_once() is True

    calls = worker.transport.calls
    assert len(calls) == 3
    # Every step report echoes the receipt verbatim and the worker id.
    for call in calls[1:]:
        body = call[2]
        assert body["receipt"] == receipt
        assert body["workerId"] == "worker-test"
    assert calls[1][2]["logText"] == "one"
    assert calls[2][2]["logText"] == "two"


def test_transient_failure_retries_same_step():
    receipt = {"receiptId": "r1"}
    run = make_run([step(0, action="write", input_text="data")])
    retrying = dict(run, status="RETRYING", stepIndex=0)
    completed = dict(run, status="COMPLETED", stepIndex=1)

    # The write step fails transiently the first time: force it by pointing
    # the artifact dir at a file (not a directory).
    import os

    env = dict(ENV, MINICONCIERGE_WORKER_ARTIFACT_DIR="/etc/hostname")
    worker = Worker(
        WorkerConfig(env),
        transport=FakeTransport([
            ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
            ("POST", "/api/v2/runs/run-1/steps", (200, {"run": retrying})),
            # On retry the worker re-executes; the artifact dir is still
            # broken, so it fails again — the API dead-letters it.
            ("POST", "/api/v2/runs/run-1/steps",
             (200, {"run": dict(run, status="DEAD_LETTER", stepIndex=0)})),
        ]),
        sleep=lambda s: None,
        log=lambda *a: None,
    )
    assert worker.run_once() is True
    failed_bodies = [c[2] for c in worker.transport.calls[1:]]
    assert all(b["status"] == "failed" for b in failed_bodies)
    assert all(b["failureKind"] == "transient" for b in failed_bodies)


def test_permanent_failure_dead_letters_and_stops():
    receipt = {"receiptId": "r1"}
    run = make_run([step(0, action="exec", input_text="id")])  # not in the closed set
    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
        ("POST", "/api/v2/runs/run-1/steps",
         (200, {"run": dict(run, status="DEAD_LETTER", stepIndex=0)})),
    ])
    assert worker.run_once() is True
    body = worker.transport.calls[1][2]
    assert body["status"] == "failed"
    assert body["failureKind"] == "permanent"


def test_refused_step_report_stops_run():
    receipt = {"receiptId": "r1"}
    run = make_run([step(0), step(1)])
    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
        ("POST", "/api/v2/runs/run-1/steps",
         ApiError(409, {"error": {"code": "invalid_transition"}})),
    ])
    assert worker.run_once() is True
    # The worker made exactly one step report and stopped (no step 1).
    assert len(worker.transport.calls) == 2


def test_lost_contact_then_step_landed_continues():
    receipt = {"receiptId": "r1"}
    run = make_run([step(0, input_text="one"), step(1, input_text="two")])
    after_first = dict(run, status="RUNNING", stepIndex=1)
    completed = dict(run, status="COMPLETED", stepIndex=2)
    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
        ("POST", "/api/v2/runs/run-1/steps", TransportError("connection reset")),
        ("GET", "/api/v2/runs/run-1", (200, {"run": after_first})),
        ("POST", "/api/v2/runs/run-1/steps", (200, {"run": completed})),
    ])
    assert worker.run_once() is True
    # Step 0 was reported once (the lost one) and step 1 once: no duplicate.
    assert len(worker.transport.calls) == 4
    assert worker.transport.calls[3][2]["logText"] == "two"


def test_lost_contact_then_step_not_landed_stops():
    receipt = {"receiptId": "r1"}
    run = make_run([step(0), step(1)])
    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
        ("POST", "/api/v2/runs/run-1/steps", TransportError("connection reset")),
        ("GET", "/api/v2/runs/run-1", (200, {"run": dict(run, stepIndex=0)})),
    ])
    assert worker.run_once() is True
    assert len(worker.transport.calls) == 3


def test_artifact_content_is_base64_of_bytes(tmp_path):
    receipt = {"receiptId": "r1"}
    run = make_run([step(0, action="digest", input_text="abc")])
    worker, _ = make_worker([
        ("POST", "/api/v2/queue/claim", (200, {"run": run, "receipt": receipt})),
        ("POST", "/api/v2/runs/run-1/steps",
         (200, {"run": dict(run, status="COMPLETED", stepIndex=1)})),
    ])
    worker.run_once()
    artifacts = worker.transport.calls[1][2]["artifacts"]
    assert len(artifacts) == 1
    decoded = base64.b64decode(artifacts[0]["contentBase64"])
    assert decoded.decode().strip() == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
