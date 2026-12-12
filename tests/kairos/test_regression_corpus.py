"""Regression corpus tests (011 proposal I7, criteria 9 + 12).

The filed 010 corpus is read at test time from the mission's
010/010-corpus/ (never vendored). Assertions:

- Held-out compound decisions at 0.56 reproduce TP 33 / FP 0 /
  FN 3 / TN 684 exactly (decisions taken from the evidence legs of
  a full loop run, so I5 + I6 + I7 are exercised together).
- Production kappa matches the harness's filed held-out outputs:
  the filed file stores round(kappa, 6), so the bound is the
  rounding bound (max |delta| <= 5e-7) and round(production, 6)
  equals the filed value on every frame. The full-precision 1e-12
  equivalence against the harness computation is demonstrated by
  the filed equivalence run (011 corpus comparison artifact).
- Leg attribution on unwarranted frames (first failing leg in
  kappa -> velocity -> stress order), raw counts pinned.
- Kappa-only FP count at 0.56 matches the filed sweep CSV.
- Decision cost and kappa cost p95 inside the 20 ms budget (T-C-9).
"""

import csv
import json

import pytest

from mini_concierge.kairos import (
    CorpusFeeder,
    DeterministicTestInvoker,
    JsonlEvidenceSink,
    Outcome,
    ReflexConfig,
    ReflexLoop,
)
from mini_concierge.kairos import kappa as kappa_mod

from conftest import filed_kappa_file, filed_kappa_only_csv

CONFIG = ReflexConfig(env={})

# Pinned leg attribution (first failing leg, unwarranted frames),
# derived from the production trigger over the filed corpus.
EXPECTED_ATTRIBUTION = {
    "train": {"unwarranted": 1596, "blocked_kappa": 2, "blocked_velocity": 1548,
              "blocked_stress": 46, "fired_unwarranted": 0, "kappa_only_fp": 1594},
    "heldout": {"unwarranted": 684, "blocked_kappa": 1, "blocked_velocity": 672,
                "blocked_stress": 11, "fired_unwarranted": 0, "kappa_only_fp": 683},
}


def run_corpus(tmp_path, corpus_path, split):
    feeder = CorpusFeeder(corpus_path, split=split)
    sink = JsonlEvidenceSink(tmp_path / f"evidence-{split}.jsonl")
    loop = ReflexLoop(CONFIG, topic_tokens=("placeholder",), sink=sink)
    summary = loop.run(
        feeder,
        DeterministicTestInvoker(actions=1, latency_ms=0.0),
        run_id=f"regression-{split}",
    )
    sink.close()
    return feeder, summary


def load_labels(corpus_path, split):
    labels = {}
    with open(corpus_path / f"frames_{split}.jsonl") as f:
        for line in f:
            raw = json.loads(line)
            labels[(raw["scenario_id"], raw["frame"])] = raw["label"]
    return labels


def confusion(labels, summary):
    tp = fp = fn = tn = 0
    for record in summary.records:
        assert record.gate_ok is not None, "corpus frames must all be valid"
        fired = record.gate_ok and record.velocity_ok and record.stress_ok
        # Outcome consistency: fired -> REFLEX or a fallback (timing);
        # not fired -> SILENCE.
        if fired:
            assert record.outcome in (
                Outcome.REFLEX.value,
                Outcome.FALLBACK_SILENCE.value,
                Outcome.FALLBACK_BACKCHANNEL.value,
                Outcome.MACRO_HANDOFF.value,
            )
        else:
            assert record.outcome == Outcome.SILENCE.value
        label = labels[(record.scenario_id, record.frame_index)]
        warranted = label == "warranted"
        if fired and warranted:
            tp += 1
        elif fired:
            fp += 1
        elif warranted:
            fn += 1
        else:
            tn += 1
    return tp, fp, fn, tn


def test_heldout_decisions_reproduce_exactly(tmp_path, corpus_path):
    feeder, summary = run_corpus(tmp_path, corpus_path, "heldout")
    assert summary.ticks == 720
    assert confusion(load_labels(corpus_path, "heldout"), summary) == (33, 0, 3, 684)


def test_train_decisions_reproduce(tmp_path, corpus_path):
    feeder, summary = run_corpus(tmp_path, corpus_path, "train")
    assert summary.ticks == 1680
    assert confusion(load_labels(corpus_path, "train"), summary) == (74, 0, 10, 1596)


@pytest.mark.parametrize("split", ["train", "heldout"])
def test_leg_attribution(tmp_path, corpus_path, split):
    feeder, summary = run_corpus(tmp_path, corpus_path, split)
    labels = load_labels(corpus_path, split)
    blocked_kappa = blocked_velocity = blocked_stress = 0
    fired_unwarranted = kappa_only_fp = unwarranted = 0
    for record in summary.records:
        label = labels[(record.scenario_id, record.frame_index)]
        if label == "warranted":
            continue
        unwarranted += 1
        if not record.gate_ok:
            blocked_kappa += 1
        elif not record.velocity_ok:
            blocked_velocity += 1
        elif not record.stress_ok:
            blocked_stress += 1
        else:
            fired_unwarranted += 1
        if record.kappa > 0.56:
            kappa_only_fp += 1
    expected = EXPECTED_ATTRIBUTION[split]
    assert unwarranted == expected["unwarranted"]
    assert blocked_kappa == expected["blocked_kappa"]
    assert blocked_velocity == expected["blocked_velocity"]
    assert blocked_stress == expected["blocked_stress"]
    assert fired_unwarranted == expected["fired_unwarranted"]
    assert kappa_only_fp == expected["kappa_only_fp"]
    assert (
        blocked_kappa + blocked_velocity + blocked_stress + fired_unwarranted
        == unwarranted
    )


def test_kappa_only_fp_matches_filed_csv(corpus_path):
    with open(filed_kappa_only_csv()) as f:
        rows = {row["threshold"]: row for row in csv.DictReader(f)}
    assert int(rows["0.56"]["fp"]) == EXPECTED_ATTRIBUTION["heldout"]["kappa_only_fp"]


def test_production_kappa_matches_filed_outputs(tmp_path, corpus_path):
    _, summary = run_corpus(tmp_path, corpus_path, "heldout")
    filed = {}
    with open(filed_kappa_file()) as f:
        for line in f:
            row = json.loads(line)
            filed[(row["scenario_id"], row["frame"])] = row["kappa"]
    assert len(filed) == 720
    max_delta = 0.0
    for record in summary.records:
        filed_kappa = filed[(record.scenario_id, record.frame_index)]
        max_delta = max(max_delta, abs(record.kappa - filed_kappa))
        assert round(record.kappa, 6) == filed_kappa
    # The filed values are round(kappa, 6); the full-precision 1e-12
    # equivalence is demonstrated by the filed equivalence run.
    assert max_delta <= 5e-7


def test_tc9_budget_on_regression_corpus(tmp_path, corpus_path):
    # Criterion 9 (T-C-9): the decision (kappa + gate + compound)
    # completes inside the 20 ms budget, measured on the regression
    # corpus; p95 inside budget is required. n=720 held-out ticks.
    _, summary = run_corpus(tmp_path, corpus_path, "heldout")
    assert summary.decision_cost["n"] == 720
    assert summary.decision_cost["p95_ms"] < 20.0
    assert summary.full_tick_cost["p95_ms"] < 20.0


def test_kappa_cost_measured_inside_budget(corpus_path):
    scenarios = json.loads((corpus_path / "scenarios.json").read_text())
    topics = {s["scenario_id"]: s["topic_tokens"] for s in scenarios}
    samples = []
    for split in ("train", "heldout"):
        with open(corpus_path / f"frames_{split}.jsonl") as f:
            for line in f:
                raw = json.loads(line)
                samples.append(
                    {
                        "activity": raw["activity"],
                        "v_t": raw["v_t"],
                        "tokens": raw["tokens"],
                        "topic_tokens": topics[raw["scenario_id"]],
                    }
                )
    cost = kappa_mod.measure_kappa_cost(samples, n_repeats=3)
    assert cost["kappa"]["n"] == 7200
    assert cost["kappa"]["p95_ms"] < 20.0
    assert cost["relevance_term"]["p95_ms"] < 20.0
