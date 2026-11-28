#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["fastmcp"]
# ///
"""Capture the week-1 gate frames (protocol: docs/GATE_W1.md).

Needs a running drone-sim with one browser tab on the Ile de la Cite scene.
Protocols: docs/GATE_W1.md (phases A, B) and docs/GATE2_W1.md (phases C, D).
Usage: scripts/gate_capture.py A            selection phase (A or C): all models
       scripts/gate_capture.py B --model car-concept   gate phase (B or D): one model
Writes results/w1-gate/frames/*.jpg and results/w1-gate/manifest_<phase>.json.
"""
import argparse
import asyncio
import base64
import json
import math
import random
import sys
import time
from pathlib import Path

from fastmcp import Client
from fastmcp.exceptions import ToolError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.geo import M_LAT  # noqa: E402

OUT = ROOT / "results" / "w1-gate"
ALTITUDES = (30, 45, 60, 90)
MODELS = {"kenney-truck-red": 5.0, "kenney-truck-yellow": 5.0, "milk-truck": 6.0, "car-concept": 4.5}
PHASES = {"A": (1101, 12), "B": (1102, 20), "C": (1103, 12), "D": (1104, 20)}  # seed, sites
SELECTION = ("A", "C")  # all models; the other phases take --model
EDGE_M, APART_M = 80.0, 40.0


def m_per_deg_lon(bounds: dict) -> float:
    return M_LAT * math.cos(math.radians((bounds["min_lat"] + bounds["max_lat"]) / 2))


def sample_sites(roads: dict, bounds: dict, seed: int, n: int, avoid: list[dict]) -> list[dict]:
    """Seeded points on OSM ways, in proportion to way length, with the local bearing."""
    m_lon = m_per_deg_lon(bounds)
    pieces = []  # (length_m, a, b, bearing_deg) for every straight piece of every way, in file order
    for way in roads["elements"]:
        if way["type"] != "way":
            continue
        for a, b in zip(way["geometry"], way["geometry"][1:]):
            east, north = (b["lon"] - a["lon"]) * m_lon, (b["lat"] - a["lat"]) * M_LAT
            length = math.hypot(east, north)
            if length > 0:
                pieces.append((length, a, b, math.degrees(math.atan2(east, north)) % 360))
    rng = random.Random(seed)
    weights = [p[0] for p in pieces]
    sites: list[dict] = []
    for _ in range(100_000):
        if len(sites) == n:
            return sites
        _, a, b, bearing = rng.choices(pieces, weights)[0]
        t = rng.random()
        lat, lon = a["lat"] + t * (b["lat"] - a["lat"]), a["lon"] + t * (b["lon"] - a["lon"])
        inside = (
            (lon - bounds["min_lon"]) * m_lon > EDGE_M and (bounds["max_lon"] - lon) * m_lon > EDGE_M
            and (lat - bounds["min_lat"]) * M_LAT > EDGE_M and (bounds["max_lat"] - lat) * M_LAT > EDGE_M
        )
        clear = all(
            math.hypot((lon - s["lon"]) * m_lon, (lat - s["lat"]) * M_LAT) >= APART_M for s in sites + avoid
        )
        if inside and clear:
            sites.append({"lat": lat, "lon": lon, "bearing_deg": bearing})
    raise SystemExit("could not place the sites")


def vehicles_for(site: dict, models: list[str], rng: random.Random, m_lon: float) -> list[dict]:
    b = math.radians(site["bearing_deg"])
    out = []
    for along, model in zip((-12.0, 0.0, 12.0), models):
        along += rng.uniform(-1, 1)
        side = rng.uniform(-2, 2)
        east = along * math.sin(b) + side * math.cos(b)
        north = along * math.cos(b) - side * math.sin(b)
        out.append({
            "model": model, "length_m": MODELS[model],
            "lat": site["lat"] + north / M_LAT, "lon": site["lon"] + east / m_lon,
            "heading_deg": (site["bearing_deg"] + rng.choice((0, 180)) + rng.uniform(-5, 5)) % 360,
        })
    return out


def tour(sites: list[dict]) -> list[dict]:
    """Nearest-neighbour order, to keep the flight short."""
    left, order = sites[1:], [sites[0]]
    while left:
        last = order[-1]
        nxt = min(left, key=lambda s: (s["lat"] - last["lat"]) ** 2 + (s["lon"] - last["lon"]) ** 2)
        left.remove(nxt)
        order.append(nxt)
    return order


PAGE_LAG_S = 5.0  # largest lag of the page clock behind the wall clock on one page


class Sim:
    """A drone-sim MCP client that waits out browser link drops.

    The browser reconnects by itself and keeps its scene, and every call made through
    `call_raw` must be safe to repeat (goto, capture, place with the same id, remove).
    Every call must also land on the same page: a reloaded page has lost its objects.
    The page clock is performance.now() (seconds since the page loaded), so on one page it
    keeps pace with the wall clock. A reload restarts it near 0: the reading then lags the
    expected value by at least the old page's age at the last reading.
    """

    def __init__(self, client: Client):
        self.c = client
        self.link_drops = 0
        self.last: tuple[float, float] | None = None  # (page clock, time.monotonic()) at the last reading

    async def wait_connected(self) -> float:
        """Wait for a drone; return its page clock (seconds since the page loaded)."""
        for _ in range(90):
            state = (await self.c.call_tool("get_state", {})).data
            if state["connected"] and state["telemetry"]:
                return state["telemetry"]["t"]
            await asyncio.sleep(1)
        raise SystemExit("no drone connected")

    async def start(self) -> None:
        self.check_same_page(await self.wait_connected())

    def check_same_page(self, t: float) -> None:
        wall = time.monotonic()
        if self.last is not None:
            expected = self.last[0] + wall - self.last[1]
            # shortcut: misses a reload within PAGE_LAG_S of a page's first load; a page id in
            # drone-sim's telemetry would close it. The lag allows for cached telemetry.
            if t < expected - PAGE_LAG_S:
                raise SystemExit(
                    f"the simulator page restarted (page clock {t:.1f} s, expected about {expected:.1f} s); "
                    "placed objects are lost, so this run is invalid"
                )
        self.last = (t, wall)

    async def call_raw(self, tool: str, **kw):
        """Call a tool; when the browser link drops, wait for it and repeat the call."""
        for _ in range(5):
            try:
                result = await self.c.call_tool(tool, kw)
            except ToolError as exc:
                if "no drone connected" not in str(exc) and "disconnected" not in str(exc):
                    raise
            else:
                if not (isinstance(result.data, dict) and result.data.get("status") == "disconnected"):
                    self.check_same_page(await self.wait_connected())  # the call may have landed on a new page
                    return result
            self.link_drops += 1
            print(f"link dropped during {tool}; waiting", flush=True)
            await asyncio.sleep(1)
            self.check_same_page(await self.wait_connected())
        raise SystemExit(f"{tool}: the browser link kept dropping")

    async def call(self, tool: str, **kw) -> dict:
        return (await self.call_raw(tool, **kw)).data


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=PHASES)
    ap.add_argument("--model", choices=MODELS, help="gate phases: the model selected in the phase before")
    ap.add_argument("--url", default="http://127.0.0.1:9017/mcp/")
    args = ap.parse_args()
    if (args.phase in SELECTION) == bool(args.model):
        ap.error("--model is required for phases B and D, and not allowed for phases A and C")

    manifest_path = OUT / f"manifest_{args.phase}.json"
    if manifest_path.exists():
        # frames are overwritten as the run goes; a stopped re-run would leave new frames
        # next to an old manifest whose drone positions no longer match them
        ap.error(f"{manifest_path} exists; move it away to capture phase {args.phase} again")
    roads = json.loads((ROOT / "data" / "osm_roads.json").read_text())
    frames = OUT / "frames"
    frames.mkdir(parents=True, exist_ok=True)

    async with Client(args.url) as c:
        sim = Sim(c)
        await sim.start()
        call, call_raw = sim.call, sim.call_raw
        bounds = (await call("get_extent"))["geographic"]
        m_lon = m_per_deg_lon(bounds)

        # each phase avoids the sites of all phases before it, in order A, B, C, D;
        # the loop stops at the requested phase, so `sites` is that phase's sites
        earlier: list[dict] = []
        for name, (seed, n) in PHASES.items():
            sites = sample_sites(roads, bounds, seed, n, avoid=earlier)
            if name == args.phase:
                break
            earlier += sites
        seed = PHASES[args.phase][0]
        rng = random.Random(seed)
        if args.phase in SELECTION:
            pool = [m for m in MODELS for _ in range(len(sites) * 3 // len(MODELS))]
            rng.shuffle(pool)
        else:
            pool = [args.model] * (len(sites) * 3)
        for i, site in enumerate(sites):
            site["id"] = f"{args.phase}{i:02d}"
            site["vehicles"] = vehicles_for(site, pool[i * 3:i * 3 + 3], rng, m_lon)

        async def fly(site: dict, alt: float) -> None:
            for _attempt in range(3):
                r = await call("goto", lat=site["lat"], lon=site["lon"], altitude_m=alt, timeout_s=240)
                if r["status"] == "completed":
                    await asyncio.sleep(1.0)  # settle
                    return
            raise SystemExit(f"goto failed at {site['id']}: {r}")

        async def shot(site: dict, alt: int, kind: str, objects: list[dict]) -> dict:
            image, meta = (await call_raw("capture_frame", width=1280, height=720)).content
            name = f"{site['id']}_{alt:02d}m_{kind}.jpg"
            (frames / name).write_bytes(base64.b64decode(image.data))
            m = json.loads(meta.text)
            return {
                "file": name, "site": site["id"], "kind": kind, "altitude_nominal_m": alt,
                "altitude_agl_m": m["altitude_agl"], "ground_m_per_px": m["ground_m_per_px"],
                "width": m["width"], "height": m["height"], "pos": m["pos"], "objects": objects,
            }

        await call("remove_object")
        records = []
        for site in tour(sites):
            for alt in ALTITUDES:
                await fly(site, alt)
                records.append(await shot(site, alt, "empty", []))
            objects = []
            for k, v in enumerate(site["vehicles"]):
                r = await call(
                    "place_object", id=f"{site['id']}-{k}", model=f"/assets/{v['model']}.glb",
                    lat=v["lat"], lon=v["lon"], length_m=v["length_m"], heading_deg=v["heading_deg"],
                )
                if r["status"] != "completed":
                    raise SystemExit(f"place_object failed: {r}")
                objects.append({**v, "id": r["object"]["id"], "x": r["object"]["x"], "z": r["object"]["z"]})
            for alt in reversed(ALTITUDES):
                await fly(site, alt)
                records.append(await shot(site, alt, "vehicles", objects))
            await call("remove_object")
            print(site["id"], "done", flush=True)

    manifest = {
        "phase": args.phase, "seed": seed, "model": args.model,
        "altitudes_m": ALTITUDES, "link_drops": sim.link_drops, "sites": sites, "frames": records,
    }
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"{len(records)} frames, {sum(len(s['vehicles']) for s in sites)} vehicles")


if __name__ == "__main__":
    asyncio.run(main())
