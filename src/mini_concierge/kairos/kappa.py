"""Production EDFT kappa computation for the Kairos reflex path.

Implements the whitepaper :157 formula exactly:

    kappa(t) = E_dialogue(t) / max(v(t), epsilon) * Relevance(H(t))

This is a fresh production implementation (MINIHDC-HARDEN-001 slice
011, determination D-011-3: REWRITE). It does not import, and was not
copied from, the 010 calibration harness (D-010-1); it implements the
same operational definitions the calibration measured on (D-010-2),
because the adopted threshold default (0.56, 010 delivery acceptance)
is conditional on them:

- E_dialogue(t) = E_DIALOGUE_SCALE * a(t), where a(t) in [0, 1] is the
  frame's dialogue-activity level. The whitepaper gives no definition
  or units for E_dialogue; the scale is fixed at 75.0 by the 010
  calibration (smallest candidate putting the warranted-frame kappa
  10th percentile inside the ruled sweep grid — see the 010 harness's
  CALIBRATION.md, filed with slice 010). The scale is a fixed named
  constant here, NOT configurable: changing it changes the kappa
  scale and voids the adopted default; any change requires
  re-calibration (OF-009-2 remains OPEN — the kappa scale is
  conditional on this operationalization).
- v(t) is in trace v_t units (the whitepaper trace JSON numbers;
  OF-010-1: ungrounded). epsilon is a numerical guard only.
- Relevance(H(t)) is the cosine similarity of the frame's token
  superposition to the topic superposition, via miniHDC
  ``Hypervector.similarity`` over ``bundle_additive`` superpositions of
  CRC32-seeded token vectors (dimension 1,024, HDC-DENSE-FLOAT).
  ``bundle_additive`` is the legacy additive superposition, not the
  spec majority-vote bundle: the frame token count varies and
  majority vote requires odd N and raises on ties; Relevance needs a
  continuous superposition. This choice is part of the calibrated
  operationalization and is preserved deliberately.

The equivalence bar (011 proposal I2): this computation must
reproduce the 010 harness's kappa outputs on all 2,400 filed corpus
frames within 1e-12, or the slice reports BLOCKED.
"""

import math
import time
import zlib
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from miniHDC.engine import Hypervector

#: Dialogue-energy scale, in energy units. Fixed by the 010
#: calibration (see module docstring); not configurable in this
#: slice. Provenance: 010 harness CALIBRATION.md (candidates
#: 25/50/75/100/150; 75 is the smallest putting the warranted-frame
#: kappa 10th percentile inside the ruled grid [0.5, 1.2]).
E_DIALOGUE_SCALE = 75.0

#: Numerical guard for max(v(t), epsilon), in trace v_t units. Never
#: binds on the filed corpus (minimum v is 5).
EPSILON = 1e-6

#: Hypervector dimension for the Relevance term (HDC-DENSE-FLOAT
#: default, as calibrated).
DIMENSION = 1024

# Per-process token-vector cache: a token's hypervector is built once
# and reused for every frame carrying it.
_token_cache: dict[str, Hypervector] = {}


def token_seed(token: str) -> int:
    """Stable seed for a token: CRC32 of its UTF-8 bytes.

    Deterministic across runs, machines, and processes (Python's
    salted ``hash()`` is never used).
    """
    return zlib.crc32(token.encode("utf-8")) & 0xFFFFFFFF


def token_vector(token: str) -> Hypervector:
    """The fixed hypervector for one token (cached per process)."""
    vec = _token_cache.get(token)
    if vec is None:
        vec = Hypervector.random(dimension=DIMENSION, seed=token_seed(token))
        _token_cache[token] = vec
    return vec


def superposition(tokens: Sequence[str]) -> Hypervector:
    """Additive superposition of a token sequence's hypervectors.

    Raises ValueError on an empty sequence: with no tokens the
    Relevance term is undefined, and the production path must not
    silently invent one (the loop rejects zero-token frames as
    invalid before kappa is computed).
    """
    token_list = list(tokens)
    if not token_list:
        raise ValueError("cannot superpose zero tokens: Relevance undefined")
    return Hypervector.bundle_additive([token_vector(t) for t in token_list])


def dialogue_energy(activity: float) -> float:
    """E_dialogue(t) = E_DIALOGUE_SCALE * a(t), a(t) in [0, 1]."""
    if not math.isfinite(activity) or not 0.0 <= activity <= 1.0:
        raise ValueError(f"activity out of [0, 1]: {activity!r}")
    return E_DIALOGUE_SCALE * activity


def velocity_factor(v: float) -> float:
    """1 / max(v(t), epsilon), with v in trace v_t units."""
    if not math.isfinite(v) or v < 0:
        raise ValueError(f"v(t) must be finite and non-negative, got {v!r}")
    return 1.0 / max(v, EPSILON)


def relevance(frame_vector: Hypervector, topic_vector: Hypervector) -> float:
    """Relevance(H(t)): cosine similarity of frame to topic."""
    return frame_vector.similarity(topic_vector)


def compute_kappa(
    activity: float,
    v: float,
    frame_vector: Hypervector,
    topic_vector: Hypervector,
) -> float:
    """kappa(t) = E_dialogue(t) / max(v(t), epsilon) * Relevance(H(t)).

    EDFT kappa only (whitepaper :157) — never SENTINEL kappa.
    """
    return (
        dialogue_energy(activity)
        * velocity_factor(v)
        * relevance(frame_vector, topic_vector)
    )


def kappa_for_frame(
    activity: float,
    v: float,
    tokens: Sequence[str],
    topic_vector: Hypervector,
) -> tuple[float, Hypervector]:
    """Kappa for one frame's tokens against a topic vector.

    Returns ``(kappa, frame_vector)``; the frame vector is returned so
    callers (evidence recording) need not rebuild it.
    """
    frame_vector = superposition(tokens)
    return compute_kappa(activity, v, frame_vector, topic_vector), frame_vector


def _stats(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    n = len(ordered)
    p95 = ordered[min(n - 1, int(math.ceil(0.95 * n)) - 1)]
    return {
        "mean_ms": sum(ordered) / n,
        "p95_ms": p95,
        "max_ms": ordered[-1],
        "n": n,
    }


def measure_kappa_cost(
    samples: Iterable[Mapping[str, Any]],
    n_repeats: int = 1,
) -> dict[str, dict[str, float]]:
    """Measure the production kappa computation cost per tick.

    ``samples`` is an iterable of mappings with ``activity``, ``v_t``,
    ``tokens``, and ``topic_tokens`` keys. Each sample's frame/topic
    vectors are built once (token vectors are cached); the measured
    cost is the kappa arithmetic itself (E term, velocity term,
    Relevance term, end-to-end), matching the 010 measurement shape.
    Returns per-term and end-to-end mean/p95/max milliseconds with
    tick counts.
    """
    if n_repeats < 1:
        raise ValueError("n_repeats must be >= 1")
    prepared = []
    for sample in samples:
        prepared.append(
            (
                float(sample["activity"]),
                float(sample["v_t"]),
                superposition(sample["tokens"]),
                superposition(sample["topic_tokens"]),
            )
        )
    if not prepared:
        raise ValueError("no samples to measure")

    e_times: list[float] = []
    v_times: list[float] = []
    r_times: list[float] = []
    total_times: list[float] = []
    for _ in range(n_repeats):
        for activity, v, frame_vector, topic_vector in prepared:
            t0 = time.perf_counter_ns()
            energy = dialogue_energy(activity)
            t1 = time.perf_counter_ns()
            factor = velocity_factor(v)
            t2 = time.perf_counter_ns()
            rel = relevance(frame_vector, topic_vector)
            t3 = time.perf_counter_ns()
            _kappa = energy * factor * rel
            t4 = time.perf_counter_ns()
            e_times.append((t1 - t0) / 1e6)
            v_times.append((t2 - t1) / 1e6)
            r_times.append((t3 - t2) / 1e6)
            total_times.append((t4 - t0) / 1e6)

    return {
        "kappa": _stats(total_times),
        "e_dialogue_term": _stats(e_times),
        "velocity_term": _stats(v_times),
        "relevance_term": _stats(r_times),
    }
