# Week 1 detection gate 2 (aerial-trained detector): results

Run 2026-11-28. Protocol: `docs/GATE2_W1.md`, written before this detector saw any frame; no setting
changed after. Evidence: `results/w1-gate/manifest_{C,D}.json`, `detections_{C,D}.json`,
`summary_{C,D}.json`. Detector: Ultralytics 8.4.220, `yolo26m-obb.pt` (DOTAv1), image size 1024,
device `mps`. Both runs had 0 link drops.

**This is the second detector attempt.** Gate 1 (COCO weights) failed; see `docs/GATE_W1_RESULTS.md`.

## Result: gate 2 passes at 45 m

| Altitude | Recall (phase D, 60 vehicles) | 95 % interval | False positives per empty frame | False positives per vehicle frame |
|---:|---:|---|---:|---:|
| 30 m | 22/60 = 0.37 | 0.26 – 0.49 | 0.80 | 0.55 |
| **45 m** | **57/60 = 0.95** | **0.86 – 0.98** | **0.50** | **0.75** |
| 60 m | 59/60 = 0.98 | 0.91 – 1.00 | 0.55 | 0.90 |
| 90 m | 59/60 = 0.98 | 0.91 – 1.00 | 0.40 | 1.10 |

The chosen altitude is **45 m**, the lowest altitude with recall of 0.8 or more. The lower end of its
95 % interval (0.86) is also above 0.8.

By the decision rule, the evaluation's simulated detector uses, at 45 m: recall 0.95, and 0.50 false
vehicle boxes per frame with no placed vehicle. The week 4 demo uses this detector.

## Phase C, model selection (36 vehicles, 9 per model)

| Altitude | All | Car Concept | Kenney red | Kenney yellow | Milk truck |
|---:|---:|---:|---:|---:|---:|
| 30 m | 5/36 | 5/9 | 0/9 | 0/9 | 0/9 |
| 45 m | 10/36 | 9/9 | 0/9 | 1/9 | 0/9 |
| 60 m | 10/36 | 9/9 | 0/9 | 1/9 | 0/9 |
| 90 m | 10/36 | 9/9 | 0/9 | 1/9 | 0/9 |

Car Concept was selected (highest recall at 30 m).

## What this means

- **The pass is for one realistic model only.** The low-poly models scored 1 of 81 over phase C. The
  evaluation must use Car Concept or other realistic models. A street of identical sports cars is not a
  street; more realistic models would strengthen the result, but each needs its own check.
- **The detector reports vehicles where none was placed.** Most are `small vehicle` boxes on empty frames
  (16 at 30 m, 9 at 45 m over 20 frames). Many are probably real cars painted in the orthophoto, which
  the planted truth does not contain. The protocol counts them all as false positives. For the
  evaluation, a false "blocked" report on a segment is the effect that matters, so this rate goes into
  the simulated detector as is.
- **30 m is too low.** At 0.06 m per pixel after the resize, the car is larger than most DOTA vehicles.
- **Recall at 45 m comes from 20 sites on one scene with one model,** and from a second attempt after a
  failure. Treat 0.95 as an upper estimate for the evaluation; the sensitivity sweep must include lower
  recall values.

## Changes to the plan

- Fixed flight altitude: 45 m.
- Sensor: `yolo26m-obb.pt` (DOTAv1), not the COCO detector of yolo-kalman. Tracking is not part of
  the evaluation (single frames).
- Vehicle model: Car Concept.
