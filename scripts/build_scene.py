#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "rasterio"]
# ///
"""Build the map-keeper scene orthophoto: IGN BD ORTHO 20 cm over Ile de la Cite.

Writes data/cite_ortho.tif (EPSG:4326, JPEG-compressed GeoTIFF with overviews).
Source: IGN Geoplateforme WMS, layer HR.ORTHOIMAGERY.ORTHOPHOTOS (Licence Ouverte 2.0).
The scene is flat: drone-sim loads it with DRONE_SIM_BASEMAP only (no DEM).
The layer always serves IGN's newest photograph, so the downloaded pixels are pinned
by SHA-256: when IGN publishes a new photograph, the script stops instead of
silently building a different scene.
"""
import hashlib
import io
import math
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.windows import Window, bounds as window_bounds

# West, south, east, north: the island, both river arms and the quays.
BBOX = (2.3385, 48.8505, 2.3540, 48.8590)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from map_keeper.geo import BOUNDS  # noqa: E402

# the rest of the code projects with geo.BOUNDS: the scene and the projection must agree
assert BBOX == (BOUNDS["min_lon"], BOUNDS["min_lat"], BOUNDS["max_lon"], BOUNDS["max_lat"]), "update map_keeper/geo.py"
PIXEL_M = 0.2
WMS = "https://data.geopf.fr/wms-r/wms"
LAYER = "HR.ORTHOIMAGERY.ORTHOPHOTOS"
MAX_TILE = 4096  # the service limit is 5010 px per side
OUT = Path(__file__).resolve().parent.parent / "data" / "cite_ortho.tif"
PIXELS_SHA256 = "6763f08511287af28ac2d79b838c6728978aa177adb1d4e47867a66a4de9c71a"  # SHA-256 of the RGB mosaic bytes used for the week-1 gates


def size_px(bbox: tuple[float, float, float, float]) -> tuple[int, int]:
    west, south, east, north = bbox
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = m_per_deg_lat * math.cos(math.radians((south + north) / 2))
    return (
        round((east - west) * m_per_deg_lon / PIXEL_M),
        round((north - south) * m_per_deg_lat / PIXEL_M),
    )


def splits(total: int) -> list[tuple[int, int]]:
    """Pixel ranges [start, stop) no longer than MAX_TILE that cover [0, total)."""
    n = math.ceil(total / MAX_TILE)
    edges = [round(i * total / n) for i in range(n + 1)]
    return list(zip(edges[:-1], edges[1:]))


def fetch(west: float, south: float, east: float, north: float, w: int, h: int) -> np.ndarray:
    query = urllib.parse.urlencode({
        "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": LAYER, "STYLES": "",
        "CRS": "EPSG:4326", "BBOX": f"{south},{west},{north},{east}",  # WMS 1.3.0: lat, lon
        "WIDTH": w, "HEIGHT": h, "FORMAT": "image/png",
    })
    req = urllib.request.Request(f"{WMS}?{query}", headers={"User-Agent": "map-keeper-scene-builder"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        if not resp.headers.get_content_type().startswith("image/"):
            raise SystemExit(f"WMS error: {resp.read(500).decode(errors='replace')}")
        tile = np.asarray(Image.open(io.BytesIO(resp.read())).convert("RGB"))
    if tile.shape != (h, w, 3):
        raise SystemExit(f"WMS returned {tile.shape}, expected {(h, w, 3)}")
    return tile


def main() -> None:
    west, south, east, north = BBOX
    width, height = size_px(BBOX)
    transform = from_bounds(west, south, east, north, width, height)
    mosaic = np.zeros((height, width, 3), np.uint8)
    for x0, x1 in splits(width):
        for y0, y1 in splits(height):
            tile = fetch(*window_bounds(Window(x0, y0, x1 - x0, y1 - y0), transform), x1 - x0, y1 - y0)
            mosaic[y0:y1, x0:x1] = tile
            print(f"tile x {x0}-{x1}, y {y0}-{y1}", file=sys.stderr)
    if (mosaic.max(axis=2) == 0).mean() > 0.01:
        raise SystemExit("more than 1 % of the mosaic is black: coverage is incomplete")
    digest = hashlib.sha256(mosaic.tobytes()).hexdigest()
    print(f"mosaic pixels sha256 {digest}")
    if PIXELS_SHA256 and digest != PIXELS_SHA256:
        raise SystemExit(
            "IGN served different pixels than the pinned scene (a new photograph?). Nothing written.\n"
            "To adopt it, set PIXELS_SHA256 to the value above and note it in README.md; the week-1\n"
            "gate results were measured on the old scene."
        )
    OUT.parent.mkdir(exist_ok=True)
    profile = dict(
        driver="GTiff", width=width, height=height, count=3, dtype="uint8", crs="EPSG:4326",
        transform=transform,
        tiled=True, blockxsize=512, blockysize=512, compress="JPEG", photometric="YCBCR", jpeg_quality=90,
    )
    with rasterio.open(OUT, "w", **profile) as dst:
        dst.write(np.transpose(mosaic, (2, 0, 1)))
        dst.build_overviews([2, 4, 8], Resampling.average)
    print(f"{OUT}: {width} x {height} px, {PIXEL_M} m per pixel, bounds {BBOX}")


if __name__ == "__main__":
    main()
