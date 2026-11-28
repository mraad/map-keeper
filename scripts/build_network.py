#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["rasterio", "pillow"]
# ///
"""Reduce the OSM streets of the scene to a network that exact inference can hold.

inquisitive-map's Belief allows at most 24 nodes, 40 edges and 256 simple routes.
Steps: keep primary, secondary and tertiary ways, merge intersections closer than MERGE_M
(single linkage), keep one edge per node pair (the shorter), join edges through
nodes that touch exactly two edges, keep the largest connected part.
Streets are treated as two-way: Belief has no direction.

Usage: scripts/build_network.py            writes data/network.json and docs/images/network.jpg
       scripts/build_network.py --check    compares the build with data/network.json
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROADS = ROOT / "data" / "osm_roads.json"
OUT = ROOT / "data" / "network.json"
FIGURE = ROOT / "docs" / "images" / "network.jpg"
ORTHO = ROOT / "data" / "cite_ortho.tif"
BOUNDS = {"min_lon": 2.3385, "min_lat": 48.8505, "max_lon": 2.354, "max_lat": 48.859}
KEEP = {"primary", "secondary", "tertiary"}
MERGE_M = 20.0
# The two ends of the decision: every A-B route crosses the island.
ENDS = {"A": ("Place Saint-Michel", 48.8533, 2.3437), "B": ("Hotel de Ville", 48.8564, 2.3522)}
M_LAT = 111_320.0
M_LON = M_LAT * math.cos(math.radians((BOUNDS["min_lat"] + BOUNDS["max_lat"]) / 2))


def to_xy(lat: float, lon: float) -> tuple[float, float]:
    """Metres east and north of the scene's south-west corner."""
    return (lon - BOUNDS["min_lon"]) * M_LON, (lat - BOUNDS["min_lat"]) * M_LAT


def polyline_m(points: list[list[float]]) -> float:
    xy = [to_xy(lat, lon) for lat, lon in points]
    return sum(math.dist(a, b) for a, b in zip(xy, xy[1:]))


def build(roads: dict) -> dict:
    ways = [w for w in roads["elements"] if w["type"] == "way" and w["tags"].get("highway") in KEEP]
    count: dict[int, int] = {}
    for w in ways:
        for n in w["nodes"]:
            count[n] = count.get(n, 0) + 1
    joints = {n for n, c in count.items() if c >= 2} | {w["nodes"][i] for w in ways for i in (0, -1)}
    where = {n: (g["lat"], g["lon"]) for w in ways for n, g in zip(w["nodes"], w["geometry"])}

    # Single-linkage merge of joints within MERGE_M: independent of the input order.
    parent = {n: n for n in joints}

    def root(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    ordered = sorted(joints)
    xy = {n: to_xy(*where[n]) for n in ordered}
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            if math.dist(xy[a], xy[b]) < MERGE_M:
                parent[max(root(a), root(b))] = min(root(a), root(b))
    cluster = {n: root(n) for n in ordered}

    # Pieces of ways between joints; one edge per cluster pair, the shorter.
    edges: dict[frozenset, dict] = {}
    for w in ways:
        start = 0
        for i in range(1, len(w["nodes"])):
            if w["nodes"][i] not in joints:
                continue
            a, b = cluster[w["nodes"][start]], cluster[w["nodes"][i]]
            points = [[g["lat"], g["lon"]] for g in w["geometry"][start:i + 1]]
            start = i
            if a == b:
                continue
            piece = {"ends": (a, b), "points": points, "length_m": polyline_m(points),
                     "names": [w["tags"]["name"]] if "name" in w["tags"] else []}
            key = frozenset((a, b))
            if key not in edges or piece["length_m"] < edges[key]["length_m"]:
                edges[key] = piece

    # Cluster centre = mean of its joints.
    members: dict[int, list[int]] = {}
    for n, c in cluster.items():
        members.setdefault(c, []).append(n)
    centre = {c: (sum(where[n][0] for n in ns) / len(ns), sum(where[n][1] for n in ns) / len(ns))
              for c, ns in members.items()}
    ends = {k: min(centre, key=lambda c: math.dist(to_xy(*centre[c]), to_xy(lat, lon)))
            for k, (_, lat, lon) in ENDS.items()}

    # Drop dead ends and join edges through nodes of degree 2 (never at A or B); a join
    # that would duplicate an existing pair is skipped, so the graph stays simple.
    def incident(node: int) -> list[frozenset]:
        return [k for k in edges if node in k]

    changed = True
    while changed:
        changed = False
        for node in sorted({c for k in edges for c in k} - set(ends.values())):
            pair = incident(node)
            if len(pair) == 1:  # dead end: no simple A-B route uses it
                del edges[pair[0]]
                changed = True
                break
            if len(pair) != 2:
                continue
            e1, e2 = (edges[k] for k in pair)
            a = e1["ends"][0] if e1["ends"][1] == node else e1["ends"][1]
            b = e2["ends"][0] if e2["ends"][1] == node else e2["ends"][1]
            if a == b or frozenset((a, b)) in edges:
                continue
            p1 = e1["points"] if e1["ends"][1] == node else e1["points"][::-1]
            p2 = e2["points"] if e2["ends"][0] == node else e2["points"][::-1]
            del edges[pair[0]], edges[pair[1]]
            edges[frozenset((a, b))] = {"ends": (a, b), "points": p1 + p2[1:],
                                        "length_m": e1["length_m"] + e2["length_m"],
                                        "names": sorted(set(e1["names"] + e2["names"]))}
            changed = True
            break

    # Largest connected part; it must hold A and B.
    adjacency: dict[int, set[int]] = {}
    for k in edges:
        a, b = tuple(k)
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    parts, seen = [], set()
    for start in sorted(adjacency):
        if start in seen:
            continue
        part, stack = set(), [start]
        while stack:
            n = stack.pop()
            if n not in part:
                part.add(n)
                stack.extend(adjacency[n] - part)
        seen |= part
        parts.append(part)
    main = max(parts, key=len)
    if not set(ends.values()) <= main:
        raise ValueError("A and B are not in the largest connected part")

    # Stable ids: nodes west to east, edges by their node ids.
    nodes = sorted(main, key=lambda c: (to_xy(*centre[c])[0], to_xy(*centre[c])[1]))
    nid = {c: f"n{i:02d}" for i, c in enumerate(nodes)}
    for k, c in ends.items():
        nid[c] = k
    kept = sorted((tuple(sorted((nid[e["ends"][0]], nid[e["ends"][1]]))), e) for k, e in edges.items() if k <= main)
    return {
        "source": "data/osm_roads.json", "keep": sorted(KEEP), "merge_m": MERGE_M,
        "start": "A", "goal": "B", "ends": {k: v[0] for k, v in ENDS.items()},
        "nodes": {nid[c]: {"x": round(to_xy(*centre[c])[0], 2), "y": round(to_xy(*centre[c])[1], 2),
                           "lat": round(centre[c][0], 7), "lon": round(centre[c][1], 7)} for c in nodes},
        "edges": [{"id": f"s{i:02d}", "u": u, "v": v, "length_m": round(e["length_m"], 2),
                   "names": e["names"], "points": e["points"]} for i, ((u, v), e) in enumerate(kept)],
    }


def draw(network: dict) -> None:
    """The network on the ortho; needs data/cite_ortho.tif (build it with scripts/build_scene.py)."""
    import rasterio
    from PIL import Image, ImageDraw
    from rasterio.enums import Resampling

    width = 1200
    with rasterio.open(ORTHO) as src:
        height = round(src.height * width / src.width)
        rgb = src.read((1, 2, 3), out_shape=(3, height, width), resampling=Resampling.average)
        left, bottom, right, top = src.bounds
    image = Image.fromarray(rgb.transpose(1, 2, 0)).convert("RGB")
    pen = ImageDraw.Draw(image)

    def px(lat: float, lon: float) -> tuple[float, float]:
        return (lon - left) / (right - left) * width, (top - lat) / (top - bottom) * height

    for e in network["edges"]:
        line = [px(lat, lon) for lat, lon in e["points"]]
        pen.line(line, fill=(255, 140, 0), width=5)
        mid = line[len(line) // 2]
        pen.text((mid[0] + 4, mid[1] - 6), e["id"], fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
    for name, n in network["nodes"].items():
        x, y = px(n["lat"], n["lon"])
        big = name in ("A", "B")
        r = 9 if big else 5
        pen.ellipse((x - r, y - r, x + r, y + r), fill=(220, 30, 30) if big else (255, 255, 255), outline=(0, 0, 0))
        if big:
            pen.text((x + 10, y - 22), name, fill=(255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0), font_size=22)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    image.save(FIGURE, quality=85, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare the build with data/network.json")
    args = parser.parse_args()
    network = build(json.loads(ROADS.read_text()))
    text = json.dumps(network, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        same = OUT.read_text() == text
        print("same" if same else "DIFFERENT")
        sys.exit(0 if same else 1)
    OUT.write_text(text)
    print(f"{len(network['nodes'])} nodes, {len(network['edges'])} edges -> {OUT.relative_to(ROOT)}")
    draw(network)
    print(f"figure -> {FIGURE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
