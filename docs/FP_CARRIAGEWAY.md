# False "blocked" reports on the carriageway: protocol

Written 2026-11-28, before any carriageway count was made. Results go in `docs/FP_CARRIAGEWAY_RESULTS.md`.

## Question

The week-2 detector model counts false vehicle boxes per frame (0.50 per empty frame at 45 m, gate 2).
Under that model a look at an open segment reports "blocked" with P = 1 - exp(-0.5) = 0.39, and almost
no look is worth a flight (`results/w2-monitors/summary.json`). The route decision needs a different
quantity: false vehicle boxes *on the segment's carriageway*. This protocol fixes the rule that measures
it, from the saved gate detections. No new frames, no new detector run.

## Rule

- **Boxes:** the saved gate-2 boxes (`results/w1-gate/detections_{C,D}.json`) with a class in
  `gate_score.VEHICLE` and confidence of 0.25 or more, on the **empty frames at 45 m** of phases C and D
  (12 + 20 = 32 frames). Empty frames have no planted vehicle, so every such box is false. Phase C
  empty frames are valid: they come before any vehicle is placed and do not depend on the model.
- **Streets:** the OSM ways of `data/osm_roads.json` with highway = primary, secondary or tertiary
  (`build_network.KEEP`), as polylines.
- **On the carriageway:** the box centre on the ground is within **4.0 m** of a street polyline.
  The box centre goes to the ground with the gate's own rule (`u = W/2 + (x - x_drone) / mpp`,
  `v = H/2 + (z - z_drone) / mpp`).
- **Street length in view:** the length of those polylines inside the frame footprint
  (W x mpp by H x mpp, north-up, centred on the drone), by sampling every 0.5 m.
- **Rate:** rho = carriageway boxes / street metres in view, with a 95 % interval from the Poisson
  count (exact, Garwood).
- **Detector model for the evaluation:** a look at an open segment of length L reports "blocked" with
  P = 1 - exp(-rho x L). A look at a blocked segment reports "blocked" with P = 0.95 (gate 2 recall).
- The scene-to-degree mapping comes from a least-squares affine fit of the planted vehicles' (x, z)
  against their (lat, lon) in the same manifests.

## Decision

- The registered value is the 4.0 m rate. Rates at 3.0 m and 6.0 m are reported to show the
  sensitivity, and are not used.
- If the count is 0, rho is set to the upper end of its 95 % interval, not to 0.
- The result replaces the per-frame model in `map_keeper/catalog.py` and is frozen in `docs/PREREG.md`.
  It is kept whichever way it goes.

## Why 4.0 m

Planted vehicles stood within 2 m of the centreline (`docs/GATE_W1.md`). 4.0 m holds one lane each way
around the centreline. On the wide streets (up to 18 m of carriageway) cars parked at the kerb fall
outside it. On narrow streets they fall inside, and a car there does block the street. The value is an
assumption, chosen before the count.

## Limits known before the count

- 32 frames and a small street length: the interval will be wide.
- The OSM centreline of a dual carriageway is one way per direction; a box between the two ways can be
  within 4 m of both. It counts once.
- Cars in the orthophoto are the only source of false boxes here. Real video has other sources.
