#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["fastmcp"]
# ///
"""Place every candidate vehicle model in one row and save nadir frames.

Needs a running drone-sim with one browser tab (see README, "Run the sim").
Usage: scripts/check_models.py [OUT_DIR] [MCP_URL]
"""
from __future__ import annotations

import asyncio
import base64
import json
import sys
from pathlib import Path

from fastmcp import Client

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "results/w1-models")
URL = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:9017/mcp/"
ROW = (48.85340, 2.34850)  # Parvis Notre-Dame: open, flat, no trees
SPACING_M = 9.0
MODELS = [  # (id, model, length_m)
    ("kenney-red", "/assets/kenney-truck-red.glb", 5.0),
    ("kenney-yellow", "/assets/kenney-truck-yellow.glb", 5.0),
    ("milk-truck", "/assets/milk-truck.glb", 6.0),
    ("car-concept", "/assets/car-concept.glb", 4.5),
    ("toy-car", "/assets/toy-car.glb", 4.5),
]


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with Client(URL) as c:
        for _ in range(90):
            state = (await c.call_tool("get_state", {})).data
            if state["connected"] and state["telemetry"]:
                break
            await asyncio.sleep(1)
        else:
            raise SystemExit("no drone connected")
        extent = (await c.call_tool("get_extent", {})).data
        m_per_deg_lon = extent["local_m"]["xmax"] * 2 / (extent["geographic"]["max_lon"] - extent["geographic"]["min_lon"])
        await c.call_tool("remove_object", {})
        report = []
        for i, (oid, model, length) in enumerate(MODELS):
            lon = ROW[1] + (i - (len(MODELS) - 1) / 2) * SPACING_M / m_per_deg_lon
            r = (await c.call_tool("place_object", {
                "id": oid, "model": model, "lat": ROW[0], "lon": lon, "length_m": length, "heading_deg": 0,
            })).data
            report.append({"id": oid, "status": r["status"], "detail": r.get("detail", ""), "object": r.get("object")})
            print(oid, r["status"], r.get("detail", ""), r.get("object"))
        for alt in (30, 60):
            r = (await c.call_tool("goto", {"lat": ROW[0], "lon": ROW[1], "altitude_m": alt, "timeout_s": 180})).data
            if r["status"] != "completed":
                raise SystemExit(f"goto {r}")
            await asyncio.sleep(2)  # let the drone settle
            image, meta = (await c.call_tool("capture_frame", {"width": 1280, "height": 720})).content
            (OUT / f"row_{alt}m.jpg").write_bytes(base64.b64decode(image.data))
            m = json.loads(meta.text)
            report.append({"frame": f"row_{alt}m.jpg", **{k: m[k] for k in ("altitude_agl", "ground_m_per_px", "geo")}})
            print(f"row_{alt}m.jpg", m["altitude_agl"], round(m["ground_m_per_px"], 4))
        (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        if any(r.get("status", "completed") != "completed" for r in report):
            raise SystemExit("a model failed to load")


asyncio.run(main())
