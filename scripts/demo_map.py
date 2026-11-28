#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Show the week-4 demo run in map-pane, one screenshot per step.

Reads results/w4-demo/run.json (scripts/demo_run.py). For the prior and after each look it
writes GeoJSON (segments with P(blocked), the drone track so far, the route the decision would
take now, replayed from the recorded reports) and sends it to a running map-pane map with `map-command`, then saves a PNG.
Needs a map-pane bridge with one open map page.

Usage: scripts/demo_map.py [--map-command ../map-pane/mappane/bin/map-command]
Writes results/w4-demo/map/step_<k>.{geojson,png}.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from map_keeper.catalog import load_network  # noqa: E402
from map_keeper.evaluate import Config, Flight, make_world, tour  # noqa: E402

RUN = ROOT / "results" / "w4-demo" / "run.json"
OUT = ROOT / "results" / "w4-demo" / "map"
CENTRE = (48.8545, 2.3462, 16)  # lat, lon, zoom: the network

SEGMENTS = {
    "type": "class-breaks", "field": "p_blocked", "legendOptions": {"title": "P(blocked)"},
    "classBreakInfos": [
        {"minValue": -1, "maxValue": -0.5, "label": "known open",
         "symbol": {"type": "simple-line", "color": [200, 200, 200, 0.9], "width": 2}},
        {"minValue": 0, "maxValue": 0.05, "label": "< 0.05",
         "symbol": {"type": "simple-line", "color": "#1a9850", "width": 4}},
        {"minValue": 0.05, "maxValue": 0.2, "label": "0.05 - 0.2",
         "symbol": {"type": "simple-line", "color": "#fee08b", "width": 4}},
        {"minValue": 0.2, "maxValue": 0.5, "label": "0.2 - 0.5",
         "symbol": {"type": "simple-line", "color": "#fc8d59", "width": 5}},
        {"minValue": 0.5, "maxValue": 1.01, "label": ">= 0.5",
         "symbol": {"type": "simple-line", "color": "#d73027", "width": 6}},
    ],
}
ROUTE = {"type": "simple", "label": "Chosen route",
         "symbol": {"type": "simple-line", "color": [0, 112, 255, 0.85], "width": 10}}
TRACK = {"type": "simple", "label": "Drone track",
         "symbol": {"type": "simple-line", "color": "#ffffff", "width": 2, "style": "dash"}}
BOXES = {"type": "simple", "label": "Vehicle boxes on the carriageway",
         "symbol": {"type": "simple-marker", "color": "#ff00ff", "size": 7, "outline": {"color": "#ffffff", "width": 1}}}


WAIT_DRAWN = ("await view.when(); await new Promise(r => setTimeout(r, 500)); "
              "while (view.updating) await new Promise(r => setTimeout(r, 200)); return true")


def line(points: list[list[float]]) -> dict:
    return {"type": "LineString", "coordinates": [[lon, lat] for lat, lon in points]}


def collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--map-command", default=str(ROOT.parent / "map-pane" / "mappane" / "bin" / "map-command"))
    args = ap.parse_args()
    run = json.loads(RUN.read_text())
    network = load_network()
    segs = {e["id"]: e for e in network["edges"]}
    OUT.mkdir(parents=True, exist_ok=True)

    def cmd(*a: str) -> None:
        r = subprocess.run([args.map_command, *a], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"map-command {a[0]} failed: {r.stderr or r.stdout}")

    # Replay the recorded reports: the route the decision takes before any look and after each one.
    world = make_world(network, run["seed"], Config(), tour(network)[1])
    flight, routes = Flight(world), []
    for step in [None, *run["steps"]]:
        if step:
            flight.look(step["segment"], step["report_blocked"])
        routes.append(world.risk.belief.scenario.routes[int(np.argmin(world.risk.losses @ flight.w))])
    assert list(routes[0]) == run["catalog_route"] and list(routes[-1]) == run["route"]

    states = [run["prior_p_blocked"]] + [s["p_blocked_after"] for s in run["steps"]]
    for k, p in enumerate(states):
        seg_features = [{"type": "Feature", "geometry": line(e["points"]),
                         "properties": {"segment": e["id"], "p_blocked": p.get(e["id"], -1.0)}}
                        for e in network["edges"]]
        route = routes[k]
        frames = [f for s in run["steps"][:k] for f in s["frames"]]
        track = [[f["geo"]["lat"], f["geo"]["lon"]] for f in frames]
        boxes = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [b["lon"], b["lat"]]},
                  "properties": {"conf": b["conf"]}}
                 for f in (run["steps"][k - 1]["frames"] if k else []) for b in f["boxes"] if b["on_carriageway"]]
        files = {}
        for name, fc in (("segments", collection(seg_features)),
                         ("route", collection([{"type": "Feature", "properties": {"segment": s},
                                                "geometry": line(segs[s]["points"])} for s in route])),
                         ("track", collection([{"type": "Feature", "properties": {}, "geometry": line(track)}] if len(track) > 1 else [])),
                         ("boxes", collection(boxes))):
            files[name] = OUT / f"step_{k}_{name}.geojson"
            files[name].write_text(json.dumps(fc))
        cmd("clear")
        cmd("basemap", "satellite")
        cmd("graphics", str(files["route"]), "--title", "Chosen route", "--renderer", json.dumps(ROUTE))
        cmd("graphics", str(files["segments"]), "--title", "Segments", "--renderer", json.dumps(SEGMENTS))
        if len(track) > 1:
            cmd("graphics", str(files["track"]), "--title", "Drone track", "--renderer", json.dumps(TRACK))
        if boxes:
            cmd("graphics", str(files["boxes"]), "--title", "Vehicle boxes", "--renderer", json.dumps(BOXES))
        cmd("go_to", "coordinate", *map(str, CENTRE))
        # Wait until the basemap and every layer have drawn: screenshot does not wait for tiles.
        cmd("js", WAIT_DRAWN, "--read-only")
        cmd("screenshot", str(OUT / f"step_{k}.png"))
        print(f"step {k}: {OUT / f'step_{k}.png'}")


if __name__ == "__main__":
    main()
