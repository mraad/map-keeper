# False "blocked" reports on the carriageway: results

Protocol: `docs/FP_CARRIAGEWAY.md` (written before the count). Run 2026-11-28 with
`scripts/fp_carriageway.py`, from saved files only. Output: `results/w2-fp/summary.json`.

## Result

| Item | Value |
|---|---|
| Frames | 32 empty frames at 45 m (phases C and D) |
| Vehicle boxes (confidence >= 0.25) | 21 (0.66 per frame; phase D alone: 0.50) |
| Street length in view (primary, secondary, tertiary) | 2,094.5 m |
| Boxes within 4.0 m of a street centreline (registered) | **4** |
| Rate rho | **1.91 per km** (95 % interval 0.52 - 4.89) |
| Sensitivity, 3.0 m | 4 boxes, 1.91 per km (0.52 - 4.89) |
| Sensitivity, 6.0 m | 7 boxes, 3.34 per km (1.34 - 6.89) |
| Scene-to-degree fit, largest residual | 0.007 m |

17 of the 21 false boxes are more than 4 m from every primary, secondary or tertiary centreline. Their
cause was not examined frame by frame. The 4 on the carriageway are in 4 different frames (C00, C01, C11,
D18).

## Detector model for the evaluation

A look at an open segment of length L reports "blocked" with P = 1 - exp(-0.0019097 x L).
A look at a blocked segment reports "blocked" with P = 0.95.

| Segment | Length | P(false "blocked") |
|---|---|---|
| Shortest (s14) | 26 m | 0.05 |
| Mean of the 23 segments | 220 m | 0.34 |
| Longest (s09, Pont Neuf) | 578 m | 0.67 |

The per-frame model gave 0.39 for every segment. The carriageway model is better on short segments and
worse on long ones, because a long segment has more street on which a false box can fall.

## Effect on the week-2 monitors (200 seeds, catalog time 0)

| Detector | At-risk segments per world | Worlds with one or more | Best look, median | Best look, 90th percentile |
|---|---|---|---|---|
| Per frame (week 2 first run) | 0.06 | 0.055 | 12.2 s | 28.0 s |
| **Carriageway (registered)** | **0.245** | **0.22** | **19.6 s** | **35.8 s** |
| No false positives | 1.24 | 0.72 | 37.5 s | 47.1 s |

## Limits

- 4 boxes: the interval spans a factor of 9. W3 sweeps rho over that interval.
- One scene, one photo date, one detector.
- The 4.0 m half-width is an assumption; 3.0 m gives the same count, 6.0 m gives 7 boxes.
