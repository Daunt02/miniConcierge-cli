"""Config: required values fail fast, the token is never logged."""

import pytest

from config import WorkerConfig, WorkerConfigError

BASE_ENV = {
    "MINICONCIERGE_WORKER_SESSION_TOKEN": "tok-test",
    "MINICONCIERGE_WORKER_GRANT_ID": "00000000-0000-0000-0000-000000000001",
}


def test_defaults():
    cfg = WorkerConfig(dict(BASE_ENV))
    assert cfg.api_url == "http://127.0.0.1:5199"
    assert cfg.worker_id.startswith("worker-")
    assert cfg.poll_seconds == 5
    assert cfg.artifact_dir.endswith("miniconcierge-worker-artifacts")


def test_missing_token_fails_fast():
    env = dict(BASE_ENV)
    del env["MINICONCIERGE_WORKER_SESSION_TOKEN"]
    with pytest.raises(WorkerConfigError, match="SESSION_TOKEN"):
        WorkerConfig(env)


def test_missing_grant_id_fails_fast():
    env = dict(BASE_ENV)
    del env["MINICONCIERGE_WORKER_GRANT_ID"]
    with pytest.raises(WorkerConfigError, match="GRANT_ID"):
        WorkerConfig(env)


def test_bad_api_url_rejected():
    env = dict(BASE_ENV, MINICONCIERGE_API_URL="127.0.0.1:5199")
    with pytest.raises(WorkerConfigError, match="http"):
        WorkerConfig(env)


def test_non_positive_poll_rejected():
    env = dict(BASE_ENV, MINICONCIERGE_WORKER_POLL_SECONDS="0")
    with pytest.raises(WorkerConfigError, match="positive"):
        WorkerConfig(env)


def test_redacted_view_never_shows_token():
    cfg = WorkerConfig(dict(BASE_ENV))
    view = cfg.redacted()
    assert "tok-test" not in str(view)
    assert view["session_token"] == "<set, redacted>"
