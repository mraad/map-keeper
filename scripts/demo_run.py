#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["fastmcp", "numpy", "ultralytics"]
# ///
"""Week-4 demo: the decision-aware drone flies one world in drone-sim, with the real detector.

The world is a registered main-run seed (default 100030: the first main seed where the
catalog-only route enters a block and the simulated decision-aware route does not). Car
Concept vehicles stand on every truly blocked segment. Each look flies the segment at 45 m
and captures a nadir frame every FRAME_STEP_M; YOLO (gate-2 weights) runs on each frame. A
look reports "blocked" when a vehicle box (confidence >= 0.25) has its ground centre within
4.0 m of the segment centreline (docs/FP_CARRIAGEWAY.md). The report updates the exact
posterior; the next look is the decision-aware choice. A demo, not evidence: the evaluation
is docs/RESULTS_W3.md.

Needs drone-sim with one tab on the Ile de la Cite scene (README, "Run the sim").
Usage: scripts/demo_run.py [--seed 100030] [--url http://127.0.0.1:9017/mcp/]
Writes results/w4-demo/run.json and results/w4-demo/frames/*.jpg.
"""
import argparse
import asyncio
import base64
import json
import math
import random
import shutil
import sys
from pathlib import Path

import gate_capture  # noqa: E402  (scripts/ is on sys.path when a script runs)
import gate_score  # noqa: E402
from fastmcp import Client  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import ALTITUDE_M, HALF_WIDTH_M, load_network  # noqa: E402
from map_keeper.evaluate import Config, Flight, make_world, next_look  # noqa: E402
from map_keeper.geo import M_LON, box_ground, line_dist, offset, to_xy  # noqa: E402

OUT = ROOT / "results" / "w4-demo"
FRAME_STEP_M = 40.0  # a 45 m nadir frame covers 92 m x 52 m of ground
MODEL = "car-concept"


def along(points: list[list[float]], step: float) -> list[tuple[float, float]]:
    """Points every `step` metres (or less, evenly) along a lat/lon polyline, both ends included."""
    xy = [to_xy(*p) for p in points]
    cum = [0.0]
    for a, b in zip(xy, xy[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    n = max(1, math.ceil(cum[-1] / step))
    out = []
    for i in range(n + 1):
        target = cum[-1] * i / n
        j = max(1, next((k for k, c in enumerate(cum) if c >= target), len(cum) - 1))
        d = cum[j] - cum[j - 1]
        t = 0.0 if d == 0 else (target - cum[j - 1]) / d
        pa, pb = points[j - 1], points[j]
        out.append((pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1])))
    return out


def midpoint_site(points: list[list[float]]) -> dict:
    """The point halfway along the polyline, with the bearing of the piece it lies on."""
    xy = [to_xy(*p) for p in points]
    half, run = sum(math.dist(a, b) for a, b in zip(xy, xy[1:])) / 2, 0.0
    for (a, b), (pa, pb) in zip(zip(xy, xy[1:]), zip(points, points[1:])):
        d = math.dist(a, b)
        if run + d >= half:
            t = (half - run) / d
            bearing = math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360
            return {"lat": pa[0] + t * (pb[0] - pa[0]), "lon": pa[1] + t * (pb[1] - pa[1]), "bearing_deg": bearing}
        run += d
    raise ValueError("empty polyline")


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=100030)
    ap.add_argument("--url", default="http://127.0.0.1:9017/mcp/")
    args = ap.parse_args()
    network = load_network()
    world = make_world(network, args.seed, Config())
    flight, segs = Flight(world), world.segs
    frames_dir = OUT / "frames"
    # A stopped run must not leave an old run.json pointing at removed or mixed frames.
    (OUT / "run.json").unlink(missing_ok=True)
    shutil.rmtree(frames_dir, ignore_errors=True)  # frames of an earlier run (maybe another seed) would mix in
    frames_dir.mkdir(parents=True)
    predict, detector_info = gate_score.predictor(gate_score.GATE2)

    async with Client(args.url) as c:
        sim = gate_capture.Sim(c)  # waits out link drops; stops if the page restarted (cars lost)
        await sim.start()
        call = sim.call
        await call("remove_object")

        rng = random.Random(f"demo-{args.seed}")
        placed = []
        for s in sorted(k for k, v in world.truth.items() if v):
            site = midpoint_site(segs[s]["points"])
            for k, v in enumerate(gate_capture.vehicles_for(site, [MODEL] * 3, rng, M_LON)):
                r = await call("place_object", id=f"{s}-{k}", model=f"/assets/{MODEL}.glb", lat=v["lat"],
                               lon=v["lon"], length_m=v["length_m"], heading_deg=v["heading_deg"])
                if r["status"] != "completed":
                    raise SystemExit(f"place_object failed: {r}")
                placed.append({**v, "segment": s, "id": f"{s}-{k}"})

        prior = {r.segment: round(flight.p_blocked(r.segment), 4) for r in world.records}
        steps, track = [], [list(world.xy[network["start"]])]
        while (s := next_look(flight)) is not None:
            values = {k: round(v, 3) for k, v in world.risk.values_for(flight.w).items()}
            _, far = flight.cost_m(s)
            points = segs[s]["points"] if far == segs[s]["v"] else segs[s]["points"][::-1]  # points run u to v
            centreline = [to_xy(*p) for p in points]
            frames, on_road = [], []
            for i, (lat, lon) in enumerate(along(points, FRAME_STEP_M)):
                for _attempt in range(3):
                    r = await call("goto", lat=lat, lon=lon, altitude_m=ALTITUDE_M, timeout_s=240)
                    if r["status"] == "completed":
                        break
                else:
                    raise SystemExit(f"goto failed: {r}")
                await asyncio.sleep(1.0)  # settle
                image, meta = (await sim.call_raw("capture_frame", width=1280, height=720)).content
                m = json.loads(meta.text)
                name = f"step{len(steps):02d}_{s}_{flight.looks.get(s, 0)}_{i:02d}.jpg"
                (frames_dir / name).write_bytes(base64.b64decode(image.data))
                g = m["geo"]
                boxes = []
                for b in predict(frames_dir / name):
                    if b["name"] not in gate_score.VEHICLE or b["conf"] < gate_score.CONF_GATE:
                        continue
                    east, south = box_ground(b, m)
                    lat_b, lon_b = offset(g["lat"], g["lon"], east, -south)
                    d = line_dist(to_xy(lat_b, lon_b), centreline)
                    boxes.append({**b, "lat": round(lat_b, 7), "lon": round(lon_b, 7), "dist_m": round(d, 2),
                                  "on_carriageway": d <= HALF_WIDTH_M})
                on_road += [b for b in boxes if b["on_carriageway"]]
                frames.append({"file": name, "geo": g, "ground_m_per_px": m["ground_m_per_px"], "boxes": boxes})
                track.append([round(v, 2) for v in to_xy(lat, lon)])
            report = flight.look(s, bool(on_road))
            steps.append({"segment": s, "names": segs[s]["names"], "value_before_s": values, "report_blocked": report,
                          "truly_blocked": world.truth.get(s, False), "frames": frames,
                          "p_blocked_after": {r.segment: round(flight.p_blocked(r.segment), 4) for r in world.records}})
            print(f"look {s}: {len(frames)} frames, {len(on_road)} boxes on the carriageway -> "
                  f"{'blocked' if report else 'open'}; P(blocked) = {steps[-1]['p_blocked_after'][s]}", flush=True)

    result, route, catalog_route = flight.result(), flight.route(), Flight(world).route()
    run = {"seed": args.seed, "link_drops": sim.link_drops, "detector": detector_info, "altitude_m": ALTITUDE_M, "frame_step_m": FRAME_STEP_M,
           "half_width_m": HALF_WIDTH_M, "truth": world.truth, "prior_p_blocked": prior, "vehicles": placed,
           "steps": steps, "track_xy": track, "route": list(route), "catalog_route": list(catalog_route),
           "result": result, "catalog_only": Flight(world).result()}
    (OUT / "run.json").write_text(json.dumps(run, indent=1) + "\n")
    print(f"route {' '.join(route)}; loss {result['loss']:.1f} s (catalog-only "
          f"{run['catalog_only']['loss']:.1f} s, route {' '.join(catalog_route)})")


if __name__ == "__main__":
    asyncio.run(main())
