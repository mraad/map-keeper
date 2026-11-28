# Week 1 detection gate: results

Run 2026-11-27 and 2026-11-28. Protocol: `docs/GATE_W1.md` (written before scoring; no setting changed
after). Evidence: `results/w1-gate/manifest_{A,B}.json`, `detections_{A,B}.json`, `summary_{A,B}.json`.
Detector: Ultralytics 8.4.220, `yolo26m.pt` (COCO), image size 1280, device `mps`.

## Result: the gate fails

No altitude gives a vehicle recall of 0.8 or more. The highest recall in phase B is 0.22.
By the decision rule, the evaluation uses a simulated detector only, with its rates stated as assumptions.

### Phase B, the gate (20 sites, 60 Car Concept vehicles)

| Altitude | Recall | 95 % interval | False positives per empty frame | False positives per vehicle frame |
|---:|---:|---|---:|---:|
| 30 m | 0/60 = 0.00 | 0.00 – 0.06 | 0.00 | 0.00 |
| 45 m | 3/60 = 0.05 | 0.02 – 0.14 | 0.00 | 0.00 |
| 60 m | 13/60 = 0.22 | 0.13 – 0.34 | 0.00 | 0.05 |
| 90 m | 13/60 = 0.22 | 0.13 – 0.34 | 0.00 | 0.00 |

### Phase A, model selection (12 sites, 36 vehicles, 9 per model)

| Altitude | All models | Car Concept | Kenney red | Kenney yellow | Milk truck |
|---:|---:|---:|---:|---:|---:|
| 30 m | 0/36 | 0/9 | 0/9 | 0/9 | 0/9 |
| 45 m | 0/36 | 0/9 | 0/9 | 0/9 | 0/9 |
| 60 m | 4/36 | 4/9 | 0/9 | 0/9 | 0/9 |
| 90 m | 3/36 | 3/9 | 0/9 | 0/9 | 0/9 |

All models scored 0 at 30 m. The tie rule selected Car Concept (most detections over all altitudes).

## What the frames show

- **The detector finds the objects and gives them the wrong class.** In `A00_30m_vehicles.jpg` the true
  centre of one truck is at pixel (598, 362); a box has its centre at (596, 363), with the label "kite".
  The most frequent labels on vehicles are "cell phone", "kite" and "traffic light".
- **Cars painted in the orthophoto are not a problem for this detector.** 128 empty frames (48 in phase
  A, 80 in phase B) gave zero vehicle-class boxes at a confidence of 0.25 or more.
- The low-poly models were never called a vehicle. Only the realistic model was, and only from 45 m up.

## Not part of the gate (examined after the result)

A box of any class, at a confidence of 0.25 or more, centred on the vehicle:

| Altitude | Phase A | Phase B |
|---:|---:|---:|
| 30 m | 21/36 | 29/60 |
| 45 m | 19/36 | 36/60 |
| 60 m | 13/36 | 34/60 |
| 90 m | 4/36 | 13/60 |

So ignoring the class does not reach 0.8 either (best 0.60), and it brings false boxes on empty frames
(0.05 to 0.55 per frame in phase B). This check was not registered. Do not use it as a gate result.

## Why

COCO weights learned vehicles from ground-level photographs. A vehicle seen from straight above is out
of that distribution. `docs/GATE_W1.md` named this limit before the run.

## Run notes

- The browser link to the simulator dropped two times in early runs. Both drops occurred in the same
  second as a Chrome network error (`ConnectionHandler failed with net error: -2`) in the browser log.
  The page reconnected in 0.8 s and kept its scene. `scripts/gate_capture.py` now waits and repeats the
  call. The two scored runs had 0 drops (`link_drops` in the manifests). Frames from the dropped runs
  were deleted and not scored.
- The frames are not in Git (`results/w1-gate/frames/`, 256 files).

## Options (not decided)

1. **Follow the plan: simulated detector only.** Recall and false-positive rate become labeled
   assumptions with a sensitivity sweep. The week 4 demo then shows detections from the simulated
   detector, not from YOLO.
2. **Second gate with a detector trained on aerial images.** Ultralytics publishes oriented-box weights
   trained on DOTA (nadir aerial images; classes include "small vehicle" and "large vehicle"). This is a
   new detector, so it needs its own registered gate on new sites. It replaces the COCO detector of
   yolo-kalman as the sensor.
3. **Oblique camera.** Closer to ground-level photographs, but the pixel-to-ground mapping is no longer
   a simple scale.
