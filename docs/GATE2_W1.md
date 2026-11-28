# Week 1 detection gate 2 (aerial-trained detector): protocol

Written 2026-11-28, before the new detector saw any frame. Results go in `docs/GATE2_W1_RESULTS.md`.

## Why a second gate

Gate 1 failed (`docs/GATE_W1_RESULTS.md`): COCO weights find vehicles seen from straight above but give
them the wrong class. The owner chose one more attempt with a detector trained on nadir aerial images.
If gate 2 also fails, the evaluation uses a simulated detector only.

## What changes from gate 1

| Item | Gate 1 | Gate 2 |
|---|---|---|
| Weights | `yolo26m.pt` (COCO) | `yolo26m-obb.pt` (DOTAv1, oriented boxes), SHA-256 `23e0630f66857cf4b87535f6e705b065f1e8a33603640b8e61ace85b75312903` |
| Vehicle classes | `car`, `bus`, `truck` | `small vehicle`, `large vehicle` |
| Image size | 1280 | 1024 (the size the weights were trained at) |
| Sites | phases A and B | new phases C and D |

Everything else is the same as `docs/GATE_W1.md`: scene, frame (nadir, 1280 x 720, 60 degrees),
altitudes 30, 45, 60, 90 m, confidence threshold 0.25, 3 vehicles per site, the placement rules, the
matching rule (box centre within half the vehicle's length; for an oriented box, the centre of its
axis-aligned bounds), Wilson intervals, and the two false-positive counts.

## Phases

1. **Phase C, selection.** 12 sites, seed 1103, 36 vehicles, 9 per model (`kenney-truck-red`,
   `kenney-truck-yellow`, `milk-truck`, `car-concept`). Selected model: highest recall at 30 m; a tie goes
   to the highest recall over all altitudes, then to the first in the list.
2. **Phase D, gate.** 20 sites, seed 1104, 60 vehicles, the selected model only.

Sites of phases C and D are at least 40 m from each other and from all sites of phases A and B.

## Decision rule

Same as gate 1. The chosen altitude is the lowest of 30, 45, 60, 90 m at which phase D recall is 0.8 or
more. The gate passes if a chosen altitude exists. If it passes, the simulated detector of the
evaluation uses the phase D recall and false-positive rates at the chosen altitude, and the week 4 demo
uses this detector. If it fails, the evaluation uses a simulated detector only. The result is kept and
reported for all outcomes. This is the last detector attempt in week 1.

## Limits known before the run

- This is a second attempt after a failed first one. The results must say so.
- At 30 m a frame pixel is 0.048 m on the ground (0.06 m after the resize to 1024). DOTA images are
  mostly coarser. The higher altitudes are closer to the training data.
- The vehicles are sharp 3D models on a blurred ground; real drone video does not look like this.
- The gate 2 detector is not the detector of yolo-kalman. The week 4 demo then needs these weights.
- The selected model in phase C can differ from gate 1's.
