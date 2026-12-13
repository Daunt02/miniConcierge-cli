"""Shared fixtures for the kairos reflex tests (slice 011).

Path setup: the repo root (for the top-level ``miniHDC`` package)
and ``src/`` (for ``mini_concierge``) go on sys.path, matching the
repo's pyproject package layout.

Corpus resolution: the filed 010 corpus is repo-resident since the
010 harness commit (865dc77) under ``tools/kairos-calibration/`` —
the in-repo copies are byte-identical to the mission's filed corpus.
Resolution order for each input: env var ->
``<repo>/tools/kairos-calibration/...`` (the in-repo default) ->
the mission's filed paths (fallback, so mission-side runners keep
working unchanged). If none exists, corpus-dependent tests fail
loudly with the env var named — a silent skip could hide a missing
regression run.
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (str(REPO_ROOT), str(REPO_ROOT / "src")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

MISSION_DIR = Path.home() / "workspace" / "missions" / "MINIHDC-HARDEN-001"

TOPIC_TOKENS = ("roadmap", "milestone", "sprint", "budget", "hiring", "deadline", "scope", "review")


def corpus_dir() -> Path:
    env = os.environ.get("MINIHDC_010_CORPUS_DIR")
    candidates = []
    if env:
        candidates.append(Path(env))
    candidates.append(REPO_ROOT / "tools" / "kairos-calibration" / "corpus")
    candidates.append(REPO_ROOT.parent / "010" / "010-corpus")
    candidates.append(MISSION_DIR / "010" / "010-corpus")
    for candidate in candidates:
        if (candidate / "scenarios.json").is_file():
            return candidate
    raise FileNotFoundError(
        "010 regression corpus not found (looked in: "
        + ", ".join(str(c) for c in candidates)
        + "). The corpus is repo-resident under "
        "tools/kairos-calibration/corpus/; set MINIHDC_010_CORPUS_DIR "
        "to override."
    )


def filed_kappa_file() -> Path:
    env = os.environ.get("MINIHDC_010_KAPPA_FILE")
    candidates = []
    if env:
        candidates.append(Path(env))
    candidates.append(
        REPO_ROOT
        / "tools/kairos-calibration/results/frames_kappa_heldout.jsonl"
    )
    candidates.append(
        MISSION_DIR
        / "010-worktree/tools/kairos-calibration/results/frames_kappa_heldout.jsonl"
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "filed held-out kappa outputs not found (looked in: "
        + ", ".join(str(c) for c in candidates)
        + "). The filed outputs are repo-resident under "
        "tools/kairos-calibration/results/; set MINIHDC_010_KAPPA_FILE "
        "to override."
    )


def filed_kappa_only_csv() -> Path:
    env = os.environ.get("MINIHDC_010_KAPPA_ONLY_CSV")
    candidates = []
    if env:
        candidates.append(Path(env))
    candidates.append(
        REPO_ROOT / "tools/kairos-calibration/results/sweep_kappa_only.csv"
    )
    candidates.append(MISSION_DIR / "010" / "010-sweep-kappa-only.csv")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "filed kappa-only sweep CSV not found (looked in: "
        + ", ".join(str(c) for c in candidates)
        + "). The filed CSV is repo-resident under "
        "tools/kairos-calibration/results/; set "
        "MINIHDC_010_KAPPA_ONLY_CSV to override."
    )


@pytest.fixture(scope="session")
def corpus_path() -> Path:
    return corpus_dir()


@pytest.fixture()
def stepping_clock():
    """Deterministic injectable clock: fixed start, +20 ms per call."""
    state = {"now": datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)}

    def clock():
        current = state["now"]
        state["now"] = current + timedelta(milliseconds=20)
        return current

    return clock
