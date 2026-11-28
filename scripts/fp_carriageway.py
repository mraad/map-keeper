#!/usr/bin/env python3
"""Count false vehicle boxes on the carriageway (protocol: docs/FP_CARRIAGEWAY.md).

Uses only saved files: gate-2 detections and manifests, and data/osm_roads.json. Stdlib only.
Usage: scripts/fp_carriageway.py
Writes results/w2-fp/summary.json.
"""
import importlib.util
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "results" / "w1-gate"
OUT = ROOT / "results" / "w2-fp" / "summary.json"
PHASES = ("C", "D")
ALTITUDE = 45
HALF_WIDTH_M = 4.0  # registered
SENSITIVITY_M = (3.0, 6.0)  # reported, not used
STEP_M = 0.5


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def affine_fit(pairs: list[tuple[float, float, float, float]]):
    """Least squares (lat, lon) -> (x, z): x = a + b*lon + c*lat, same for z. Normal equations, 3x3."""
    def solve(target: int) -> list[float]:
        rows = [(1.0, lon, lat) for lat, lon, _, _ in pairs]
        ys = [p[2 + target] for p in pairs]
        ata = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
        aty = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(3)]
        for col in range(3):  # Gauss-Jordan with partial pivoting
            piv = max(range(col, 3), key=lambda r: abs(ata[r][col]))
            ata[col], ata[piv], aty[col], aty[piv] = ata[piv], ata[col], aty[piv], aty[col]
            for r in range(3):
                if r != col:
                    f = ata[r][col] / ata[col][col]
                    ata[r] = [a - f * b for a, b in zip(ata[r], ata[col])]
                    aty[r] -= f * aty[col]
        return [aty[i] / ata[i][i] for i in range(3)]

    cx, cz = solve(0), solve(1)
    return lambda lat, lon: (cx[0] + cx[1] * lon + cx[2] * lat, cz[0] + cz[1] * lon + cz[2] * lat)


def seg_dist(p, a, b) -> float:
    ax, az, bx, bz = *a, *b
    dx, dz = bx - ax, bz - az
    t = 0.0 if dx == dz == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - az) * dz) / (dx * dx + dz * dz)))
    return math.hypot(p[0] - ax - t * dx, p[1] - az - t * dz)


def metres_inside(lines, cx: float, cz: float, hw: float, hh: float) -> float:
    """Polyline length inside the rectangle |x - cx| <= hw, |z - cz| <= hh, sampled every STEP_M."""
    total = 0.0
    for line in lines:
        for a, b in zip(line, line[1:]):
            n = max(1, round(math.dist(a, b) / STEP_M))
            for i in range(n):
                t = (i + 0.5) / n
                if abs(a[0] + t * (b[0] - a[0]) - cx) <= hw and abs(a[1] + t * (b[1] - a[1]) - cz) <= hh:
                    total += math.dist(a, b) / n
    return total


def poisson_ci(k: int, conf: float = 0.95) -> tuple[float, float]:
    """Exact (Garwood) interval for a Poisson mean, by bisection on the CDF."""
    def cdf(k_: int, mu: float) -> float:
        term = total = math.exp(-mu)
        for i in range(1, k_ + 1):
            term *= mu / i
            total += term
        return total

    def bisect(f, lo: float, hi: float) -> float:
        for _ in range(200):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
        return (lo + hi) / 2

    a = (1 - conf) / 2
    low = 0.0 if k == 0 else bisect(lambda mu: cdf(k - 1, mu) - (1 - a), 0.0, 10.0 * k + 10)
    high = bisect(lambda mu: cdf(k, mu) - a, 0.0, 10.0 * k + 10)
    return low, high


def main() -> None:
    score, network = load("gate_score"), load("build_network")
    roads = json.loads((ROOT / "data" / "osm_roads.json").read_text())
    ways = [w for w in roads["elements"] if w["type"] == "way" and w["tags"].get("highway") in network.KEEP]
    frames, pairs = [], []
    for phase in PHASES:
        manifest = json.loads((GATE / f"manifest_{phase}.json").read_text())
        boxes = json.loads((GATE / f"detections_{phase}.json").read_text())["frames"]
        for f in manifest["frames"]:
            pairs += [(o["lat"], o["lon"], o["x"], o["z"]) for o in f["objects"]]
            if f["kind"] == "empty" and f["altitude_nominal_m"] == ALTITUDE:
                frames.append((phase, f, [b for b in boxes[f["file"]]
                                          if b["name"] in score.VEHICLE and b["conf"] >= score.CONF_GATE]))
    to_xz = affine_fit(pairs)
    residual = max(math.dist(to_xz(lat, lon), (x, z)) for lat, lon, x, z in pairs)
    lines = [[to_xz(g["lat"], g["lon"]) for g in w["geometry"]] for w in ways]

    widths = (HALF_WIDTH_M, *SENSITIVITY_M)
    on = {w: 0 for w in widths}
    metres, n_boxes, per_frame = 0.0, 0, []
    for phase, f, bs in frames:
        mpp, cx, cz = f["ground_m_per_px"], f["pos"]["x"], f["pos"]["z"]
        hw, hh = f["width"] * mpp / 2, f["height"] * mpp / 2
        frame_m = metres_inside(lines, cx, cz, hw, hh)
        metres += frame_m
        counts = {}
        for w in widths:
            k = 0
            for b in bs:
                u, v = (b["xyxy"][0] + b["xyxy"][2]) / 2, (b["xyxy"][1] + b["xyxy"][3]) / 2
                p = (cx + (u - f["width"] / 2) * mpp, cz + (v - f["height"] / 2) * mpp)
                k += any(seg_dist(p, a, c) <= w for line in lines for a, c in zip(line, line[1:]))
            on[w] += k
            counts[w] = k
        n_boxes += len(bs)
        per_frame.append({"file": f["file"], "boxes": len(bs), "on_carriageway_4m": counts[HALF_WIDTH_M],
                          "street_m": round(frame_m, 1)})

    def rate(k: int) -> dict:
        lo, hi = poisson_ci(k)
        return {"boxes": k, "per_km": round(1000 * k / metres, 3),
                "per_km_ci95": [round(1000 * lo / metres, 3), round(1000 * hi / metres, 3)]}

    k = on[HALF_WIDTH_M]
    rho = (k if k else poisson_ci(0)[1]) / metres
    summary = {
        "protocol": "docs/FP_CARRIAGEWAY.md", "phases": list(PHASES), "altitude_m": ALTITUDE,
        "frames": len(frames), "vehicle_boxes": n_boxes, "street_m_in_view": round(metres, 1),
        "affine_max_residual_m": round(residual, 3),
        "registered": {"half_width_m": HALF_WIDTH_M, **rate(k), "rho_per_m": rho},
        "sensitivity": {f"{w}m": rate(on[w]) for w in SENSITIVITY_M},
        "per_frame": per_frame,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "per_frame"}, indent=1))


if __name__ == "__main__":
    main()
