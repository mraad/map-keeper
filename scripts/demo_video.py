#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Join the week-4 demo into one video: map-pane state on the left, the drone frame on the right.

Reads results/w4-demo/run.json, results/w4-demo/frames/ and results/w4-demo/map/step_<k>.png
(scripts/demo_run.py, then scripts/demo_map.py). Needs ffmpeg on PATH.
Usage: scripts/demo_video.py
Writes results/w4-demo/demo.mp4 and docs/images/demo_step_<k>.jpg (one still per map step).
"""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "results" / "w4-demo"
W, H, BAR = 1920, 1080, 150
HALF = W // 2
FONT = "/System/Library/Fonts/Helvetica.ttc"


def font(size: int):
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default(size)


def fit(im: Image.Image, w: int, h: int) -> Image.Image:
    im = im.copy()
    im.thumbnail((w, h))
    return im


def panel(map_png: Path, right: Image.Image | None, title: str, lines: list[str]) -> Image.Image:
    canvas = Image.new("RGB", (W, H), (20, 20, 24))
    pen = ImageDraw.Draw(canvas)
    pen.text((30, 22), title, fill=(255, 255, 255), font=font(44))
    for i, text in enumerate(lines):
        pen.text((30, 80 + i * 32), text, fill=(210, 210, 210), font=font(26))
    if right is None:  # map alone: use the full width
        m = fit(Image.open(map_png).convert("RGB"), W - 20, H - BAR - 60)
        canvas.paste(m, ((W - m.width) // 2, BAR + 10))
    else:
        m = fit(Image.open(map_png).convert("RGB"), HALF - 20, H - BAR - 20)
        canvas.paste(m, (10, BAR + 10))
        r = fit(right, HALF - 20, H - BAR - 20)
        canvas.paste(r, (HALF + 10, BAR + 10))
    pen.text((20, H - 40), "map-keeper  |  Ile de la Cite, Paris  |  IGN BD ORTHO in the simulator, Esri imagery in map-pane",
             fill=(150, 150, 150), font=font(20))
    return canvas


def frame_with_boxes(path: Path, boxes: list[dict]) -> Image.Image:
    im = Image.open(path).convert("RGB")
    pen = ImageDraw.Draw(im)
    for b in boxes:
        color = (255, 0, 255) if b["on_carriageway"] else (170, 170, 170)
        pen.rectangle(b["xyxy"], outline=color, width=3)
        pen.text((b["xyxy"][0], b["xyxy"][1] - 18), f"{b['conf']:.2f}", fill=color, font=font(16))
    return im


def main() -> None:
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg not found")
    run = json.loads((DEMO / "run.json").read_text())
    maps = [DEMO / "map" / f"step_{k}.png" for k in range(len(run["steps"]) + 1)]
    shots: list[tuple[Image.Image, float, bool]] = []  # (panel, seconds, saved as a docs still)
    states = [run["prior_p_blocked"]] + [s["p_blocked_after"] for s in run["steps"]]
    sensor = f"Real detector ({run['detector']['weights']}) at {run['altitude_m']} m."
    shots.append((panel(maps[0], None, "The catalog's route, before any flight", [
        f"{len(states[0])} uncertain segments; P(blocked) from record age. Highest: {max(states[0].values()):.2f}.",
        f"Blue: the route the catalog chooses now: {' '.join(run['catalog_route'])}.",
    ]), 5.0, True))
    for k, step in enumerate(run["steps"], start=1):
        name = ", ".join(step["names"])
        v = step["value_before_s"][step["segment"]]
        for f in step["frames"]:
            n_on = sum(b["on_carriageway"] for b in f["boxes"])
            shots.append((panel(maps[k - 1], frame_with_boxes(DEMO / "frames" / f["file"], f["boxes"]),
                                f"Look {k}: {step['segment']} ({name})", [
                                    f"Value of this look: {v:.1f} s of route loss. {sensor}",
                                    f"Frame {f['file']}: {n_on} vehicle box(es) within {run['half_width_m']:g} m "
                                    "of the centreline (magenta)."]), 0.8, False))
        p = step["p_blocked_after"][step["segment"]]
        best = max(step["frames"], key=lambda f: sum(b["on_carriageway"] for b in f["boxes"]))
        shots.append((panel(maps[k], frame_with_boxes(DEMO / "frames" / best["file"], best["boxes"]), f"After look {k}: {step['segment']} reported "
                            f"{'BLOCKED' if step['report_blocked'] else 'open'}", [
                                f"P(blocked) of {step['segment']}: {states[k - 1][step['segment']]:.3f} -> {p:.3f}.",
                                "Blue: the route the decision takes now."]), 3.5, True))
    r, c = run["result"], run["catalog_only"]
    def outcome(x: dict) -> str:
        return f"enters a block: +{x['penalty_s']:.0f} s" if x["blocked"] else "no block"

    shots.append((panel(maps[-1], None, f"Decision: route {' '.join(run['route'])}", [
        f"With the flight: loss {r['loss']:.0f} s ({r['route_s']:.0f} s route + {r['flight_s']:.0f} s flight, {outcome(r)}).",
        f"Catalog only: loss {c['loss']:.0f} s ({outcome(c)}). One world; the evaluation is in docs/RESULTS_W3.md."]), 6.0, True))

    stills = ROOT / "docs" / "images"
    with tempfile.TemporaryDirectory() as tmp:
        lines = []
        for i, (im, seconds, _) in enumerate(shots):
            path = Path(tmp) / f"{i:03d}.png"
            im.save(path)
            lines += [f"file '{path}'", f"duration {seconds}"]
        lines.append(f"file '{Path(tmp) / f'{len(shots) - 1:03d}.png'}'")  # concat needs the last file twice
        (Path(tmp) / "list.txt").write_text("\n".join(lines) + "\n")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(Path(tmp) / "list.txt"),
                        "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-crf", "23", str(DEMO / "demo.mp4")], check=True)
    keep = [im for im, _, still in shots if still]  # docs/index.html and the blog post use demo_step_0 and _2
    for k, im in enumerate(keep):
        im.resize((1280, 720)).save(stills / f"demo_step_{k}.jpg", quality=85)
    total = sum(s for _, s, _ in shots)
    print(f"{DEMO / 'demo.mp4'}: {len(shots)} panels, {total:.0f} s; stills docs/images/demo_step_0..{len(keep) - 1}.jpg")


if __name__ == "__main__":
    main()
