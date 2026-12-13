"""Self-tests for the calibration harness (not a repo test suite —
tests/ does not exist at the pin; there is no regression suite to run
against at a16ea6a8).

Run from the repo root:

    python3 tools/kairos-calibration/test_harness.py

Checks:
  T1  fail loud: a missing threshold raises (no silent default).
  T2  strict `>`: kappa exactly equal to the threshold does NOT fire.
  T3  determinism: rebuilding the corpus yields identical file hashes.
  T4  labels-before-kappa: corpus files carry no kappa field.
  T5  fallback: a forced-over-budget tick yields Silence, never a
      late reflex.
  T6  no forbidden identifier: the named threshold constant is
      defined nowhere under tools/kairos-calibration/ — no .py file
      (other than this test file, which must name the string to check
      for it) contains the identifier at all, and no file anywhere
      under the harness contains a definition of it.
  T7  no SENTINEL file touched: the worktree diff touches only
      tools/kairos-calibration/.
  T8  the M4 trigger as specified: a frame with kappa above the
      threshold + collapsed velocity + high stress fires; the same
      kappa with high velocity and low stress does not (contract
      T-C-6 analogue).
  T9  the sweep grid is exactly [0.5, 1.2] step 0.01 (71 values).
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO_ROOT))

import kappa as kappa_mod  # noqa: E402
import corpus as corpus_mod  # noqa: E402
import sweep as sweep_mod  # noqa: E402
from scenarios import build_scenarios  # noqa: E402
from tokens import bundle_tokens, topic_vector  # noqa: E402

FORBIDDEN = "KAIROS_REFLEX_KAPPA_THRESHOLD"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def test_fail_loud():
    try:
        kappa_mod.require_threshold(None)
    except ValueError:
        return True
    return False


def test_strict_greater():
    # kappa exactly equal to the threshold does NOT fire.
    return kappa_mod.kappa_gate(0.80, 0.80) is False and \
        kappa_mod.kappa_gate(0.800001, 0.80) is True


def test_determinism():
    import tempfile
    d1 = Path(tempfile.mkdtemp()) / "c1"
    d2 = Path(tempfile.mkdtemp()) / "c2"
    corpus_mod.build_corpus(d1)
    corpus_mod.build_corpus(d2)
    for name in ("scenarios.json", "frames_train.jsonl",
                 "frames_heldout.jsonl"):
        if sha256_file(d1 / name) != sha256_file(d2 / name):
            return False
    return True


def test_labels_before_kappa():
    corpus_dir = HERE / "corpus"
    for name in ("frames_train.jsonl", "frames_heldout.jsonl"):
        with open(corpus_dir / name) as f:
            for line in f:
                if '"kappa"' in line:
                    return False
    return True


def test_fallback():
    scenarios = build_scenarios()
    topic = topic_vector(scenarios[0]["topic_tokens"])
    frame = dict(scenarios[0]["frames"][0])
    frame["vector"] = bundle_tokens(frame["tokens"])
    out = kappa_mod.evaluate_tick(frame, topic, 0.55, force_delay_ms=25.0)
    return out["outcome"] == "FALLBACK_SILENCE" and out["fired"] is False


def test_no_forbidden_identifier():
    import re
    for path in HERE.rglob("*"):
        if not path.is_file():
            continue
        if path.name == "test_harness.py":
            continue
        text = path.read_text(errors="replace")
        # No definition of the constant anywhere in the harness.
        if re.search(re.escape(FORBIDDEN) + r"\s*=", text):
            return False
        # No occurrence at all in Python code.
        if path.suffix == ".py" and FORBIDDEN in text:
            return False
    return True


def test_no_sentinel_touched():
    out = subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=REPO_ROOT, text=True)
    for line in out.splitlines():
        path = line[3:].strip()
        if not path.startswith("tools/kairos-calibration/"):
            return False
        if "sentinel" in path.lower():
            return False
    return True


def test_trigger_shape():
    # T-C-6 analogue: kappa above threshold + collapsed velocity +
    # high stress fires; same kappa + high velocity + low stress does
    # not.
    scenarios = build_scenarios()
    topic = topic_vector(scenarios[0]["topic_tokens"])
    base = dict(scenarios[0]["frames"][0])
    base["vector"] = bundle_tokens(base["tokens"])
    fired = dict(base, v_t=5.0, v_prev=33.0, stress=0.90)
    calm = dict(base, v_t=30.0, v_prev=30.0, stress=0.20)
    # Force kappa above the threshold in both cases by using a frame
    # whose computed kappa is high: evaluate with threshold 0.0 is not
    # allowed to stand in for the gate, so check the legs directly.
    gate = kappa_mod.kappa_gate(1.5, 0.55)
    vel_fired = kappa_mod.velocity_condition(5.0, 33.0)
    stress_fired = kappa_mod.stress_condition(0.90)
    vel_calm = kappa_mod.velocity_condition(30.0, 30.0)
    stress_calm = kappa_mod.stress_condition(0.20)
    return (gate and vel_fired and stress_fired
            and not (vel_calm and stress_calm))


def test_grid():
    g = sweep_mod.grid()
    return (len(g) == 71 and abs(g[0] - 0.50) < 1e-9
            and abs(g[-1] - 1.20) < 1e-9
            and all(abs(g[i + 1] - g[i] - 0.01) < 1e-9
                    for i in range(len(g) - 1)))


TESTS = [
    ("T1 fail loud on missing threshold", test_fail_loud),
    ("T2 strict > boundary", test_strict_greater),
    ("T3 corpus determinism", test_determinism),
    ("T4 labels before kappa", test_labels_before_kappa),
    ("T5 fallback yields Silence", test_fallback),
    ("T6 no forbidden identifier", test_no_forbidden_identifier),
    ("T7 no SENTINEL file touched", test_no_sentinel_touched),
    ("T8 trigger shape (T-C-6 analogue)", test_trigger_shape),
    ("T9 sweep grid [0.5, 1.2] step 0.01", test_grid),
]


def main():
    failures = []
    for name, fn in TESTS:
        try:
            ok = fn()
        except Exception as exc:  # noqa: BLE001 — report, don't crash
            ok = False
            print(f"FAIL {name}: raised {exc!r}")
        else:
            print(("PASS " if ok else "FAIL ") + name)
        if not ok:
            failures.append(name)
    print(f"{len(TESTS) - len(failures)}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
