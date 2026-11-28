# Week 3 results: decision-aware flight against full coverage

Protocol: `docs/PREREG.md` (commit `40ac96f`), evaluator committed before the first registered seed
(`ffb1f55`). Run 2026-11-28: `scripts/evaluate.py main wrong_rate wrong_shape sensitivity`, 92 s on 16
processes. Raw rows and summaries: `results/w3/`. No deviation from the protocol.

## Main gate: passed

| Run (1,000 paired seeds) | lawnmower - decision-aware | 2 SE | Gate |
|---|---|---|---|
| **Main** | **663.1 s** (SE 5.0) | 10.0 s | **pass** |
| Wrong rate (true half-life 2x) | 664.4 s (SE 4.2) | 8.3 s | pass |
| Wrong shape (Weibull 0.5 blocks) | 668.7 s (SE 4.5) | 9.0 s | pass |

All 25 sensitivity cells also give lawnmower - decision-aware > 2 SE (smallest: 306 s, cell 8).

**Read this with care.** The pass is almost entirely flight time. The budget is full coverage, so
lawnmower always flies 689.4 s; decision-aware flies 5.9 s on average. The registered gate was the wrong
bar: any policy that flies little passes it, including catalog-only, which never flies.

## Main run, all policies (mean +- SE, seconds)

| Policy | Total loss | Route | Flight | Penalty | Route enters a block | Looks | Policy - decision-aware |
|---|---|---|---|---|---|---|---|
| **decision-aware** | **199.9 +- 6.8** | 107.6 | 5.9 | 86.4 | 0.144 | 0.59 | - |
| catalog-only | 208.7 +- 7.2 | 104.9 | 0.0 | 103.8 | 0.173 | 0 | **8.8 +- 2.9** |
| decision-aware, no stop | 751.0 +- 7.7 | 104.1 | 598.3 | 48.6 | 0.081 | 38.6 | 551.2 +- 7.0 |
| random | 821.5 +- 6.0 | 112.2 | 644.5 | 64.8 | 0.108 | 10.6 | 621.6 +- 5.1 |
| uncertainty-first | 822.9 +- 6.0 | 112.3 | 646.4 | 64.2 | 0.107 | 10.5 | 623.0 +- 5.1 |
| lawnmower | 863.0 +- 5.8 | 112.4 | 689.4 | 61.2 | 0.102 | 23 | 663.1 +- 5.0 |

## What the numbers say

1. **The stopping rule does the work.** Decision-aware with and without the stop rank looks the same way.
   Without the stop it flies 598 s and loses by 551 s. Most of the gain over coverage is the decision
   not to fly.
2. **Flying a little beats not flying, by a small margin.** Decision-aware beats catalog-only by
   8.8 s (SE 2.9), about 4 % of the loss. It flies in a minority of worlds (0.59 looks per world) and
   cuts the share of routes that enter a block from 0.173 to 0.144.
3. **More looks buy fewer blocks, at a price the loss does not repay.** Lawnmower's route enters a block
   in 0.102 of worlds, and decision-aware without stop in 0.081, against 0.144 for decision-aware. At
   600 s per block and 1 s per second of flight, those looks cost more than the blocks they avoid.
4. **Ranking without a value model is no better than random.** Uncertainty-first and random give
   losses 1.4 s apart, with an SE of 6.0 s on each.

## Registered arms: the catalog's model is wrong

| Run | catalog-only - decision-aware | Decision-aware looks |
|---|---|---|
| Main | 8.8 +- 2.9 s | 0.59 |
| Wrong rate | 12.9 +- 3.1 s | 0.57 |
| Wrong shape | 12.6 +- 3.1 s | 0.57 |

The advantage over catalog-only survives both wrong models and is slightly larger. Both arms make blocks
stickier than the catalog believes, so a flight that confirms a block is worth more than the catalog
expects. These are single runs; the main-run difference and the arm differences overlap within 1 SE.

## Sensitivity (200 seeds per cell): catalog-only - decision-aware

Penalty by flight price (recall 0.95, rho 1.91 per km):

| Penalty \ price | x0.5 | x1 | x2 | x4 |
|---|---|---|---|---|
| 300 s | 3.4 +- 2.5 | 2.1 +- 1.6 | 1.9 +- 1.4 | -0.1 +- 0.1 |
| 600 s | 11.4 +- 7.9 | 7.6 +- 7.7 | 19.9 +- 8.4 | 4.2 +- 4.1 |
| 1,200 s | 85.9 +- 23.6 | 53.5 +- 18.5 | 26.5 +- 13.9 | 35.9 +- 14.9 |
| 2,400 s | 107.0 +- 42.9 | 91.1 +- 39.0 | 47.9 +- 27.4 | 41.2 +- 29.3 |

Detector recall by false-box rate rho (penalty 600 s, price 1):

| Recall \ rho | 0.52 / km | 1.91 / km | 4.89 / km |
|---|---|---|---|
| 0.95 | 29.0 +- 9.3 | 10.5 +- 6.3 | 13.2 +- 6.1 |
| 0.85 | 9.5 +- 7.8 | 3.0 +- 4.4 | 15.0 +- 6.0 |
| 0.75 | -5.0 +- 5.4 | 10.1 +- 5.7 | 1.6 +- 2.5 |

- The value of flying grows with the penalty: from about 0 at 300 s to about 100 s at 2,400 s.
  A higher flight price lowers it, as expected.
- At 200 seeds the detector cells are noisy (SE 2.5 - 9.3 s). Three of 9 cells are above 2 SE
  (recall 0.95 with rho 0.52 and 4.89; recall 0.85 with rho 4.89); the other 6 are not. The cells do not
  show a clean trend with recall or rho at this seed count.
- No cell shows decision-aware clearly worse than catalog-only (the smallest is -5.0 +- 5.4 s): the
  stopping rule falls back to "do not fly".

## Limits

- The gate compared against a full-coverage budget, so it measured flight cost more than decision
  value. The catalog-only comparison is the informative one, and it was secondary.
- Decision-aware is myopic (one look ahead). With the stop rule it rarely makes a second look.
- Simulated detector from gate-2 rates; two-way reduced network; independent segments; a world that
  does not change during the flight; the vehicle waits for the drone.
- `results/w3/dev.json` is the development run (seeds 0 - 99) and is not part of the result.
