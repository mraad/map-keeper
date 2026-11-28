#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["ultralytics"]
# ///
"""Score the week-1 gate frames (protocols: docs/GATE_W1.md, docs/GATE2_W1.md).

Usage: scripts/gate_score.py A            run YOLO on the phase frames, then score
       scripts/gate_score.py A --score-only   score saved detections again (no YOLO)
Writes results/w1-gate/detections_<phase>.json and summary_<phase>.json.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "w1-gate"
# phase: (weights, image size, weights SHA-256). Gate 1 = COCO boxes; gate 2 = DOTAv1 oriented boxes.
# The weights live in the repo root (not in Git); the hashes are the files the gates used.
GATE1 = ("yolo26m.pt", 1280, "401cea9ab23ad19246ff7744859816bc599f350e93c9dd30367b6f0a0745d0b7")
GATE2 = ("yolo26m-obb.pt", 1024, "23e0630f66857cf4b87535f6e705b065f1e8a33603640b8e61ace85b75312903")
DETECTOR = {"A": GATE1, "B": GATE1, "C": GATE2, "D": GATE2}
CONF_GATE, CONF_KEEP = 0.25, 0.05
VEHICLE = {"car", "bus", "truck", "small vehicle", "large vehicle"}  # class names, COCO and DOTA


def predictor(gate: tuple[str, int, str]):
    """Load the gate's weights (download into the repo root, check SHA-256) and return
    (predict, info): predict(image path) gives every box with confidence >= CONF_KEEP."""
    import torch
    import ultralytics
    from ultralytics.utils.downloads import attempt_download_asset

    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    weights, imgsz, sha = gate
    path = ROOT / weights
    if not path.exists():
        attempt_download_asset(path)  # into the repo root, whatever the working directory
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != sha:
        raise SystemExit(f"{path}: sha256 {digest}, but the gate used {sha}; get the registered file")
    model = ultralytics.YOLO(path)

    def predict(image: Path) -> list[dict]:
        result = model.predict(str(image), imgsz=imgsz, conf=CONF_KEEP, device=device, verbose=False)[0]
        # oriented-box weights fill .obb; its .xyxy is the axis-aligned bounds of each box
        boxes = result.obb if result.obb is not None else result.boxes
        return [
            {"cls": int(c), "name": result.names[int(c)], "conf": round(float(p), 4),
             "xyxy": [round(float(v), 1) for v in box]}
            for box, p, c in zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist())
        ]

    info = {"weights": weights, "imgsz": imgsz, "conf_keep": CONF_KEEP, "device": device,
            "ultralytics": ultralytics.__version__, "torch": torch.__version__}
    return predict, info


def detect(manifest: dict) -> dict:
    predict, info = predictor(DETECTOR[manifest["phase"]])
    return {**info, "frames": {rec["file"]: predict(OUT / "frames" / rec["file"]) for rec in manifest["frames"]}}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def match(rec: dict, boxes: list[dict]) -> tuple[list[bool], int]:
    """Greedy nearest match of vehicle boxes to placed vehicles. Returns (hit per vehicle, unmatched boxes)."""
    mpp = rec["ground_m_per_px"]
    dets = [
        ((b["xyxy"][0] + b["xyxy"][2]) / 2, (b["xyxy"][1] + b["xyxy"][3]) / 2)
        for b in boxes if b["name"] in VEHICLE and b["conf"] >= CONF_GATE
    ]
    truths = [
        (rec["width"] / 2 + (o["x"] - rec["pos"]["x"]) / mpp, rec["height"] / 2 + (o["z"] - rec["pos"]["z"]) / mpp)
        for o in rec["objects"]
    ]
    pairs = sorted(
        (math.hypot(d[0] - t[0], d[1] - t[1]) * mpp, i, j)
        for i, d in enumerate(dets) for j, t in enumerate(truths)
    )
    hit, used = [False] * len(truths), set()
    for dist, i, j in pairs:
        if i in used or hit[j] or dist > rec["objects"][j]["length_m"] / 2:
            continue
        hit[j] = True
        used.add(i)
    return hit, len(dets) - len(used)


def score(manifest: dict, detections: dict) -> dict:
    by_alt: dict = {}
    for rec in manifest["frames"]:
        a = by_alt.setdefault(rec["altitude_nominal_m"], {
            "placed": 0, "detected": 0, "by_model": {}, "empty_frames": 0, "empty_fp": 0,
            "empty_frames_with_fp": 0, "vehicle_frames": 0, "vehicle_fp": 0,
        })
        hit, unmatched = match(rec, detections["frames"][rec["file"]])
        if rec["kind"] == "empty":
            a["empty_frames"] += 1
            a["empty_fp"] += unmatched
            a["empty_frames_with_fp"] += unmatched > 0
        else:
            a["vehicle_frames"] += 1
            a["vehicle_fp"] += unmatched
            for o, h in zip(rec["objects"], hit):
                a["placed"] += 1
                a["detected"] += h
                m = a["by_model"].setdefault(o["model"], [0, 0])
                m[0] += h
                m[1] += 1
    for a in by_alt.values():
        a["recall"] = round(a["detected"] / a["placed"], 4)
        a["recall_ci95"] = [round(v, 4) for v in wilson(a["detected"], a["placed"])]
        a["empty_fp_per_frame"] = round(a["empty_fp"] / a["empty_frames"], 4)
        a["vehicle_fp_per_frame"] = round(a["vehicle_fp"] / a["vehicle_frames"], 4)
    return {
        "phase": manifest["phase"], "model": manifest["model"], "conf": CONF_GATE, "imgsz": detections["imgsz"],
        "weights": detections["weights"], "by_altitude_m": by_alt,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=DETECTOR)
    ap.add_argument("--score-only", action="store_true")
    args = ap.parse_args()
    manifest = json.loads((OUT / f"manifest_{args.phase}.json").read_text())
    det_path = OUT / f"detections_{args.phase}.json"
    if not args.score_only:
        det_path.write_text(json.dumps(detect(manifest)) + "\n")
    summary = score(manifest, json.loads(det_path.read_text()))
    (OUT / f"summary_{args.phase}.json").write_text(json.dumps(summary, indent=1) + "\n")
    for alt, a in sorted(summary["by_altitude_m"].items()):
        models = ", ".join(f"{m} {k}/{n}" for m, (k, n) in sorted(a["by_model"].items()))
        print(
            f"{alt:>3} m  recall {a['detected']}/{a['placed']} = {a['recall']:.2f} "
            f"CI {a['recall_ci95']}  empty FP/frame {a['empty_fp_per_frame']:.2f} "
            f"({a['empty_frames_with_fp']}/{a['empty_frames']} frames)  "
            f"vehicle-frame FP/frame {a['vehicle_fp_per_frame']:.2f}  [{models}]"
        )


if __name__ == "__main__":
    main()
