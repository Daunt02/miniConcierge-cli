"""Deterministic Retry Strategy Hardening (UM-2.36 §2.5).

Retries are allowed only when:
    - Adapter ``idempotent == True``
    - ``nondeterminism_source != POLICY``
    - Retry bound <= ``EffectivePolicy.max_retries``
    - Retry schedule is a deterministic function of seed
"""
from __future__ import annotations

import hashlib

from mini_concierge.cli.core.adapter_manifest import AdapterManifest
from mini_concierge.cli.core.drift_point import DriftPoint
from mini_concierge.cli.core.policy_compiler import EffectivePolicy


def can_retry(
    adapter: AdapterManifest,
    drift_point: DriftPoint | None,
    effective_policy: EffectivePolicy,
    attempt: int,
) -> bool:
    """Return whether a retry is permitted for the given attempt index.

    Attempts are 1-indexed (the first invocation is attempt 1). A retry is
    allowed when all four UM-2.36 §2.5 conditions hold.
    """
    if not adapter.idempotent:
        return False

    if drift_point is not None and drift_point.nondeterminism_source == "POLICY":
        return False

    if attempt > effective_policy.max_retries:
        return False

    return True


def deterministic_retry_delay(seed: int, attempt: int) -> float:
    """Compute a deterministic backoff delay (seconds) from (seed, attempt).

    Schedule is a pure function of seed + attempt, guaranteeing reproducible
    retry timing across replays.
    """
    raw = f"{seed}:{attempt}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    # Map digest bytes to a stable float in [0.1, 2.0].
    base = int(digest[:8], 16) / float(0xFFFFFFFF)
    return round(0.1 + base * 1.9, 4)
