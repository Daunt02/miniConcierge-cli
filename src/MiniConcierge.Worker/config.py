"""Worker configuration — env only, never committed, never logged.

Required (no defaults — a missing value fails fast, never silently
authorizes):
  MINICONCIERGE_WORKER_SESSION_TOKEN — the worker's opaque session token.
    Provisioned by an operator via POST /api/v2/auth/sessions with roles
    ["worker"] (MINIGOVERN_DEV_BOOTSTRAP=true), placed in the worker's
    env, never committed, never in logs. Revocation is the existing
    session revocation (a revoked/expired token claims nothing).
  MINICONCIERGE_WORKER_GRANT_ID — the grant scope the worker claims
    under (the id of an issued, valid grant for the mission it executes).

Optional:
  MINICONCIERGE_API_URL — default http://127.0.0.1:5199.
  MINICONCIERGE_WORKER_ID — default worker-<hostname>-<pid> (a label,
    not a credential; the real identity is the session token).
  MINICONCIERGE_WORKER_ARTIFACT_DIR — default
    ~/workspace/.tmp/miniconcierge-worker-artifacts.
  MINICONCIERGE_WORKER_POLL_SECONDS — default 5 (poll interval when no
    run is available).
"""

import os
import socket

DEFAULT_API_URL = "http://127.0.0.1:5199"


class WorkerConfigError(ValueError):
    """Raised when the worker's env configuration is missing or invalid."""


class WorkerConfig:
    def __init__(self, env=None):
        env = os.environ if env is None else env

        token = (env.get("MINICONCIERGE_WORKER_SESSION_TOKEN") or "").strip()
        if not token:
            raise WorkerConfigError(
                "MINICONCIERGE_WORKER_SESSION_TOKEN is required: provision a "
                "worker session via POST /api/v2/auth/sessions with roles "
                '["worker"] and place the token in the worker env. The '
                "worker never runs without an identity (an unauthenticated "
                "claim path is not a fallback)."
            )
        self.session_token = token

        grant_id = (env.get("MINICONCIERGE_WORKER_GRANT_ID") or "").strip()
        if not grant_id:
            raise WorkerConfigError(
                "MINICONCIERGE_WORKER_GRANT_ID is required: the worker "
                "claims under a grant scope; it never claims without one."
            )
        self.grant_id = grant_id

        self.api_url = (env.get("MINICONCIERGE_API_URL") or DEFAULT_API_URL).strip().rstrip("/")
        if not self.api_url.startswith(("http://", "https://")):
            raise WorkerConfigError("MINICONCIERGE_API_URL must start with http:// or https://.")

        worker_id = (env.get("MINICONCIERGE_WORKER_ID") or "").strip()
        self.worker_id = worker_id or f"worker-{socket.gethostname()}-{os.getpid()}"

        artifact_dir = (env.get("MINICONCIERGE_WORKER_ARTIFACT_DIR") or "").strip()
        self.artifact_dir = os.path.expanduser(
            artifact_dir or "~/workspace/.tmp/miniconcierge-worker-artifacts"
        )

        try:
            poll_seconds = float(env.get("MINICONCIERGE_WORKER_POLL_SECONDS") or "5")
        except ValueError:
            raise WorkerConfigError("MINICONCIERGE_WORKER_POLL_SECONDS must be a number.")
        if poll_seconds <= 0:
            raise WorkerConfigError("MINICONCIERGE_WORKER_POLL_SECONDS must be positive.")
        self.poll_seconds = poll_seconds

    def redacted(self):
        """A log-safe view of the config: the token is never shown."""
        return {
            "api_url": self.api_url,
            "worker_id": self.worker_id,
            "grant_id": self.grant_id,
            "artifact_dir": self.artifact_dir,
            "poll_seconds": self.poll_seconds,
            "session_token": "<set, redacted>",
        }
