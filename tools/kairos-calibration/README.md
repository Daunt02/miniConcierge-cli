# Kairos threshold calibration — measurement harness

Measurement scaffolding for MINIHDC-HARDEN-001 slice 010 (accepted
proposal `010-SLICE-PROPOSAL.md`, base pin a16ea6a8). **Not the
production reflex path.** The implementation slice creates the
KairosBus/FLRT module per the 009 implementation contract and must
NOT import this harness.

## What it measures

The Option C ruling (2026-12-07) deferred the reflex threshold value
to a calibration measurement. This harness implements the whitepaper
:157 kappa computation, assembles labeled conversational traces,
sweeps the threshold over kappa in [0.5, 1.2], and proposes the
default meeting the bar (false-reflex rate <= 1 per 10 minutes at
>= 90% recall on held-out traces, against the measurement compound
trigger).

## Files

- `kappa.py` — the :157 kappa implementation, the threshold gate
  (strict `>`, fail loud on a missing threshold), the M4 velocity /
  stress conditions, the tick evaluator with the 20 ms budget and the
  Silence fallback, and the cost measurement.
- `tokens.py` — deterministic token hypervectors (CRC32-seeded) and
  topic vectors (miniHDC primitives).
- `scenarios.py` — the 60 scenario parameter sets + generator
  (seed 20261209). Raw frame values only: no labels, no kappa.
- `corpus.py` — labeling (pre-registered rule, before kappa) + the
  70/30 by-scenario split + filed data.
- `sweep.py` — the sweep runner: compound + kappa-only curves, bar
  assessment, F-C-1 / F-C-3 evaluation, kappa-scale report.
- `run_calibration.py` — the end-to-end driver. Run from the repo
  root: `python3 tools/kairos-calibration/run_calibration.py`
  (add `--rebuild-corpus` to regenerate the filed corpus; otherwise
  the filed corpus is reused, so a re-run reproduces the sweep).
- `test_harness.py` — self-tests (fail-loud threshold, strict `>`,
  determinism, labels-before-kappa, fallback, no forbidden
  identifiers, no SENTINEL files touched).
- `CALIBRATION.md` — how `E_SCALE` was chosen (the kappa scale is
  conditional on it; OF-009-2).
- `corpus/` — filed data: `scenarios.json`, `frames_train.jsonl`,
  `frames_heldout.jsonl`, `labeling_protocol.md`.
- `results/` — `sweep_compound.csv`, `sweep_kappa_only.csv`,
  `bar_assessment.json`, `kappa_scale.json`, `timing.json`,
  `frames_kappa_heldout.jsonl`.

## Operational definitions (D-010-2)

- **v(t):** trace v_t units (the whitepaper trace JSON numbers).
  Ungrounded (OF-010-1). epsilon = 1e-6, never binds (corpus min v
  is 5).
- **E_dialogue(t) = E_SCALE * a(t):** `a(t)` is the frame's
  dialogue-activity level in [0, 1] (scenario parameter); `E_SCALE`
  = 75.0 energy units (see CALIBRATION.md).
- **Relevance(H(t)):** cosine similarity of the frame's token
  superposition to the scenario topic vector (miniHDC
  `Hypervector.similarity`, `bundle_additive`, dimension 1024).
  `bundle_additive` is the legacy additive superposition, NOT spec
  majority-vote bundle — chosen because the frame token count varies
  and the majority vote requires odd N and raises on ties.

## The measurement compound trigger (M4)

REFLEX iff (kappa > threshold) AND (v drops >= 80% in one 20 ms
tick OR v <= 5) AND (stress >= 0.85). Units: trace v_t units
(ungrounded). The bundle pack's `stress_tensor_norm` is taken to be
the trace JSON `stress` field — an assumption with its basis (the
example telemetry matches the firing frame's shape), not a verified
identity. Fallback: over-budget ticks yield Silence, never a late
reflex (demonstrated, not merely stated).

## Labels

Pre-registered rule, assigned before kappa is computed: a frame is
reflex-warranted iff the velocity condition AND the stress condition
both hold at that frame. Labeler: the rule itself (deterministic).
Scenario parameters are executor-authored (acceptance §11.1).
The whitepaper's 20 trace sets are EXPLICITLY EXCLUDED as ground
truth. Corpus files carry NO kappa field — kappa is computed by the
sweep from the filed frames.

## Boundaries (exclusions, proposal §7)

- No `KAIROS_REFLEX_KAPPA_THRESHOLD` constant is defined anywhere in
  this harness (grep-checked by the self-tests). The threshold is a
  required parameter; a missing value raises.
- No SENTINEL file is touched. No miniHDC/miniSLM production file is
  changed (the harness only IMPORTS miniHDC primitives).
- No commit, no push, no seal. The proposed default is a proposal
  only — Benjamin rules it at delivery acceptance.
