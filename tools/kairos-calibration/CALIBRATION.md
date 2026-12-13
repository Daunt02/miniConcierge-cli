# E_SCALE calibration record

`E_SCALE` is the dialogue-energy scale in `kappa.py`:
`E_dialogue(t) = E_SCALE * a(t)`. The whitepaper gives NO definition
or units for `E_dialogue`, so `E_SCALE` is a harness calibration
constant, ungrounded in the documents (OF-009-2). The kappa scale is
conditional on it. This file records how the value was chosen, so the
choice is checkable rather than silent.

## Calibration probe (this sitting)

Kappa computed over the full 2,400-frame corpus (120 warranted
frames) for five candidate `E_SCALE` values. Kappa scales linearly
with `E_SCALE` (E is the only `E_SCALE`-dependent term), so the table
is exact, not approximate.

| E_SCALE | all frames: min / median / mean / max | warranted: min / p10 / median / max |
|--------|----------------------------------------|--------------------------------------|
| 25.0   | 0.148 / 0.409 / 0.455 / 1.213          | 0.151 / 0.186 / 0.242 / 0.378        |
| 50.0   | 0.296 / 0.818 / 0.910 / 2.426          | 0.302 / 0.372 / 0.484 / 0.755        |
| 75.0   | 0.445 / 1.227 / 1.364 / 3.639          | 0.453 / 0.558 / 0.726 / 1.133        |
| 100.0  | 0.593 / 1.636 / 1.819 / 4.852          | 0.604 / 0.744 / 0.968 / 1.511        |
| 150.0  | 0.889 / 2.453 / 2.729 / 7.278          | 0.905 / 1.117 / 1.452 / 2.266        |

## Criterion

The bar (§5) is decided on warranted frames: recall >= 90% needs a
threshold at or below the 10th percentile of warranted kappa. The
ruled sweep grid is [0.5, 1.2]. The calibration criterion is therefore:

**the warranted-frame kappa 10th percentile must sit inside the ruled
grid with margin, so the bar is decidable inside the grid.**

- E_SCALE 25/50 fail the criterion: warranted p10 (0.186 / 0.372) is
  below the grid floor — no threshold in [0.5, 1.2] could meet the
  bar, and the slice would report NO default by construction of the
  scale choice, not by measurement.
- E_SCALE 75 is the SMALLEST candidate meeting the criterion:
  warranted p10 = 0.558 (0.058 above the floor), warranted
  distribution fully inside the grid [0.453, 1.133].
- E_SCALE 100/150 also meet it but push more of the unwarranted
  distribution above the grid, truncating the kappa-only curve's top
  end further. Minimal intervention wins: **E_SCALE = 75.0**.

## What the choice does and does not affect

- The proposed default scales linearly with `E_SCALE` (the bar-meeting
  threshold sits at the warranted p10 boundary, which scales with
  `E_SCALE`). The default is therefore conditional on `E_SCALE` — the
  receipt states this plainly.
- The F-C-1 margin test and the F-C-3 verdict are SCALE-INVARIANT:
  multiplying all kappa by a constant shifts the curves along the
  threshold axis but preserves the precision/recall trade-off shape
  (up to the fixed grid boundaries). The choice cannot manufacture a
  separation or a failure.
- The grid does NOT cover the full observed distribution at E_SCALE
  75: the unwarranted tail extends to 3.639, above the 1.20 grid top.
  That is reported in the kappa-scale report (M5) as a finding, not
  hidden: the warranted distribution is covered; the unwarranted tail
  is not.

## Whitepaper reference check

The whitepaper's own tabulated kappa values span 0.40-1.12. The
harness does NOT reproduce those values — it cannot, because
E_dialogue and Relevance are undefined in the documents, and the
tabulated values do not follow the :157 formula under any fixed E
(the 009 finding: the traces follow no router; kappa falls 1.12 ->
0.96 at the firing frame while 1/v rises 6.6x). What the calibration
does is put the harness's operationalized kappa on the same SCALE as
the whitepaper's tabulated values (same order of magnitude, same
range for warranted frames), so the ruled sweep range [0.5, 1.2] is
the range the measurement lives in.
