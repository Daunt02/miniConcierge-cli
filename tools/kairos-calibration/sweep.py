"""Sweep runner (M3): threshold sweep + bar assessment + falsifiers.

Loads the filed labeled corpus (labels assigned BEFORE kappa — the
corpus files carry no kappa field), computes kappa per frame, and
sweeps the threshold over kappa in [0.5, 1.2] on a grid of step 0.01.

Two curves, reported separately:
  compound : fires iff (kappa > threshold) AND velocity_condition AND
             stress_condition (M4). Labels ARE velocity AND stress, so
             the compound trigger's false positives are zero BY
             CONSTRUCTION — this is a structural property of the
             measurement design, stated here and in the receipt, not a
             result. The compound curve measures RECALL against the
             threshold: which threshold still catches >= 90% of
             warranted frames.
  kappa-only: fires iff (kappa > threshold). This curve is what F-C-1
             and F-C-3 are evaluated against.

The bar (proposal §5): false-reflex rate <= 1 per 10 minutes of
conversation at >= 90% recall on warranted interventions, measured on
held-out traces against the compound trigger. Rate =
(false-reflex frames / total held-out frames) x 30,000 frames per
10 minutes (one frame per 20 ms tick), EXPLICITLY EXTRAPOLATED — the
raw false-reflex count and the corpus duration are reported alongside.

Proposed default: the HIGHEST threshold meeting the bar on held-out
traces (most conservative: fewest kappa-only false fires). If none
meets it, NO default is proposed — the bar is not lowered to force a
number. If the meeting threshold sits at a grid boundary (0.50 or
1.20), the receipt reports it and recommends extending the range in a
follow-on; the range is NOT silently extended.

Falsifiers (proposal §4):
  F-C-1: clear optimum at 0.8 or 0.95, separated by >= 10 points of
         F-score on held-out traces. Evaluated PRIMARILY on the
         kappa-only curve (the compound F-score is monotonic in recall
         by construction — precision is 1.0 whenever TP > 0 — so it
         has no interior optimum to compare). The compound F-scores
         at 0.8/0.95 are reported too.
  F-C-3: no kappa-only gate achieves acceptable precision/recall at
         any threshold. "Acceptable" is evaluated against the bar's
         shape (false-reflex rate <= 1 per 10 min at recall >= 90%)
         applied to the kappa-only curve.
"""

import csv
import json
import math
from pathlib import Path

from corpus import LABELING_RULE, velocity_condition, stress_condition
from kappa import kappa as compute_kappa, require_threshold
from tokens import bundle_tokens, topic_vector

GRID_START = 0.50
GRID_END = 1.20
GRID_STEP = 0.01
FRAMES_PER_10_MIN = 30000  # one frame per 20 ms tick
BAR_MAX_FALSE_REFLEX_PER_10MIN = 1.0
BAR_MIN_RECALL = 0.90
F_C1_MARGIN = 10.0  # F-score points


def load_frames(path):
    """Load one frames_*.jsonl file (labeled, no kappa field)."""
    frames = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                frames.append(json.loads(line))
    return frames


def attach_vectors(frames, scenarios):
    """Attach the frame hypervector and topic vector to each frame.

    Frame vector = additive superposition of the frame's active tokens;
    topic vector = additive superposition of the scenario's topic
    tokens. Vectors are built once per frame (cached per token).
    """
    topics = {s["scenario_id"]: topic_vector(s["topic_tokens"])
              for s in scenarios}
    for frame in frames:
        frame["vector"] = bundle_tokens(frame["tokens"])
        frame["topic_vector"] = topics[frame["scenario_id"]]
    return frames


def compute_kappas(frames, activity_boost=None):
    """Compute kappa per frame, AFTER labeling (frames carry labels
    already). ``activity_boost`` is a SENSITIVITY hook only: when set,
    low-activity frames (activity < 0.5, i.e. pause frames) have their
    activity multiplied by the factor (capped at 1.0) before kappa is
    computed. The base run always uses activity_boost=None."""
    for frame in frames:
        activity = frame["activity"]
        if activity_boost is not None and activity < 0.5:
            activity = min(1.0, activity * activity_boost)
        frame["kappa"] = compute_kappa(
            activity, frame["v_t"], frame["vector"], frame["topic_vector"])
    return frames


def _metrics(tp, fp, fn, tn):
    precision = (tp / (tp + fp)) if (tp + fp) > 0 else None
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else None
    if precision is None or recall is None or (precision + recall) == 0:
        fscore = None
    else:
        fscore = 2 * precision * recall / (precision + recall)
    return {"precision": precision, "recall": recall, "fscore": fscore,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def sweep_curve(frames, thresholds, mode):
    """Sweep one trigger mode ('compound' or 'kappa-only') over the
    threshold grid on the given (held-out) frames. Returns a list of
    per-threshold rows."""
    if mode not in ("compound", "kappa-only"):
        raise ValueError(f"unknown sweep mode {mode!r}")
    rows = []
    for threshold in thresholds:
        threshold = require_threshold(threshold)
        tp = fp = fn = tn = 0
        for frame in frames:
            gate = frame["kappa"] > threshold
            if mode == "compound":
                v_prev = frame.get("v_prev")
                fired = (gate
                         and velocity_condition(frame["v_t"], v_prev)
                         and stress_condition(frame["stress"]))
            else:
                fired = gate
            warranted = frame["label"] == "warranted"
            if fired and warranted:
                tp += 1
            elif fired and not warranted:
                fp += 1
            elif not fired and warranted:
                fn += 1
            else:
                tn += 1
        row = {"threshold": round(threshold, 2)}
        row.update(_metrics(tp, fp, fn, tn))
        rows.append(row)
    return rows


def grid():
    """The ruled sweep grid: [0.5, 1.2], step 0.01 (71 values)."""
    n = round((GRID_END - GRID_START) / GRID_STEP)
    return [round(GRID_START + i * GRID_STEP, 2) for i in range(n + 1)]


def false_reflex_rate_per_10min(fp, total_frames):
    """Extrapolated false-reflex rate (see module docstring)."""
    return fp / total_frames * FRAMES_PER_10_MIN


def assess_bar(compound_rows, total_heldout_frames):
    """Assess the bar on the compound curve. Returns the assessment
    dict: per-threshold bar status, the proposed default (highest
    threshold meeting the bar, or None), and the boundary flag."""
    meeting = []
    for row in compound_rows:
        if row["recall"] is None:
            continue
        rate = false_reflex_rate_per_10min(row["fp"], total_heldout_frames)
        row["false_reflex_per_10min"] = rate
        row["meets_bar"] = (rate <= BAR_MAX_FALSE_REFLEX_PER_10MIN
                            and row["recall"] >= BAR_MIN_RECALL)
        if row["meets_bar"]:
            meeting.append(row["threshold"])
    default = max(meeting) if meeting else None
    boundary = default in (GRID_START, GRID_END) if default else False
    return {"meeting_thresholds": meeting,
            "proposed_default": default,
            "boundary_optimum": boundary,
            "n_meeting": len(meeting)}


def evaluate_f_c1(kappa_only_rows, compound_rows):
    """F-C-1: clear optimum at 0.8 or 0.95, separated by >= 10 points
    of F-score on held-out traces. Primary reading: kappa-only curve.
    Returns the disposition dict."""
    def _at(rows, t):
        for row in rows:
            if abs(row["threshold"] - t) < 1e-9:
                return row
        return None

    def _fscore_gap(rows):
        r08, r095 = _at(rows, 0.80), _at(rows, 0.95)
        if r08 is None or r095 is None:
            return None
        if r08["fscore"] is None or r095["fscore"] is None:
            return None
        return {"fscore_at_0.80": r08["fscore"],
                "fscore_at_0.95": r095["fscore"],
                "gap_points": abs(r08["fscore"] - r095["fscore"]) * 100,
                "higher": 0.80 if r08["fscore"] > r095["fscore"] else 0.95}

    ko = _fscore_gap(kappa_only_rows)
    cp = _fscore_gap(compound_rows)
    fired = False
    optimum = None
    if ko is not None and ko["gap_points"] >= F_C1_MARGIN:
        fired = True
        optimum = ko["higher"]
    return {"fired": fired, "optimum": optimum,
            "kappa_only": ko, "compound": cp,
            "margin_points": F_C1_MARGIN}


def evaluate_f_c3(kappa_only_rows, total_heldout_frames):
    """F-C-3: no kappa-only gate achieves acceptable precision/recall
    at any threshold. 'Acceptable' = the bar's shape applied to the
    kappa-only curve (false-reflex rate <= 1 per 10 min at recall
    >= 90%). Returns the disposition dict."""
    meeting = []
    best_recall_at_low_fp = None
    for row in kappa_only_rows:
        if row["recall"] is None:
            continue
        rate = false_reflex_rate_per_10min(row["fp"], total_heldout_frames)
        if rate <= BAR_MAX_FALSE_REFLEX_PER_10MIN and \
                row["recall"] >= BAR_MIN_RECALL:
            meeting.append(row["threshold"])
        if rate <= BAR_MAX_FALSE_REFLEX_PER_10MIN:
            if best_recall_at_low_fp is None or \
                    row["recall"] > best_recall_at_low_fp[1]:
                best_recall_at_low_fp = (row["threshold"], row["recall"])
    return {"fired": len(meeting) == 0,
            "meeting_thresholds": meeting,
            "best_recall_at_acceptable_fp": best_recall_at_low_fp}


def kappa_scale(frames):
    """OF-009-2: the kappa scale measured on. Returns min / max / mean,
    whether the sweep range covered the observed distribution, and
    whether any kappa exceeds 1.0."""
    values = [f["kappa"] for f in frames]
    return {"min": min(values), "max": max(values),
            "mean": sum(values) / len(values), "n": len(values),
            "n_above_1.0": sum(1 for x in values if x > 1.0),
            "n_below_grid": sum(1 for x in values if x < GRID_START),
            "n_above_grid": sum(1 for x in values if x > GRID_END),
            "grid_covers_observed": (min(values) >= GRID_START
                                     and max(values) <= GRID_END)}


def write_csv(rows, path):
    """Write a per-threshold table (threshold, precision, recall,
    fscore, tp, fp, fn, tn, false_reflex_per_10min, meets_bar)."""
    fieldnames = ["threshold", "precision", "recall", "fscore",
                  "tp", "fp", "fn", "tn", "false_reflex_per_10min",
                  "meets_bar"]
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames,
                                lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k))
                             for k in fieldnames})
