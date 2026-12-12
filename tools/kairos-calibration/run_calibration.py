"""End-to-end calibration driver (M1-M5).

Run from the repo root:

    python3 tools/kairos-calibration/run_calibration.py [--rebuild-corpus]

Steps:
  1. Record the pin (worktree HEAD) and the machine.
  2. Build the labeled corpus (M2) into tools/kairos-calibration/corpus/
     (rebuilt only with --rebuild-corpus; otherwise the filed corpus is
     used as-is, so a re-run reproduces the sweep exactly).
  3. Compute kappa per frame (AFTER labeling — corpus files carry no
     kappa) and measure the kappa cost inside the 20 ms tick (M1).
  4. Demonstrate the fallback path with one forced-over-budget tick
     (M4.5).
  5. Sweep the threshold over [0.5, 1.2] on held-out traces, compound
     and kappa-only separately (M3); assess the bar; evaluate F-C-1
     and F-C-3; report the kappa scale (M5).
  6. Sensitivity: re-run the sweep with pause-frame activity doubled
     (dialogue energy sustained through pauses) and report how the
     proposed default moves.
  7. Write results/ (CSVs + JSONs + per-frame kappa file).

Writes nothing outside tools/kairos-calibration/. No commit, no push.
"""

import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO_ROOT))

import kappa as kappa_mod  # noqa: E402
import corpus as corpus_mod  # noqa: E402
import sweep as sweep_mod  # noqa: E402
from scenarios import build_scenarios, scenario_parameters  # noqa: E402

BASE_PIN = "a16ea6a8a69054788ee91c506749ec55679e2f1a"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def machine_info():
    u = platform.uname()
    return {"system": u.system, "release": u.release,
            "machine": u.machine, "processor": u.processor,
            "python": sys.version.split()[0],
            "numpy": __import__("numpy").__version__}


def main():
    rebuild = "--rebuild-corpus" in sys.argv
    corpus_dir = HERE / "corpus"
    results_dir = HERE / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    # 1. Pin + machine.
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    pin_ok = head == BASE_PIN
    print(f"HEAD={head} pin_ok={pin_ok}")
    if not pin_ok:
        raise SystemExit(f"worktree HEAD {head} != base pin {BASE_PIN}")
    machine = machine_info()
    print(f"machine={machine}")

    # 2. Corpus (M2).
    if rebuild or not (corpus_dir / "frames_train.jsonl").exists():
        counts = corpus_mod.build_corpus(corpus_dir)
        print(f"corpus rebuilt: {counts}")
    else:
        counts = None
        print("corpus reused as filed (deterministic; use "
              "--rebuild-corpus to regenerate)")
    with open(corpus_dir / "scenarios.json") as f:
        scenario_params = json.load(f)
    scenarios = build_scenarios()
    train = sweep_mod.load_frames(corpus_dir / "frames_train.jsonl")
    heldout = sweep_mod.load_frames(corpus_dir / "frames_heldout.jsonl")
    assert all("kappa" not in f for f in train + heldout), \
        "corpus files must not contain kappa (labels precede kappa)"
    all_frames = train + heldout
    n_warranted = sum(1 for f in all_frames if f["label"] == "warranted")
    n_warranted_held = sum(1 for f in heldout if f["label"] == "warranted")
    print(f"frames train={len(train)} heldout={len(heldout)} "
          f"warranted total={n_warranted} heldout={n_warranted_held}")

    # File the labeling protocol as data (M2).
    n_warranted_train = n_warranted - n_warranted_held
    with open(corpus_dir / "labeling_protocol.md", "w") as f:
        f.write(
            "# Labeling protocol (M2)\n\n"
            "## The rule (pre-registered)\n\n"
            f"{corpus_mod.LABELING_RULE}\n\n"
            "## Labeler\n\n"
            "The rule itself (deterministic function `label_frame` in "
            "`corpus.py`). No human labeled any frame. Scenario parameters "
            "are executor-authored (acceptance §11.1, with the built-in "
            "mitigations: pre-registration, corpus + labels filed as "
            "data, split by scenario, raw counts reported).\n\n"
            "## Ordering\n\n"
            "Labels were assigned BEFORE kappa was computed. The corpus "
            "files (`frames_train.jsonl`, `frames_heldout.jsonl`) carry "
            "NO kappa field; kappa is computed by `sweep.py` from the "
            "filed frames. The whitepaper's 20 trace sets are EXPLICITLY "
            "EXCLUDED as ground truth (20 copies of one synthetic "
            "pattern; they follow no router).\n\n"
            "## Split\n\n"
            "70/30 BY SCENARIO (no scenario leaks across the split), "
            "stratified warranted/unwarranted, fixed seed "
            f"{corpus_mod.SEED}.\n\n"
            "## Counts\n\n"
            f"- Scenarios: 60 total (42 train / 18 held-out)\n"
            f"- Frames: {len(all_frames)} total ({len(train)} train / "
            f"{len(heldout)} held-out)\n"
            f"- Warranted frames: {n_warranted} total "
            f"({n_warranted_train} train / {n_warranted_held} held-out)\n"
            f"- Warranted scenarios: 20 (14 train / 6 held-out)\n"
            "- Corpus floor met: >= 30 scenarios, >= 1,000 frames.\n"
            "\n## Assumptions recorded, not verified\n\n"
            "- The bundle pack's `stress_tensor_norm` is taken to be the "
            "trace JSON `stress` field (basis: the example telemetry — "
            "kappa 0.96, stress_tensor_norm 0.88 — matches the firing "
            "frame's shape). Not a verified identity.\n"
            "- Velocity and stress units are trace units, ungrounded "
            "(OF-010-1).\n")

    # Attach vectors + compute kappa (AFTER labeling).
    sweep_mod.attach_vectors(all_frames, scenario_params)
    sweep_mod.compute_kappas(all_frames)

    # 3. Kappa cost (M1): end-to-end kappa computation per tick.
    topic_vectors = {f["scenario_id"]: f["topic_vector"] for f in all_frames}
    cost = kappa_mod.measure_kappa_cost(all_frames, topic_vectors,
                                        n_repeats=3)
    print(f"kappa cost: {cost['kappa']}")

    # Full-tick evaluation cost (kappa + gate + compound), held-out.
    tick_times = []
    for frame in heldout:
        t0 = time.perf_counter_ns()
        kappa_mod.evaluate_tick(frame, frame["topic_vector"], 0.55)
        tick_times.append((time.perf_counter_ns() - t0) / 1e6)
    tick_times.sort()
    n = len(tick_times)
    full_tick = {"mean_ms": sum(tick_times) / n,
                 "p95_ms": tick_times[min(n - 1, int(__import__("math").ceil(0.95 * n)) - 1)],
                 "max_ms": tick_times[-1], "n": n,
                 "budget_ms": kappa_mod.BUDGET_MS}
    print(f"full-tick cost: {full_tick}")

    # 4. Fallback demonstration (M4.5): one forced-over-budget tick.
    demo_frame = heldout[0]
    fallback = kappa_mod.evaluate_tick(demo_frame,
                                       demo_frame["topic_vector"], 0.55,
                                       force_delay_ms=25.0)
    print(f"fallback demo: {fallback}")
    assert fallback["outcome"] == "FALLBACK_SILENCE" and not fallback["fired"]

    # 5. Sweep (M3) on held-out traces. The bar columns must be filled
    # BEFORE the CSVs are written (assess_bar mutates the rows).
    thresholds = sweep_mod.grid()
    compound_rows = sweep_mod.sweep_curve(heldout, thresholds, "compound")
    kappa_only_rows = sweep_mod.sweep_curve(heldout, thresholds, "kappa-only")
    bar = sweep_mod.assess_bar(compound_rows, len(heldout))
    for row in kappa_only_rows:
        if row["recall"] is None:
            continue
        rate = sweep_mod.false_reflex_rate_per_10min(
            row["fp"], len(heldout))
        row["false_reflex_per_10min"] = rate
        row["meets_bar"] = (
            rate <= sweep_mod.BAR_MAX_FALSE_REFLEX_PER_10MIN
            and row["recall"] >= sweep_mod.BAR_MIN_RECALL)
    sweep_mod.write_csv(compound_rows, results_dir / "sweep_compound.csv")
    sweep_mod.write_csv(kappa_only_rows, results_dir / "sweep_kappa_only.csv")

    f_c1 = sweep_mod.evaluate_f_c1(kappa_only_rows, compound_rows)
    f_c3 = sweep_mod.evaluate_f_c3(kappa_only_rows, len(heldout))
    scale_all = sweep_mod.kappa_scale(all_frames)
    scale_held = sweep_mod.kappa_scale(heldout)
    print(f"bar: {bar}")
    print(f"F-C-1: {f_c1}")
    print(f"F-C-3: {f_c3}")
    print(f"kappa scale (all): {scale_all}")
    print(f"kappa scale (heldout): {scale_held}")

    # Per-frame kappa file (sweep output, NOT part of the labeled corpus).
    with open(results_dir / "frames_kappa_heldout.jsonl", "w") as f:
        for frame in heldout:
            f.write(json.dumps({
                "scenario_id": frame["scenario_id"],
                "frame": frame["frame"],
                "v_t": frame["v_t"], "stress": frame["stress"],
                "activity": frame["activity"],
                "kappa": round(frame["kappa"], 6),
                "label": frame["label"]}) + "\n")

    # 6. Sensitivity: pause-frame activity doubled (dialogue energy
    # sustained through pauses). Recompute kappa, re-sweep, report the
    # default under the sensitivity.
    for frame in heldout:
        frame.pop("kappa", None)
    sweep_mod.compute_kappas(heldout, activity_boost=2.0)
    sens_rows = sweep_mod.sweep_curve(heldout, thresholds, "compound")
    sens_bar = sweep_mod.assess_bar(sens_rows, len(heldout))
    # Restore base kappas for the filed outputs (recompute without boost).
    for frame in heldout:
        frame.pop("kappa", None)
    sweep_mod.compute_kappas(heldout)
    print(f"sensitivity (pause activity x2): {sens_bar}")

    # 7. Results JSONs.
    with open(results_dir / "bar_assessment.json", "w") as f:
        json.dump({
            "bar": {"false_reflex_per_10min_max": sweep_mod.BAR_MAX_FALSE_REFLEX_PER_10MIN,
                    "min_recall": sweep_mod.BAR_MIN_RECALL,
                    "frames_per_10min": sweep_mod.FRAMES_PER_10_MIN,
                    "heldout_frames": len(heldout),
                    "heldout_warranted_frames": n_warranted_held,
                    "heldout_duration_ms": len(heldout) * 20,
                    "extrapolation": "rate = (FP / heldout frames) x 30000; "
                    "raw FP counts are in sweep_compound.csv alongside"},
            "compound": bar,
            "f_c1": f_c1,
            "f_c3": f_c3,
            "sensitivity_pause_activity_x2": sens_bar,
            "decision_table": {
                "rule": "REFLEX iff (kappa > threshold) AND "
                        "velocity_condition AND stress_condition",
                "rows": [
                    {"kappa_gate": True, "velocity": True, "stress": True,
                     "outcome": "REFLEX"},
                    {"kappa_gate": True, "velocity": True, "stress": False,
                     "outcome": "SILENCE"},
                    {"kappa_gate": True, "velocity": False, "stress": True,
                     "outcome": "SILENCE"},
                    {"kappa_gate": True, "velocity": False, "stress": False,
                     "outcome": "SILENCE"},
                    {"kappa_gate": False, "velocity": True, "stress": True,
                     "outcome": "SILENCE"},
                    {"kappa_gate": False, "velocity": False, "stress": False,
                     "outcome": "SILENCE"}]},
            "labeling_rule": corpus_mod.LABELING_RULE,
        }, f, indent=2)

    with open(results_dir / "kappa_scale.json", "w") as f:
        json.dump({"all_frames": scale_all, "heldout": scale_held,
                   "grid": [sweep_mod.GRID_START, sweep_mod.GRID_END],
                   "e_scale": kappa_mod.E_SCALE,
                   "normalization_status": "OPEN (OF-009-2): kappa is "
                   "unbounded above by construction (:157 has no bound); "
                   "the observed distribution exceeds 1.0 and exceeds "
                   "the sweep grid at the top end; the scale measured on "
                   "is the harness operationalization (see CALIBRATION.md)"},
                  f, indent=2)

    timing = {"machine": machine, "pin": head,
              "kappa_cost": cost, "full_tick_cost": full_tick,
              "fallback_demo": fallback}
    with open(results_dir / "timing.json", "w") as f:
        json.dump(timing, f, indent=2)

    print("DONE. Proposed default (compound, bar):",
          bar["proposed_default"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
