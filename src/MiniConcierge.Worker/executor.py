"""Step executor — the closed R5 action set.

A dispatch plan declares steps; each step names an action from the closed
set below. The worker performs exactly the declared action and produces
receipts (log bytes + artifact digests). There is no arbitrary code
execution, no shell, no network fetch: domain task execution (agents,
tools, commands) is a future slice on top of this runtime, not R5.

Actions:
  log    — record the declared input as the step log (the step IS the log).
  digest — compute SHA-256 over the declared input string; the digest is
           recorded as the step's artifact.
  write  — write the declared content to a file under the worker's
           artifact directory ({artifact_dir}/{run_id}/step-{index}-{name}.txt);
           the file's digest is recorded as the step's artifact.

Each execution returns (log_text, artifacts) where artifacts is a list of
(name, bytes). The API computes SHA-256 over the bytes it receives, so
every digest is backed by bytes — a receipt without bytes behind its
digests is an error, not a record.

Failure classification (the worker observed the failure; the retry /
dead-letter policy is the API's):
  transient — an I/O or environment failure worth retrying (e.g. a write
              that failed on disk I/O).
  permanent — the step cannot execute as declared (e.g. an invalid action
              or input the dispatch validation should have caught).
"""

import hashlib
import os
import re

ACTIONS = ("log", "digest", "write")

MAX_INPUT_CHARS = 8000


class ExecutorError(Exception):
    def __init__(self, message, failure_kind):
        super().__init__(message)
        self.failure_kind = failure_kind  # "transient" | "permanent"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")[:64]
    return cleaned or "step"


def execute_step(step, artifact_dir, run_id):
    """Execute one declared step. Returns (log_text, [(name, bytes)])."""
    name = step.get("name") or ""
    action = step.get("action") or ""
    step_index = step.get("stepIndex", 0)
    input_text = step.get("actionInput")

    if action not in ACTIONS:
        raise ExecutorError(
            f"unknown action '{action}' for step '{name}' (closed set: log, digest, write).",
            "permanent",
        )
    if input_text is None or not isinstance(input_text, str):
        raise ExecutorError(f"step '{name}': action input is required.", "permanent")
    if len(input_text) > MAX_INPUT_CHARS:
        raise ExecutorError(f"step '{name}': action input exceeds 8000 characters.", "permanent")

    if action == "log":
        # The step IS the log: the declared message, verbatim.
        return input_text, []

    if action == "digest":
        digest = sha256_hex(input_text.encode("utf-8"))
        artifact_name = f"step-{step_index}-{sanitize_filename(name)}.sha256"
        log_text = f"digest input_sha256={digest}"
        return log_text, [(artifact_name, (digest + "\n").encode("utf-8"))]

    # action == "write"
    filename = f"step-{step_index}-{sanitize_filename(name)}.txt"
    run_dir = os.path.join(artifact_dir, str(run_id))
    content = input_text.encode("utf-8")
    try:
        os.makedirs(run_dir, exist_ok=True)
        path = os.path.join(run_dir, filename)
        with open(path, "wb") as f:
            f.write(content)
    except OSError as exc:
        raise ExecutorError(f"step '{name}': write failed ({exc}).", "transient")
    digest = sha256_hex(content)
    log_text = f"write {filename} sha256={digest}"
    return log_text, [(filename, content)]
