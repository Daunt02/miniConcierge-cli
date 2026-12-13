# Labeling protocol (M2)

## The rule (pre-registered)

warranted iff (velocity_condition AND stress_condition), where velocity_condition = (v drops >= 80% within one 20 ms tick) OR (v(t) <= 5) in trace v_t units, and stress_condition = (stress >= 0.85 on the trace JSON stress field, 0.0-1.0 scale). Labels assigned by this rule before kappa was computed; kappa is not present in the corpus files.

## Labeler

The rule itself (deterministic function `label_frame` in `corpus.py`). No human labeled any frame. Scenario parameters are executor-authored (acceptance §11.1, with the built-in mitigations: pre-registration, corpus + labels filed as data, split by scenario, raw counts reported).

## Ordering

Labels were assigned BEFORE kappa was computed. The corpus files (`frames_train.jsonl`, `frames_heldout.jsonl`) carry NO kappa field; kappa is computed by `sweep.py` from the filed frames. The whitepaper's 20 trace sets are EXPLICITLY EXCLUDED as ground truth (20 copies of one synthetic pattern; they follow no router).

## Split

70/30 BY SCENARIO (no scenario leaks across the split), stratified warranted/unwarranted, fixed seed 20261209.

## Counts

- Scenarios: 60 total (42 train / 18 held-out)
- Frames: 2400 total (1680 train / 720 held-out)
- Warranted frames: 120 total (84 train / 36 held-out)
- Warranted scenarios: 20 (14 train / 6 held-out)
- Corpus floor met: >= 30 scenarios, >= 1,000 frames.

## Assumptions recorded, not verified

- The bundle pack's `stress_tensor_norm` is taken to be the trace JSON `stress` field (basis: the example telemetry — kappa 0.96, stress_tensor_norm 0.88 — matches the firing frame's shape). Not a verified identity.
- Velocity and stress units are trace units, ungrounded (OF-010-1).
