"""Corpus assembly (M2): labeling + split + filed data.

THE LABELING RULE (pre-registered, applied BEFORE kappa is computed):

    A frame is reflex-warranted iff the velocity condition AND the
    stress condition of M4 both hold at that frame, where
      velocity condition = (v(t) drops >= 80% within one 20 ms tick)
                           OR (v(t) <= 5), in trace v_t units;
      stress condition   = stress >= 0.85 on the trace JSON `stress`
                           field (0.0-1.0 scale).

Labeler: the rule itself (deterministic function below). No human
labeled any frame. The scenario parameters are executor-authored
(acceptance §11.1, with the built-in mitigations: pre-registration,
corpus + labels filed as data, split by scenario, raw counts
reported).

ORDERING (auditable): this module writes labeled frames with NO kappa
field. Kappa is computed later by sweep.py from the filed frames. A
corpus file containing a kappa value would prove the ordering was
violated; test_harness.py checks it.

Split: 70/30 BY SCENARIO (no scenario leaks across the split),
stratified by warranted/unwarranted, fixed seed (SEED). 60 scenarios
-> 42 train / 18 held-out; 20 warranted scenarios -> 14 train / 6
held-out (36 warranted frames held out).
"""

import json
import random
from pathlib import Path

from scenarios import SEED, build_scenarios, scenario_parameters

LABELING_RULE = (
    "warranted iff (velocity_condition AND stress_condition), where "
    "velocity_condition = (v drops >= 80% within one 20 ms tick) OR "
    "(v(t) <= 5) in trace v_t units, and stress_condition = "
    "(stress >= 0.85 on the trace JSON stress field, 0.0-1.0 scale). "
    "Labels assigned by this rule before kappa was computed; kappa is "
    "not present in the corpus files."
)


def velocity_condition(v, v_prev):
    """M4 velocity condition (see LABELING_RULE)."""
    if v <= 5:
        return True
    if v_prev is not None and v_prev > 0:
        return (v_prev - v) / v_prev >= 0.80
    return False


def stress_condition(stress):
    """M4 stress condition (see LABELING_RULE)."""
    return stress >= 0.85


def label_frame(v, v_prev, stress):
    """The pre-registered labeling rule. Returns 'warranted' or
    'unwarranted'."""
    return ("warranted" if (velocity_condition(v, v_prev)
                            and stress_condition(stress))
            else "unwarranted")


def label_scenario(scenario):
    """Label every frame of one scenario. Returns (frames, n_warranted).

    The labeled frame dicts carry NO kappa field (see module docstring).
    """
    labeled = []
    v_prev = None
    n_warranted = 0
    for frame in scenario["frames"]:
        label = label_frame(frame["v_t"], v_prev, frame["stress"])
        if label == "warranted":
            n_warranted += 1
        labeled.append({
            "scenario_id": scenario["scenario_id"],
            "archetype": scenario["archetype"],
            "frame": frame["frame"],
            "t_delta": frame["t_delta"],
            "q_sem_hash": frame["q_sem_hash"],
            "v_t": frame["v_t"],
            "v_prev": v_prev,
            "stress": frame["stress"],
            "activity": frame["activity"],
            "tokens": frame["tokens"],
            "label": label,
        })
        v_prev = frame["v_t"]
    return labeled, n_warranted


def split_scenarios(scenarios, seed=SEED):
    """70/30 split BY SCENARIO, stratified warranted/unwarranted.

    A scenario is 'warranted' if it contains >= 1 warranted frame.
    Returns (train_ids, heldout_ids). Deterministic for the seed.
    """
    labeled = {s["scenario_id"]: label_scenario(s) for s in scenarios}
    warranted = [sid for sid, (_, n) in labeled.items() if n > 0]
    unwarranted = [sid for sid, (_, n) in labeled.items() if n == 0]
    rng = random.Random(seed)
    rng.shuffle(warranted)
    rng.shuffle(unwarranted)
    n_w_held = round(len(warranted) * 0.30)
    n_u_held = round(len(unwarranted) * 0.30)
    heldout = sorted(warranted[:n_w_held] + unwarranted[:n_u_held])
    train = sorted(set(labeled) - set(heldout))
    return train, heldout, labeled


def build_corpus(out_dir, seed=SEED):
    """Build the corpus and write the filed data files.

    Writes: scenarios.json (parameters), frames_train.jsonl,
    frames_heldout.jsonl (labeled frames, NO kappa), labeling
    protocol is filed as labeling_protocol.md by the caller (see
    run_calibration.py — the protocol text lives in this module as
    LABELING_RULE plus the counts below). Returns a counts dict.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scenarios = build_scenarios(seed)
    train_ids, heldout_ids, labeled = split_scenarios(scenarios, seed)

    with open(out_dir / "scenarios.json", "w") as f:
        json.dump(scenario_parameters(scenarios), f, indent=2)

    counts = {"scenarios_total": len(scenarios),
              "scenarios_train": len(train_ids),
              "scenarios_heldout": len(heldout_ids),
              "frames_train": 0, "frames_heldout": 0,
              "warranted_train": 0, "warranted_heldout": 0,
              "seed": seed}
    for name, ids in (("train", train_ids), ("heldout", heldout_ids)):
        with open(out_dir / f"frames_{name}.jsonl", "w") as f:
            for sid in ids:
                frames, n_w = labeled[sid]
                for frame in frames:
                    f.write(json.dumps(frame) + "\n")
                    counts[f"frames_{name}"] += 1
                    if frame["label"] == "warranted":
                        counts[f"warranted_{name}"] += 1
    return counts
