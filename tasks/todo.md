# map-keeper plan

Question: can a drone keep a map true? Plan agreed 2026-11-27. Explainer (private):
https://claude.ai/artifact/Lrvw7wkvUj7uiJTHy4bYKV

## W1 (30 Nov – 6 Dec): frames and the detection gate

- [x] drone-sim PR: `capture_frame`, `place_object`, `remove_object` (PR 21, merged 2026-11-28 as `9349c14`)
- [x] IGN BD ORTHO 20 cm: `scripts/build_scene.py` writes `data/cite_ortho.tif` (new scene: Ile de la Cite, flat)
- [x] Car models: Kenney trucks (low-poly), Car Concept (realistic, CC-BY-4.0), milk truck; `MODELS.md`.
      All load in drone-sim (`results/w1-models/`). Gap: no ordinary sedan
- [x] Ortho-car false positives: 0 vehicle-class boxes on 128 empty frames (`docs/GATE_W1_RESULTS.md`)
- [x] Detection gate: **FAILED** 2026-11-28. Best recall 0.22 (13/60, at 60 m and 90 m); 0/60 at 30 m.
      COCO YOLO26m finds the objects but calls them "kite" or "cell phone". Protocol `docs/GATE_W1.md`,
      results `docs/GATE_W1_RESULTS.md`.
- [x] Owner chose a second registered gate with DOTA-trained weights (`docs/GATE2_W1.md`)
- [x] Detection gate 2: **PASSED** 2026-11-28 at 45 m. Recall 57/60 = 0.95 (95 % CI 0.86 – 0.98),
      0.50 false vehicle boxes per empty frame. Car Concept only; low-poly models fail.
      Results `docs/GATE2_W1_RESULTS.md`. Fixed altitude 45 m; sensor `yolo26m-obb.pt`

## W2 (7 – 13 Dec): network, catalog, monitors

- [x] OSM subgraph: `scripts/build_network.py` -> `data/network.json`. Primary + secondary + tertiary,
      20 m merge, dead ends removed: 15 nodes, 23 segments, 140 A-B routes. A = Place Saint-Michel,
      B = Hotel de Ville. Two-way only (Belief has no direction)
- [x] Catalog (`map_keeper/catalog.py`): 12 uncertain segments drawn per seed, rest known open.
      Mean block 30 min, pi = 0.10, half-life 18.7 min, ages U(0, 120 min), p0 = detector posterior.
      Calibrated by construction (tested on 400 seeds). Exports an inquisitive-map scenario (seconds)
- [x] Monitors (`map_keeper/monitor.py`): stale (half-life drift, closed-form t*) and decision risk
      (value of one look >= 30 s, exact, equals `Belief.value`; t* by scan + bisection); enter / exit
      events per geo-ontology A33 (copied, not imported). `scripts/monitor_report.py`, `tests/test_w2.py`

## W3 (14 – 20 Dec): registration, policy, evaluation

- [x] `docs/PREREG.md` committed (`40ac96f`) before any policy code or registered seed
- [x] Policy: value of one look per flight second, stop when no look pays (`map_keeper/evaluate.py`,
      evaluator committed `ffb1f55` before the registered runs)
- [x] Main gate: **PASSED**, lawnmower - decision-aware = 663.1 s (SE 5.0). Almost all flight time: the
      budget is full coverage. Decision-aware - catalog-only = -8.8 s (SE 2.9): flying a little pays, a little
- [x] Wrong-rate arm: pass (664.4 s, SE 4.2); vs catalog-only 12.9 s (SE 3.1)
- [x] Wrong-shape arm: pass (668.7 s, SE 4.5); vs catalog-only 12.6 s (SE 3.1)
- [x] Sensitivity: 16 penalty x price cells, 9 recall x rho cells; all pass the gate; the value over
      catalog-only grows with the penalty (about 0 at 300 s, about 100 s at 2,400 s)
- [x] Result kept: `docs/RESULTS_W3.md`, `results/w3/`

## W4 (21 – 27 Dec): demo

- [x] One real-YOLO run (`scripts/demo_run.py`): seed 100030, first main seed where catalog-only enters a
      block and decision-aware does not (30 of 1,000). Looks s01 (open), s12 (blocked, 9 boxes), s12
      (blocked, 10 boxes); route moves to Pont Saint-Michel; loss 154 s vs 716 s. Real reports = simulated
- [x] map-pane steps (`scripts/demo_map.py`) and video `results/w4-demo/demo.mp4` (34 s, `scripts/demo_video.py`)

## W5 (28 – 31 Dec): blog

- [x] Blogger draft on thunderheadxpler.blogspot.com (owner publishes)
- [x] Public GitHub repo `mraad/map-keeper` (MIT)

## W5b: catalog-only as the main gate

The week-3 seeds already show catalog-only - decision-aware = 8.8 s (SE 2.9). A gate on those seeds would
not be a registration, so the new gate uses fresh seeds. Per-seed SD of the difference is 91.4 s; 42 of
1,000 worlds gain, 376 lose a little (flight cost), 582 tie.

- [x] `docs/PREREG_W5.md`: claim, d = loss(catalog-only) - loss(decision-aware), pass if mean(d) > 2 SE.
      World, loss, policy, budget, detector: unchanged from `docs/PREREG.md`. Seeds 500000 - 509999
      (10,000; power about 0.9 even at the low end of the week-3 interval, 3 s). Arms on fresh seeds:
      wrong rate 600000+, wrong shape 700000+ (10,000 each), reported, not gated. Committed `fad07ee`
- [x] `scripts/evaluate.py`: add runs `w5_main`, `w5_wrong_rate`, `w5_wrong_shape`, written to `results/w5/`;
      print the catalog-only difference. Committed `599328b` before the runs. Week-3 results byte-identical
- [x] Gate: **PASSED**, catalog-only - decision-aware = 12.3 s (SE 1.0). Wrong rate 12.0 (SE 1.0), wrong
      shape 11.9 (SE 1.0). 542 worlds gain (+366 s; 368 avoid a block), 3,813 lose (-19.7 s; 28 acquire one), 5,645 tie. `docs/RESULTS_W5.md`
- [x] Update `docs/index.html`, `README.md`
- [x] Second blog post retitled "Weeks 2-5: Fly Only Where It Matters" and updated 2026-11-29 (live, same URL):
      "Week 5: the fair gate" section, new "Next"

## Out of scope

Altitude as an action, vehicles moving during a flight, approximate inference on the full grid, an LLM pilot.

## Notes

- 2026-11-27: at 45 m AGL a 1280x720 nadir frame is 0.072 m/px, but the Esri ortho is 0.5 m/px, so the
  ground is a blur at that height. IGN 20 cm is still about 3x coarser than the frame. The gate must test
  whether YOLO finds a sharp 3D car on a blurred ground, and how many painted cars it reports.
- Khronos ToyCar.glb (CC0-1.0) loads and scales correctly; it is a toy, not a street car. Still need the
  low-poly and the realistic model.
- Run the sim for map-keeper with `DRONE_SIM_ASSETS=<models dir> PORT=<port> ./notre_dame.sh` plus one
  headless Chrome tab on that port.
- 2026-11-27: new scene instead of the Notre-Dame one. drone-sim caps the ground texture at 4096 px, so the
  2 km Notre-Dame scene cannot show 20 cm imagery. The Ile de la Cite scene (1,135 m x 946 m) shows at
  0.28 m per pixel and holds the island, both river arms and the bridges.
- The scene is flat (no DEM): the 30 m surface model tilts streets and buries wheels.
- drone-sim PR 21 merged 2026-11-28; use drone-sim `main`.
- 2026-11-28: drone-sim published as a new public repo with one commit (`8f8f3cf`). The old history,
  PRs 1-23 and the commits named above (`9349c14`, ...) are in the private `mraad/drone-sim-archive`.
- 2026-11-28 (W2): with false boxes counted per frame (P = 0.39 per look), only 0.06 segments per world
  were worth a look (>= 30 s). Owner chose to count false boxes on the carriageway only. Protocol
  `docs/FP_CARRIAGEWAY.md` written before the count: 4 of 21 boxes within 4 m of a centreline,
  rho = 1.91 / km (0.52 - 4.89). With it: 0.245 at-risk segments per world, median best look 19.6 s.
- inquisitive-map has no Git repo and is not public. Owner chose to copy its `core.py` unchanged into
  `map_keeper/inquisitive_core.py` (SHA-256 pin kept), so the public repo runs alone.
