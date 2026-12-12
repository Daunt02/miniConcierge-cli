"""Kairos :157 kappa computation — MEASUREMENT HARNESS ONLY.

This module implements the whitepaper :157 formula exactly:

    kappa(t) = E_dialogue(t) / max(v(t), epsilon) * Relevance(H(t))

It is measurement scaffolding, not the production reflex path (proposal
D-010-1). It defines NO production constant and must NOT be imported by
the implementation slice; that slice creates the KairosBus/FLRT module
per contract §2 and decides reuse vs rewrite of this computation,
recording the decision in its own receipt.

Operational definitions (D-010-2) — the calibration result is
conditional on these; each is recorded, not assumed:

- v(t): velocity in TRACE v_t UNITS — the raw numbers of the whitepaper
  trace JSON (15-33 in the ramp, 5 at the firing frame). The whitepaper
  never defines v_t units (OF-010-1, ungrounded). epsilon is a numerical
  guard only (1e-6 trace units); the corpus minimum v is 5, so epsilon
  never binds.
- E_dialogue(t) = E_SCALE * a(t), where a(t) in [0, 1] is the frame's
  dialogue-activity level (scenario parameter: 1.0 = fluent speech,
  ~0.15-0.25 = pause) and E_SCALE is a harness calibration constant in
  energy units. The whitepaper gives NO definition or units for
  E_dialogue; E_SCALE is chosen so the kappa distribution on a
  whitepaper-shaped reference scenario spans the whitepaper's own kappa
  range (0.40-1.12) — see CALIBRATION.md. The kappa scale is
  conditional on it (OF-009-2).
- Relevance(H(t)) = cosine similarity between H_frame(t) and H_topic,
  where H_frame(t) is the additive superposition (bundle_additive) of
  the frame's active token hypervectors (deterministic, dimension 1024,
  HDC-DENSE-FLOAT) and H_topic is the additive superposition of the
  scenario's topic tokens. Basis: miniHDC engine primitives at the pin
  (Hypervector.similarity, bundle_additive). NOTE: bundle_additive is
  the legacy additive superposition, NOT spec (majority vote) — chosen
  because the frame token count varies and ( requires odd N and raises
  on ties; the Relevance term needs a continuous superposition, not a
  bipolar vote. The choice is recorded; a different choice would move
  the kappa scale.

The threshold is NEVER a module constant here. Every function that
needs a threshold takes it as a REQUIRED parameter and raises
ValueError on None — fail loud, never silently default (contract §3,
acceptance criterion 6). The named threshold constant must not
appear anywhere in this harness's code (grep-checked by
test_harness.py).
"""

import math
import sys
import time
from pathlib import Path

# Repo root (parent of tools/) goes on sys.path so `miniHDC` imports.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from miniHDC.engine import Hypervector  # noqa: E402

# ---------------------------------------------------------------------------
# Calibration constants (harness-only, recorded — see CALIBRATION.md)
# ---------------------------------------------------------------------------

#: Dialogue-energy scale, in energy units. Chosen by calibration against
#: the whitepaper's own kappa range on a whitepaper-shaped reference
#: scenario. Ungrounded in the documents; the kappa scale is conditional
#: on it (OF-009-2).
E_SCALE = 75.0

#: Numerical guard for max(v(t), epsilon). Never binds in the corpus
#: (minimum v is 5 trace units).
EPSILON = 1e-6

#: Hypervector dimension for the Relevance term (HDC-DENSE-FLOAT default).
DIMENSION = 1024

#: The 20 ms loop budget, in milliseconds (whitepaper :165-169).
BUDGET_MS = 20.0


# ---------------------------------------------------------------------------
# The three terms
# ---------------------------------------------------------------------------

def dialogue_energy(activity: float) -> float:
    """E_dialogue(t) = E_SCALE * a(t).

    ``activity`` is the frame's dialogue-activity level in [0, 1]
    (scenario parameter). Raises on out-of-range input.
    """
    if not 0.0 <= activity <= 1.0:
        raise ValueError(f"activity out of [0, 1]: {activity!r}")
    return E_SCALE * activity


def velocity_term(v: float) -> float:
    """1 / max(v(t), epsilon), with v in trace v_t units."""
    if v < 0:
        raise ValueError(f"v(t) must be non-negative, got {v!r}")
    return 1.0 / max(v, EPSILON)


def relevance(frame_vector: Hypervector, topic_vector: Hypervector) -> float:
    """Relevance(H(t)) = cosine similarity of H_frame(t) to H_topic."""
    return frame_vector.similarity(topic_vector)


def kappa(activity: float, v: float,
          frame_vector: Hypervector,
          topic_vector: Hypervector) -> float:
    """kappa(t) = E_dialogue(t) / max(v(t), epsilon) * Relevance(H(t))."""
    return dialogue_energy(activity) * velocity_term(v) * relevance(
        frame_vector, topic_vector)


# ---------------------------------------------------------------------------
# Threshold handling — fail loud, never silently default
# ---------------------------------------------------------------------------

def require_threshold(threshold) -> float:
    """Return the threshold as a float, or raise.

    The threshold is a REQUIRED harness parameter. A missing value
    fails loud (contract §3); there is no default anywhere in this
    harness — not 0.8, not 0.95, not a SENTINEL value.
    """
    if threshold is None:
        raise ValueError(
            "threshold is required: no default exists (Option C ruling; "
            "contract §3). Pass an explicit threshold value.")
    return float(threshold)


def kappa_gate(kappa_value: float, threshold) -> bool:
    """The kappa gate: kappa > threshold (STRICT `>`, EDFT kappa only).

    kappa exactly equal to the threshold does NOT fire (contract §4,
    falsifier test T-C-4 analogue).
    """
    return kappa_value > require_threshold(threshold)


# ---------------------------------------------------------------------------
# Tick evaluation with budget + fallback (whitepaper :169 step 5)
# ---------------------------------------------------------------------------

def evaluate_tick(frame, topic_vector, threshold,
                  force_delay_ms: float = 0.0):
    """Evaluate one 20 ms tick.

    Computes kappa, the velocity condition, the stress condition, and
    the compound trigger (AND of all three). Returns a dict with the
    outcome and the elapsed time in milliseconds.

    If the evaluation cannot complete inside the 20 ms budget, the
    loop yields Silence (fallback), never a late reflex. ``force_delay_ms``
    is a TEST HOOK ONLY (used by the fallback demonstration): an
    injected delay that forces the tick over budget.
    """
    started_ns = time.perf_counter_ns()
    threshold = require_threshold(threshold)

    if force_delay_ms:
        time.sleep(force_delay_ms / 1000.0)

    k = kappa(frame["activity"], frame["v_t"],
              frame["vector"], topic_vector)
    vel_ok = velocity_condition(frame["v_t"], frame.get("v_prev"))
    stress_ok = stress_condition(frame["stress"])
    gate_ok = k > threshold
    fired = gate_ok and vel_ok and stress_ok

    elapsed_ms = (time.perf_counter_ns() - started_ns) / 1e6
    if elapsed_ms > BUDGET_MS:
        return {"outcome": "FALLBACK_SILENCE", "kappa": k,
                "fired": False, "elapsed_ms": elapsed_ms,
                "reason": "over-budget"}
    return {"outcome": "REFLEX" if fired else "SILENCE", "kappa": k,
            "fired": fired, "elapsed_ms": elapsed_ms,
            "reason": "evaluated"}


def velocity_condition(v: float, v_prev) -> bool:
    """M4 velocity condition: v drops >= 80% within one 20 ms tick, OR
    v(t) <= 5. Units: trace v_t units (ungrounded, OF-010-1)."""
    if v <= 5:
        return True
    if v_prev is not None and v_prev > 0:
        return (v_prev - v) / v_prev >= 0.80
    return False


def stress_condition(stress: float) -> bool:
    """M4 stress condition: stress >= 0.85 on the trace JSON `stress`
    field (0.0-1.0 scale). The bundle pack's `stress_tensor_norm` is
    taken to be the same field (assumption with basis, not a verified
    identity — see README.md)."""
    return stress >= 0.85


# ---------------------------------------------------------------------------
# Cost measurement
# ---------------------------------------------------------------------------

def measure_kappa_cost(frames, topic_vectors, n_repeats: int = 1):
    """Measure the end-to-end kappa computation cost per tick.

    ``frames`` is a list of frame dicts with ``activity``, ``v_t`` and
    ``vector`` keys; ``topic_vectors`` maps scenario id -> topic vector.
    Returns a dict with mean / p95 / max milliseconds per tick, the
    tick count, and per-term costs (E term, v term, Relevance term),
    each measured separately over the same frames.
    """
    if n_repeats < 1:
        raise ValueError("n_repeats must be >= 1")
    elapsed = []
    e_times, v_times, r_times = [], [], []
    for _ in range(n_repeats):
        for frame in frames:
            topic = topic_vectors[frame["scenario_id"]]

            t0 = time.perf_counter_ns()
            e = dialogue_energy(frame["activity"])
            t1 = time.perf_counter_ns()
            vt = velocity_term(frame["v_t"])
            t2 = time.perf_counter_ns()
            r = relevance(frame["vector"], topic)
            t3 = time.perf_counter_ns()
            _k = e * vt * r
            t4 = time.perf_counter_ns()

            e_times.append((t1 - t0) / 1e6)
            v_times.append((t2 - t1) / 1e6)
            r_times.append((t3 - t2) / 1e6)
            elapsed.append((t4 - t0) / 1e6)

    def _stats(xs):
        xs = sorted(xs)
        n = len(xs)
        p95 = xs[min(n - 1, int(math.ceil(0.95 * n)) - 1)]
        return {"mean_ms": sum(xs) / n, "p95_ms": p95,
                "max_ms": xs[-1], "n": n}

    return {"kappa": _stats(elapsed),
            "e_dialogue_term": _stats(e_times),
            "velocity_term": _stats(v_times),
            "relevance_term": _stats(r_times),
            "budget_ms": BUDGET_MS}
