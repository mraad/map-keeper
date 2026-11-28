# Week 1 detection gate: protocol

Written 2026-11-27, before any frame was scored. Results go in `docs/GATE_W1_RESULTS.md`.

## Question

Does the detector find planted vehicles in rendered nadir frames often enough to be the sensor of the
evaluation? The plan's gate: car recall of 0.8 or more at the lowest altitude at which one pass covers
the width of a segment. If the gate fails, the evaluation uses a simulated detector only, and the blog
post says so.

## Fixed settings

| Item | Value |
|---|---|
| Scene | `data/cite_ortho.tif`, flat, drone-sim branch `feat/capture-place` |
| Frame | `capture_frame`, camera `nadir`, 1280 x 720, vertical field of view 60 degrees |
| Altitudes | 30, 45, 60, 90 m above ground |
| Detector | Ultralytics YOLO26m (`yolo26m.pt`, COCO weights, no fine-tuning) |
| Inference | image size 1280, confidence threshold 0.25, default NMS-free head |
| Vehicle classes | COCO `car` (2), `bus` (5), `truck` (7), counted together as "vehicle" |
| Streets | `data/osm_roads.json`: OSM ways with highway = primary, secondary, tertiary, residential, unclassified, living_street |

At 30 m the frame covers 61.6 m by 34.6 m of ground. The frame is north-up, so the smaller side (34.6 m)
is the worst-case cover across a street. The widest tagged street in `data/osm_roads.json` has 5 lanes
(about 18 m of carriageway), so each listed altitude covers a segment's width in one pass.

Deviation from the plan: the plan names yolo-kalman. Its environment is CUDA-only and is not installed on
this computer. The gate runs the same detector model directly. The tracker is not part of the gate,
because the gate scores single frames.

## Sites and vehicles

- A site is a point on an OSM way, drawn at random in proportion to way length (seeded). A site is at
  least 80 m from the scene edge and at least 40 m from every other site.
- At each site, 3 vehicles stand along the way at -12 m, 0 m and +12 m from the site (each +/- 1 m), with
  a side offset of +/- 2 m. The heading follows the way, turned by 0 or 180 degrees, +/- 5 degrees.
- Lengths: Kenney trucks 5.0 m, milk truck 6.0 m, Car Concept 4.5 m.
- At each site the drone takes 4 frames with no placed vehicle (one per altitude), then 4 frames with
  the 3 vehicles.

## Two phases

Choosing the best model and testing the gate on the same vehicles would inflate recall. So:

1. **Phase A, selection.** 12 sites, seed 1101, 36 vehicles. Each of the 4 models (`kenney-truck-red`,
   `kenney-truck-yellow`, `milk-truck`, `car-concept`) appears 9 times. The selected model is the one
   with the highest recall at 30 m. A tie goes to the model with the highest recall over all altitudes,
   then to the first in the list above.
2. **Phase B, gate.** 20 new sites, seed 1102, 60 vehicles, the selected model only. Phase B sites are
   at least 40 m from phase A sites.

## Scoring

- A placed vehicle is **detected** when a vehicle-class box with confidence of 0.25 or more has its
  centre within half the vehicle's length of the vehicle's true centre, in metres on the ground. A box
  can match one vehicle only (the nearest).
- The true centre in the image comes from the frame metadata: `u = W/2 + (x_vehicle - x_drone) / mpp`,
  `v = H/2 + (z_vehicle - z_drone) / mpp`, with `mpp = ground_m_per_px`.
- **Recall** = detected vehicles / placed vehicles, per altitude, with a 95 % Wilson interval.
- **False positives on empty frames** = vehicle-class boxes per frame with no placed vehicle. These are
  cars painted in the orthophoto, or other errors.
- **False positives on vehicle frames** = boxes that match no placed vehicle, per frame.
- The score file keeps every box with confidence of 0.05 or more, so other thresholds can be examined
  later. Only 0.25 counts for the gate.

## Decision rule

- The **chosen altitude** is the lowest of 30, 45, 60, 90 m at which phase B recall is 0.8 or more.
- The gate **passes** if a chosen altitude exists. Checking 4 altitudes gives 4 chances to pass; the
  results state the recall at all 4.
- If the gate fails, the evaluation uses a simulated detector only, with rates stated as assumptions.
- If the gate passes, the simulated detector of the evaluation uses the phase B recall and the phase B
  false-positive rates at the chosen altitude.
- The result is kept and reported for all outcomes.

## Limits known before the run

- The ground texture shows at about 0.28 m per pixel, and the frame at 30 m is 0.048 m per pixel. The
  vehicles are sharp and the ground is blurred. Real drone video does not look like this.
- COCO weights were trained on ground-level photos. Nadir views of vehicles are out of distribution.
- No model is an ordinary sedan or hatchback.
- 60 vehicles give a 95 % interval of about +/- 0.10 near a recall of 0.8.
- Rendering is not guaranteed to be identical between runs or computers. The frames of the run are the
  evidence; `results/w1-gate/manifest_<phase>.json` and `detections_<phase>.json` are kept in Git, the frames are not.
