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
import hashlib
import importlib.util
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastmcp import Client  # noqa: E402

from map_keeper.catalog import load_network  # noqa: E402
from map_keeper.evaluate import Config, Flight, make_world, next_look, tour  # noqa: E402

OUT = ROOT / "results" / "w4-demo"
ALTITUDE_M = 45
FRAME_STEP_M = 40.0  # a 45 m nadir frame covers 92 m x 52 m of ground
HALF_WIDTH_M = 4.0  # registered carriageway rule
MODEL = "car-concept"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


capture, score, network_mod, fp = load("gate_capture"), load("gate_score"), load("build_network"), load("fp_carriageway")
to_xy = network_mod.to_xy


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


def dist_to_polyline(p: tuple[float, float], points: list[list[float]]) -> float:
    xy = [to_xy(*q) for q in points]
    return min(fp.seg_dist(p, a, b) for a, b in zip(xy, xy[1:]))


def detector():
    import torch
    import ultralytics

    weights, imgsz, sha = score.GATE2
    path = ROOT / weights
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise SystemExit(f"{path} is not the gate-2 weights file")
    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    model = ultralytics.YOLO(path)

    def run(image: Path) -> list[dict]:
        r = model.predict(str(image), imgsz=imgsz, conf=score.CONF_GATE, device=device, verbose=False)[0]
        boxes = r.obb if r.obb is not None else r.boxes
        return [{"name": r.names[int(c)], "conf": round(float(p), 4), "xyxy": [round(float(v), 1) for v in b]}
                for b, p, c in zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist())
                if r.names[int(c)] in score.VEHICLE]

    return run, {"weights": weights, "imgsz": imgsz, "device": device, "ultralytics": ultralytics.__version__}


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=100030)
    ap.add_argument("--url", default="http://127.0.0.1:9017/mcp/")
    args = ap.parse_args()
    network = load_network()
    _, budget_m = tour(network)
    world = make_world(network, args.seed, Config(), budget_m)
    flight = Flight(world)
    segs = {e["id"]: e for e in network["edges"]}
    frames_dir = OUT / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    detect, detector_info = detector()

    async with Client(args.url) as c:
        async def call(tool: str, **kw) -> dict:
            return (await c.call_tool(tool, kw)).data

        for _ in range(90):
            state = await call("get_state")
            if state["connected"] and state["telemetry"]:
                break
            await asyncio.sleep(1)
        else:
            raise SystemExit("no drone connected")
        m_lon = capture.m_per_deg_lon((await call("get_extent"))["geographic"])
        await call("remove_object")

        rng = random.Random(f"demo-{args.seed}")
        placed = []
        for s in sorted(k for k, v in world.truth.items() if v):
            for k, v in enumerate(capture.vehicles_for(midpoint_site(segs[s]["points"]), [MODEL] * 3, rng, m_lon)):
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
            points = segs[s]["points"] if far == segs[s]["v"] else segs[s]["points"][::-1]
            frames, on_road = [], []
            for i, (lat, lon) in enumerate(along(points, FRAME_STEP_M)):
                for _attempt in range(3):
                    r = await call("goto", lat=lat, lon=lon, altitude_m=ALTITUDE_M, timeout_s=240)
                    if r["status"] == "completed":
                        break
                else:
                    raise SystemExit(f"goto failed: {r}")
                await asyncio.sleep(1.0)  # settle
                image, meta = (await c.call_tool("capture_frame", {"width": 1280, "height": 720})).content
                m = json.loads(meta.text)
                name = f"step{len(steps):02d}_{s}_{flight.looks.get(s, 0)}_{i:02d}.jpg"
                (frames_dir / name).write_bytes(base64.b64decode(image.data))
                mpp, g = m["ground_m_per_px"], m["geo"]
                boxes = []
                for b in detect(frames_dir / name):
                    u, v = (b["xyxy"][0] + b["xyxy"][2]) / 2, (b["xyxy"][1] + b["xyxy"][3]) / 2
                    east, north = (u - m["width"] / 2) * mpp, -(v - m["height"] / 2) * mpp
                    lat_b, lon_b = g["lat"] + north / capture.M_LAT, g["lon"] + east / m_lon
                    d = dist_to_polyline(to_xy(lat_b, lon_b), segs[s]["points"])
                    boxes.append({**b, "lat": round(lat_b, 7), "lon": round(lon_b, 7), "dist_m": round(d, 2),
                                  "on_carriageway": d <= HALF_WIDTH_M})
                on_road += [b for b in boxes if b["on_carriageway"]]
                frames.append({"file": name, "geo": g, "ground_m_per_px": mpp, "boxes": boxes})
                track.append([round(v, 2) for v in to_xy(lat, lon)])
            report = flight.look(s, bool(on_road))
            steps.append({"segment": s, "names": segs[s]["names"], "value_before_s": values, "report_blocked": report,
                          "truly_blocked": world.truth.get(s, False), "frames": frames,
                          "p_blocked_after": {r.segment: round(flight.p_blocked(r.segment), 4) for r in world.records}})
            print(f"look {s}: {len(frames)} frames, {len(on_road)} boxes on the carriageway -> "
                  f"{'blocked' if report else 'open'}; P(blocked) = {steps[-1]['p_blocked_after'][s]}", flush=True)

    result = flight.result()
    import numpy as np  # noqa: E402  (after the flight, for the chosen route only)
    route = world.risk.belief.scenario.routes[int(np.argmin(world.risk.losses @ flight.w))]
    catalog_route = world.risk.belief.scenario.routes[int(np.argmin(world.risk.losses @ world.prior))]
    run = {"seed": args.seed, "detector": detector_info, "altitude_m": ALTITUDE_M, "frame_step_m": FRAME_STEP_M,
           "half_width_m": HALF_WIDTH_M, "truth": world.truth, "prior_p_blocked": prior, "vehicles": placed,
           "steps": steps, "track_xy": track, "route": list(route), "catalog_route": list(catalog_route),
           "result": result, "catalog_only": Flight(world).result()}
    (OUT / "run.json").write_text(json.dumps(run, indent=1) + "\n")
    print(f"route {' '.join(route)}; loss {result['loss']:.1f} s (catalog-only "
          f"{run['catalog_only']['loss']:.1f} s, route {' '.join(catalog_route)})")


if __name__ == "__main__":
    asyncio.run(main())
