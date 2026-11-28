# Vehicle models

`scripts/fetch_models.py` downloads these files into `models/` (not in Git) and checks each against a
pinned SHA-256. `scripts/check_models.py` loads all of them in drone-sim; frames from 2026-11-27 are in
`results/w1-models/`.

| File | Model | Author | Licence | Source | Kind |
|---|---|---|---|---|---|
| `kenney-truck-red.glb`, `kenney-truck-yellow.glb`, `Textures/colormap.png` | Starter Kit Racing trucks | Kenney | MIT (repository licence); Kenney states that his assets are CC0 | github.com/KenneyNL/Starter-Kit-Racing, `models/` | Low-poly |
| `milk-truck.glb` | Cesium Milk Truck | Cesium | CC-BY-4.0 | github.com/KhronosGroup/glTF-Sample-Assets, `Models/CesiumMilkTruck` | Low-poly, textured |
| `car-concept.glb` | Car Concept | Eric Chadwick, Darmstadt Graphics Group GmbH | CC-BY-4.0 | same repository, `Models/CarConcept` | Realistic |
| `toy-car.glb` | Toy Car | Guido Odendahl, Eric Chadwick | CC0-1.0 | same repository, `Models/ToyCar` | Toy on a cloth; not a street vehicle |

Notes:

- No model needs a glTF extension that drone-sim cannot load (no Draco, no Meshopt).
- The Kenney models read `Textures/colormap.png` next to them; keep the folder layout.
- CC-BY models need attribution in the README, the video and the blog post.
- Gap: there is no ordinary sedan or hatchback. Car Concept is a sports car; the others are trucks.
  COCO has separate `car` and `truck` classes, so the gate counts both as a vehicle.
- `toy-car.glb` stays only as a loader test. Do not use it in the gate.
