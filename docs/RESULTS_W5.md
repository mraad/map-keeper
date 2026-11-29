# Week 5 results: decision-aware flight against no flight

Protocol: `docs/PREREG_W5.md` (commit `fad07ee`), evaluator committed before the first week-5 seed
(`599328b`). Run 2026-11-28: `scripts/evaluate.py w5_main w5_wrong_rate w5_wrong_shape`, 687 s in all.
Raw rows and summaries: `results/w5/`. No deviation from the protocol.

PR 4 was squash-merged into `main` as `af68bb3`, so the two registration commits are not in the history
of `main`. They stay on GitHub with their times: https://github.com/mraad/map-keeper/pull/4/commits
(`fad07ee` 2026-11-28 23:24 UTC, `599328b` 23:26 UTC; the first week-5 result file is from 23:31 UTC).

## Main gate: passed

d = loss(catalog-only) - loss(decision-aware), per seed.

| Run (10,000 paired seeds) | mean d | 2 SE | Gate |
|---|---|---|---|
| **Main** (500000 - 509999) | **12.3 s** (SE 1.0) | 2.1 s | **pass** |
| Wrong rate (true half-life 2x) | 12.0 s (SE 1.0) | 2.0 s | reported |
| Wrong shape (Weibull 0.5 blocks) | 11.9 s (SE 1.0) | 2.0 s | reported |

Flying where a look can change the route beats not flying, by 12.3 s, about 6 % of the catalog-only
loss (202.8 s). The week-3 seeds gave 8.8 s (SE 2.9); the two estimates agree within 1.2 week-3 SE.

## Where the gain comes from

| Run | d > 0: worlds, mean d | d = 0: worlds | d < 0: worlds, mean d |
|---|---|---|---|
| Main | 542, +366.1 s | 5,645 | 3,813, -19.7 s |
| Wrong rate | 532, +357.0 s | 5,782 | 3,686, -19.0 s |
| Wrong shape | 539, +354.9 s | 5,719 | 3,742, -19.2 s |

The gain is rare and large. Of the 542 worlds with d > 0, 368 avoid a block that the catalog's route
enters (paired penalty outcomes: the 600 s penalty paid by catalog-only, not by decision-aware). In the
other 174, a look shows a segment open and the route gets shorter: a net gain of 73.7 s on average. Net of the 28
worlds that acquire a block (below), (368 - 28) x 600 s / 10,000 = 20.4 s, the penalty difference in
the policy table. In about 38 % the drone flies and loses 19.7 s on average: 12.4 s of flight, 2.9 s of
slower route and 4.4 s of penalty. The penalty comes from 28 worlds where the posterior moved the route
onto a block that the catalog's route missed (decision-aware pays the penalty, catalog-only does not). In the rest
the drone does not fly, and the result equals catalog-only.

## Main run, all policies (mean, seconds)

| Policy | Total loss (SE) | Route | Flight | Penalty | Route enters a block | Looks | Policy - decision-aware (SE) |
|---|---|---|---|---|---|---|---|
| **decision-aware** | **190.5** (2.0) | 107.9 | 5.8 | 76.9 | 0.128 | 0.60 | - |
| catalog-only | 202.8 (2.2) | 105.6 | 0.0 | 97.3 | 0.162 | 0 | **12.3** (1.0) |
| decision-aware, no stop | 743.5 (2.3) | 104.3 | 599.9 | 39.4 | 0.066 | 37.6 | 553.0 (2.2) |
| uncertainty-first | 811.5 (1.8) | 112.7 | 645.3 | 53.5 | 0.089 | 10.6 | 621.0 (1.5) |
| random | 813.5 (1.8) | 112.4 | 644.6 | 56.5 | 0.094 | 10.6 | 623.0 (1.5) |
| lawnmower | 853.5 (1.7) | 113.3 | 689.4 | 50.8 | 0.085 | 23 | 663.0 (1.5) |

The week-3 order of the policies holds on the new seeds. The stopping rule still does most of the work,
and uncertainty-first is still no better than random (2.0 s apart).

## Limits

The 600 s penalty only: week-3 sensitivity puts the gain near zero at a 300 s penalty and near 100 s at
2,400 s. All other limits of `docs/PREREG.md` apply: two-way streets, independent segments and
independent repeated looks, a myopic policy, a simulated detector.
