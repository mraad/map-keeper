"""Scene geometry: a flat projection of the Ile de la Cite scene, polylines, box ground offsets."""
from __future__ import annotations

import math

# The scene (data/cite_ortho.tif), as drone-sim's get_extent reports it.
BOUNDS = {"min_lon": 2.3385, "min_lat": 48.8505, "max_lon": 2.354, "max_lat": 48.859}
M_LAT = 111_320.0
M_LON = M_LAT * math.cos(math.radians((BOUNDS["min_lat"] + BOUNDS["max_lat"]) / 2))


def to_xy(lat: float, lon: float) -> tuple[float, float]:
    """Metres east and north of the scene's south-west corner."""
    return (lon - BOUNDS["min_lon"]) * M_LON, (lat - BOUNDS["min_lat"]) * M_LAT


def offset(lat: float, lon: float, east_m: float, north_m: float) -> tuple[float, float]:
    """The point east_m and north_m away from (lat, lon)."""
    return lat + north_m / M_LAT, lon + east_m / M_LON


def polyline_m(points: list[list[float]]) -> float:
    """Length of a lat/lon polyline in metres."""
    xy = [to_xy(lat, lon) for lat, lon in points]
    return sum(math.dist(a, b) for a, b in zip(xy, xy[1:]))


def seg_dist(p, a, b) -> float:
    """Distance from point p to segment a-b, all in one planar frame."""
    ax, az, bx, bz = *a, *b
    dx, dz = bx - ax, bz - az
    t = 0.0 if dx == dz == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - az) * dz) / (dx * dx + dz * dz)))
    return math.hypot(p[0] - ax - t * dx, p[1] - az - t * dz)


def line_dist(p, line) -> float:
    """Distance from point p to a planar polyline."""
    return min(seg_dist(p, a, b) for a, b in zip(line, line[1:]))


def box_ground(box: dict, frame: dict) -> tuple[float, float]:
    """A detector box centre as metres (east, south) from the drone, for a north-up nadir frame
    (the gate's rule: u = W/2 + dx / mpp, v = H/2 + dz / mpp; image down is south)."""
    mpp = frame["ground_m_per_px"]
    u, v = (box["xyxy"][0] + box["xyxy"][2]) / 2, (box["xyxy"][1] + box["xyxy"][3]) / 2
    return (u - frame["width"] / 2) * mpp, (v - frame["height"] / 2) * mpp
