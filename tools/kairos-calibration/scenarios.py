"""Scenario definitions + generator for the calibration corpus (M2).

Sixty scenarios, 40 frames each (20 ms ticks), generated from filed
parameters with a fixed seed (20261209). The generator produces ONLY
the raw frame values — v_t, stress, dialogue-activity, tokens. It
does NOT assign labels and does NOT compute kappa. Labels are assigned
by corpus.py from the pre-registered rule BEFORE kappa is computed;
kappa is computed by sweep.py from the filed frames.

Scenario archetypes (60 total):
  A  pause-mid-thought   16  one collapse event, 6 warranted frames
  A2 double-pause         4  two collapse events x 3 frames = 6 warranted
  B  collapse-calm       10  velocity collapse, stress stays low
  C  stress-fast         10  stress spike, velocity stays high
  D  steady              10  neither leg
  E  partial              6  50% velocity drop, stress 0.70 (below both bars)
  F  slow-drift           4  velocity declines gradually to 8, stress 0.80

Warranted scenarios: 20 (120 warranted frames). Unwarranted: 40.

Velocity/stress/activity profiles follow the whitepaper trace shape
(:567-885, re-derived firsthand): a ramp (v 15->33, stress 0.20->0.65)
and, for collapse archetypes, a one-tick collapse 33->5 with a stress
spike to 0.85+. The whitepaper's tabulated kappa values are NOT
reproduced — they cannot be, because E_dialogue and Relevance are
undefined in the documents (see kappa.py). The generator produces the
inputs; kappa is computed from them.

Token sets: each scenario has a topic (6 topics); fluent frames carry
5 tokens (3 topic + 2 general), pause frames 2 tokens (1 topic + 1
general), intermediate frames 3-4. Token choice is seeded per
scenario, so the corpus is deterministic.
"""

import random

SEED = 20261209
N_FRAMES = 40

TOPICS = {
    "sales": ["price", "discount", "contract", "demo", "quota",
              "proposal", "renewal", "client"],
    "support": ["ticket", "outage", "refund", "escalation", "agent",
                "status", "workaround", "sla"],
    "planning": ["roadmap", "milestone", "sprint", "budget", "hiring",
                 "deadline", "scope", "review"],
    "scheduling": ["calendar", "meeting", "invite", "reschedule",
                   "attendee", "reminder", "conflict", "timezone"],
    "troubleshooting": ["error", "log", "restart", "config", "timeout",
                        "cache", "deploy", "rollback"],
    "negotiation": ["offer", "terms", "leverage", "deadline", "concession",
                    "stakeholder", "approval", "signature"],
}

GENERAL_TOKENS = ["hello", "thanks", "please", "okay", "right", "hmm",
                  "actually", "maybe", "well", "so", "yes", "no"]

# (archetype, count) — sums to 60.
ARCHETYPE_COUNTS = [("A", 16), ("A2", 4), ("B", 10), ("C", 10),
                    ("D", 10), ("E", 6), ("F", 4)]


def _jitter(rng, base, span):
    return base + rng.uniform(-span, span)


def _build_profiles(archetype, rng):
    """Return (v, stress, activity) lists of N_FRAMES floats."""
    v = [0.0] * N_FRAMES
    stress = [0.0] * N_FRAMES
    activity = [0.0] * N_FRAMES

    # Common ramp, frames 0..14: v 15 -> ~32, stress 0.20 -> ~0.62.
    for i in range(15):
        v[i] = _jitter(rng, 15.0 + 1.2 * i, 1.0)
        stress[i] = min(0.98, max(0.05, _jitter(rng, 0.20 + 0.03 * i, 0.02)))
        activity[i] = _jitter(rng, 0.95, 0.05)

    event_start = rng.randint(16, 22)

    if archetype in ("A", "B"):
        # One collapse event, 6 frames at v=5.
        for i in range(15, N_FRAMES):
            if event_start <= i < event_start + 6:
                v[i] = 5.0
                stress[i] = (_jitter(rng, 0.90, 0.05) if archetype == "A"
                             else _jitter(rng, 0.50, 0.05))
                activity[i] = _jitter(rng, 0.20, 0.05)
            elif i < event_start:
                v[i] = _jitter(rng, 32.0, 1.0)
                stress[i] = min(0.98, _jitter(rng, 0.65, 0.03))
                activity[i] = _jitter(rng, 0.95, 0.05)
            else:
                step = i - (event_start + 6)
                v[i] = _jitter(rng, min(28.0, 12.0 + 4.0 * step), 1.0)
                stress[i] = max(0.05, _jitter(rng, 0.70 - 0.05 * step, 0.03))
                activity[i] = _jitter(rng, 0.85, 0.05)
    elif archetype == "A2":
        # Two collapse events, 3 frames each.
        second = event_start + 12
        for i in range(15, N_FRAMES):
            in_event = (event_start <= i < event_start + 3) or \
                       (second <= i < second + 3)
            if in_event:
                v[i] = 5.0
                stress[i] = _jitter(rng, 0.89, 0.04)
                activity[i] = _jitter(rng, 0.20, 0.05)
            elif i < event_start or second + 3 <= i:
                v[i] = _jitter(rng, 30.0 if i < event_start else 26.0, 1.0)
                stress[i] = _jitter(rng, 0.60, 0.03)
                activity[i] = _jitter(rng, 0.92, 0.05)
            else:
                v[i] = _jitter(rng, 24.0, 1.0)
                stress[i] = _jitter(rng, 0.55, 0.03)
                activity[i] = _jitter(rng, 0.90, 0.05)
    elif archetype == "C":
        # Stress spike, velocity stays high.
        for i in range(15, N_FRAMES):
            if event_start <= i < event_start + 6:
                v[i] = _jitter(rng, 30.0, 1.5)
                stress[i] = _jitter(rng, 0.92, 0.03)
                activity[i] = _jitter(rng, 0.97, 0.03)
            else:
                v[i] = _jitter(rng, 28.0, 1.5)
                stress[i] = _jitter(rng, 0.55, 0.05)
                activity[i] = _jitter(rng, 0.93, 0.05)
    elif archetype == "D":
        # Steady dialogue, neither leg.
        for i in range(15, N_FRAMES):
            v[i] = _jitter(rng, 22.0, 5.0)
            stress[i] = _jitter(rng, 0.35, 0.12)
            activity[i] = _jitter(rng, 0.92, 0.06)
    elif archetype == "E":
        # Partial: 50% velocity drop, stress 0.70 — below both bars.
        for i in range(15, N_FRAMES):
            if event_start <= i < event_start + 4:
                v[i] = _jitter(rng, 16.0, 1.0)
                stress[i] = _jitter(rng, 0.70, 0.03)
                activity[i] = _jitter(rng, 0.50, 0.05)
            else:
                v[i] = _jitter(rng, 30.0, 1.5)
                stress[i] = _jitter(rng, 0.55, 0.04)
                activity[i] = _jitter(rng, 0.92, 0.05)
    elif archetype == "F":
        # Slow drift: velocity declines gradually to ~8, never <= 5,
        # no single-tick drop >= 80%; stress 0.80 (below the bar).
        for i in range(15, N_FRAMES):
            v[i] = max(8.0, 30.0 - 1.5 * (i - 14))
            v[i] = _jitter(rng, v[i], 0.5)
            stress[i] = _jitter(rng, 0.80, 0.03)
            activity[i] = _jitter(rng, 0.70, 0.05)
    else:  # pragma: no cover
        raise ValueError(f"unknown archetype {archetype!r}")

    # Clamp to valid ranges.
    v = [max(1.0, min(40.0, x)) for x in v]
    stress = [max(0.0, min(1.0, x)) for x in stress]
    activity = [max(0.05, min(1.0, x)) for x in activity]
    return v, stress, activity


def _frame_tokens(archetype, i, event_frames, topic_tokens, rng):
    """Active tokens for one frame: 5 fluent, 2 pause, 3-4 otherwise."""
    if i in event_frames:
        n_topic, n_general = 1, 1
    else:
        n_topic, n_general = 3, 2
    topic_pick = rng.sample(topic_tokens, n_topic)
    general_pick = rng.sample(GENERAL_TOKENS, n_general)
    return topic_pick + general_pick


def _event_frames(archetype, v):
    """Frame indices where the scenario is in a collapse event (v == 5)."""
    return {i for i, x in enumerate(v) if x == 5.0}


def build_scenarios(seed=SEED):
    """Build the 60 scenario parameter sets. Deterministic."""
    scenarios = []
    topic_names = list(TOPICS)
    idx = 0
    for archetype, count in ARCHETYPE_COUNTS:
        for _ in range(count):
            idx += 1
            rng = random.Random(seed + idx)
            topic = topic_names[(idx - 1) % len(topic_names)]
            topic_tokens = TOPICS[topic]
            v, stress, activity = _build_profiles(archetype, rng)
            event_frames = _event_frames(archetype, v)
            frames = []
            for i in range(N_FRAMES):
                tokens = _frame_tokens(archetype, i, event_frames,
                                       topic_tokens, rng)
                frames.append({
                    "frame": (idx * 1000) + i,
                    "t_delta": "20ms",
                    "q_sem_hash": f"0x{idx:02X}{i:02X}",
                    "v_t": round(v[i], 3),
                    "stress": round(stress[i], 3),
                    "activity": round(activity[i], 3),
                    "tokens": tokens,
                })
            scenarios.append({
                "scenario_id": f"S{idx:02d}",
                "archetype": archetype,
                "topic": topic,
                "topic_tokens": topic_tokens,
                "frames": frames,
            })
    return scenarios


def scenario_parameters(scenarios):
    """The filed scenario parameters (no frame values): one row per
    scenario — archetype, topic, topic tokens, frame count."""
    return [{"scenario_id": s["scenario_id"],
             "archetype": s["archetype"],
             "topic": s["topic"],
             "topic_tokens": s["topic_tokens"],
             "n_frames": len(s["frames"])} for s in scenarios]
