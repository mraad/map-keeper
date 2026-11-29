# map-keeper

**Can a drone keep a map true?** A drone that selects street segments by decision value per flight metre
should keep a route decision correct at a lower total cost than full coverage. This project tests that
claim in a simulator, on real streets with planted vehicles.

Status (2026-11-28): weeks 1 to 5 done. Week 5: the registered gate against not flying passed on 10,000
new paired seeds: the decision-aware drone's loss is 12.3 s (SE 1.0) below catalog-only, about 6 %
(`docs/RESULTS_W5.md`, protocol `docs/PREREG_W5.md`). Week 4 flew one world in drone-sim with the real detector
and showed it in map-pane (`results/w4-demo/demo.mp4`): the drone finds the block on Quai Saint-Michel and
the route moves to Pont Saint-Michel. Week 3: The registered gate passed: on 1,000 paired seeds the
decision-aware drone's loss is 663 s (SE 5) below full coverage. That gap is almost all flight time.
Against not flying at all, decision-aware is 8.8 s (SE 2.9) better: the stopping rule does most of the
work (`docs/RESULTS_W3.md`, protocol `docs/PREREG.md`). Week 2 built the street network (15 nodes,
23 segments, 140 routes from A to B), the ageing catalog and two monitors.
Week 1: The detection gate passed on the second attempt: an aerial-trained
detector (`yolo26m-obb.pt`, DOTAv1) finds 57 of 60 planted cars at 45 m (`docs/GATE2_W1_RESULTS.md`).
The first attempt, with COCO weights, failed (`docs/GATE_W1_RESULTS.md`). Plan and progress: `tasks/todo.md`. Blog: [week 1](https://thunderheadxpler.blogspot.com/2026/11/can-drone-keep-map-true-week-1-teaching.html),
[weeks 2 to 5](https://thunderheadxpler.blogspot.com/2026/11/can-drone-keep-map-true-weeks-2-4-fly.html).

## What is here

| Path | Function |
|---|---|
| `scripts/build_scene.py` | Builds `data/cite_ortho.tif`: IGN BD ORTHO 20 cm over Ile de la Cite, Paris |
| `scripts/fetch_models.py` | Downloads the vehicle models into `models/` and checks their SHA-256 |
| `scripts/check_models.py` | Places each model in the simulator and saves nadir frames |
| `MODELS.md` | Model sources, authors and licences |
| `results/w1-models/` | Frames and report from the model check |
| `scripts/gate_capture.py`, `scripts/gate_score.py` | Week 1 detection gates: capture frames, run the detector, score |
| `docs/GATE_W1.md`, `docs/GATE2_W1.md` | Gate protocols, written before scoring |
| `docs/GATE_W1_RESULTS.md`, `docs/GATE2_W1_RESULTS.md` | Gate results |
| `results/w1-gate/` | Gate manifests, raw detections and summaries (frames not in Git) |
| `tests/test_gate.py` | Gate sites, scoring and summaries reproduce; no simulator or detector needed |
| `data/osm_roads.json` | OSM streets of the scene, downloaded 2026-11-28 (in Git, so the gate sites reproduce) |
| `scripts/build_network.py` | Week 2: reduces the OSM streets to `data/network.json` (in Git) and draws `docs/images/network.jpg` |
| `map_keeper/catalog.py` | Week 2: segment records, memoryless ageing, the detector model, world sampling |
| `map_keeper/inquisitive_core.py` | Unchanged copy of inquisitive-map's exact-inference core (`Belief`), SHA-256 pinned |
| `map_keeper/monitor.py` | Week 2: stale and decision-risk monitors, crossing times, enter / exit events |
| `scripts/fp_carriageway.py`, `docs/FP_CARRIAGEWAY*.md` | Week 2: false vehicle boxes on the carriageway, 1.91 per km (protocol written before the count) |
| `scripts/monitor_report.py` | Week 2: describes the monitors on 200 sampled catalogs (`results/w2-monitors/`) |
| `map_keeper/evaluate.py`, `scripts/evaluate.py` | Week 3: six flight policies on paired worlds; `results/w3/` |
| `docs/PREREG.md`, `docs/RESULTS_W3.md` | Week 3 pre-registration (committed before any score) and results |
| `docs/PREREG_W5.md`, `docs/RESULTS_W5.md` | Week 5 pre-registration (gate against catalog-only, new seeds) and results; `results/w5/` |
| `scripts/demo_run.py`, `demo_map.py`, `demo_video.py` | Week 4: live demo flight with YOLO, map-pane steps, video (`results/w4-demo/`) |
| `tests/test_w3.py` | Tour, posterior equals `Belief.update`, stopping rule, truth arms |
| `tests/test_w2.py` | Network reproduces, ageing formulas, calibration, value of a look equals inquisitive-map's `Belief.value` |

`data/cite_ortho.tif`, `models/` and the detector weights are not in Git. The scripts rebuild or download them,
and each checks a pinned SHA-256: the orthophoto pixels in `build_scene.py`, the models in `fetch_models.py`,
the detector weights in `gate_score.py`.

```bash
uv run --with fastmcp --with numpy python -m unittest discover -s tests -v
```

`map_keeper/inquisitive_core.py` is an unchanged copy of `inquisitive_map/core.py` from the author's
inquisitive-map project (exact inference over open/blocked worlds). `catalog.load_core()` checks its pinned
SHA-256; do not edit it.

## Run the sim

map-keeper drives [drone-sim](https://github.com/mraad/drone-sim) through its MCP endpoint. It needs the
`capture_frame`, `place_object` and `remove_object` tools, which are in drone-sim `main` from its first public
commit `8f8f3cf`. The week-1 gates ran on the same code before drone-sim was published.

```bash
./scripts/build_scene.py
python3 scripts/fetch_models.py

# in the drone-sim folder
DRONE_SIM_BASEMAP=/path/to/map-keeper/data/cite_ortho.tif \
DRONE_SIM_ASSETS=/path/to/map-keeper/models \
uv run uvicorn server.app:app --port 9017
```

Open one browser tab on `http://127.0.0.1:9017/`. Then:

```bash
./scripts/check_models.py
```

The scene is flat (orthophoto only, no elevation model). Central Paris is almost flat, and a flat ground
makes `ground_m_per_px` exact.

## Scene

- Bounds (west, south, east, north): 2.3385, 48.8505, 2.3540, 48.8590. About 1,135 m by 946 m.
- Source: IGN Geoplateforme WMS, layer `HR.ORTHOIMAGERY.ORTHOPHOTOS`, 5677 by 4731 pixels at 0.2 m.
- drone-sim loads a texture of at most 4096 pixels on the long side, so the ground shows at about
  0.28 m per pixel.
- The layer serves IGN's newest photograph. `build_scene.py` pins the downloaded pixels (SHA-256
  `6763f085…`) and stops if IGN serves a different photograph. The week-1 gates used these pixels.
- IGN pixelates one block near the centre of the island (a protected site). The streets around it are clear.
- The photograph shows Notre-Dame during its reconstruction.

## Credits

- Orthophoto: IGN BD ORTHO, Licence Ouverte 2.0.
- Streets: © OpenStreetMap contributors, ODbL 1.0.
- Detector weights: Ultralytics YOLO26 (`yolo26m.pt`, `yolo26m-obb.pt`), AGPL-3.0, downloaded at run time.
- Vehicle models: see `MODELS.md`. Car Concept by Eric Chadwick (Darmstadt Graphics Group GmbH) and
  Cesium Milk Truck by Cesium are CC-BY-4.0.
