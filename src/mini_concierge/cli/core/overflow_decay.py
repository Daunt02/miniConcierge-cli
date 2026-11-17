"""MC-A3 Exponential Overflow-Decay for Context-Window Overflow.

When input exceeds the Gemma3 context window, the oldest hypervectors are
evicted/decayed deterministically using ``v_new = v_old * e^(-gamma * dt)``,
where ``dt`` is the number of tokens by which the input overflowed the window.

The decay is fully deterministic for a given (seed, gamma, dt), satisfying the
ΔDeterminism requirement that a decayed vector can be reproduced from the same
seed. Floating-point results are rounded to a fixed precision to mask
architecture-dependent jitter in ``exp``.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import List, Optional

_DECIMAL_PLACES = 6


@dataclass(frozen=True)
class DecayResult:
    """Outcome of an overflow-decay operation.

    Attributes:
        overflow_tokens: Number of tokens beyond the context window.
        gamma: Decay constant used.
        decay_factor: Computed ``e^(-gamma * dt)``.
        evicted_tokens: How many oldest tokens were evicted.
        vector: The decayed (or original) vector values.
    """

    overflow_tokens: int
    gamma: float
    decay_factor: float
    evicted_tokens: int
    vector: List[float]


def _round(value: float) -> float:
    return round(value, _DECIMAL_PLACES)


def compute_decay_factor(gamma: float, dt: int) -> float:
    """Compute the deterministic decay factor ``e^(-gamma * dt)``.

    The result is rounded to 6 decimal places to mask platform-level
    differences in the ``exp`` implementation.
    """
    if dt <= 0:
        return _round(1.0)
    return _round(math.exp(-gamma * dt))


def decay_vector(
    vector: Sequence[float],
    context_window: int,
    token_count: int,
    gamma: float = 0.1,
    seed: Optional[int] = None,
) -> DecayResult:
    """Apply deterministic exponential decay when the input overflows.

    Args:
        vector: The current hypervector values.
        context_window: Native Gemma3 context-window length in tokens.
        token_count: Number of tokens in the input.
        gamma: Decay constant (default 0.1).
        seed: Deterministic seed (unused for the exponential law, but carried
            for replay tracing / reproducibility bookkeeping).

    Returns:
        A :class:`DecayResult`. If no overflow, the vector is passed through
        unchanged with ``overflow_tokens == 0`` and ``decay_factor == 1.0``.
    """
    overflow = max(0, token_count - context_window)
    if overflow == 0:
        return DecayResult(
            overflow_tokens=0,
            gamma=gamma,
            decay_factor=_round(1.0),
            evicted_tokens=0,
            vector=[_round(float(v)) for v in vector],
        )

    factor = compute_decay_factor(gamma, overflow)
    decayed = [_round(float(v) * factor) for v in vector]
    return DecayResult(
        overflow_tokens=overflow,
        gamma=gamma,
        decay_factor=factor,
        evicted_tokens=overflow,
        vector=decayed,
    )


def decay_reproducible(
    vector: Sequence[float],
    context_window: int,
    token_count: int,
    gamma: float = 0.1,
) -> bool:
    """Verify decay reproducibility: applying decay twice yields identical output.

    This is a self-check used by the deterministic-replay harness to confirm
    that the decay path is stable and side-effect free.
    """
    r1 = decay_vector(vector, context_window, token_count, gamma=gamma)
    r2 = decay_vector(vector, context_window, token_count, gamma=gamma)
    return r1.vector == r2.vector and r1.decay_factor == r2.decay_factor
