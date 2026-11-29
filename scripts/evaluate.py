#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Run the registered week-3 evaluation (docs/PREREG.md).

Usage: scripts/evaluate.py dev                     seeds 0-99, code checks only
       scripts/evaluate.py main wrong_rate wrong_shape sensitivity          week 3
       scripts/evaluate.py w5_main w5_wrong_rate w5_wrong_shape             week 5 (docs/PREREG_W5.md)
Writes results/w3/<run>.json or results/w5/<run>.json: per-seed rows and the summary.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import PENALTY_S, Detector, Rates, load_network  # noqa: E402
from map_keeper.evaluate import BUDGET_S, FLIGHT_MS, TOUR, Config, run_seed, summarise, tour  # noqa: E402

OUT = ROOT / "results" / "w3"
BASE = Config()
WRONG_RATE = replace(BASE, true_rates=Rates(mean_block_s=3600.0))
WRONG_SHAPE = replace(BASE, block_shape=0.5)
RUNS = {
    "dev": (range(0, 100), BASE),
    "main": (range(100000, 101000), BASE),
    "wrong_rate": (range(200000, 201000), WRONG_RATE),
    "wrong_shape": (range(300000, 301000), WRONG_SHAPE),
    "w5_main": (range(500000, 510000), BASE),
    "w5_wrong_rate": (range(600000, 610000), WRONG_RATE),
    "w5_wrong_shape": (range(700000, 710000), WRONG_SHAPE),
}
CELLS = [replace(BASE, penalty=PENALTY_S * a, price=b) for a in (0.5, 1, 2, 4) for b in (0.5, 1, 2, 4)] + \
        [replace(BASE, detector=Detector(r, rho / 1000)) for r in (0.95, 0.85, 0.75) for rho in (0.52, 1.91, 4.89)]


def run(name: str, seeds: range, cfg: Config, network: dict, pool) -> dict:
    t = time.time()
    rows = list(pool.map(partial(run_seed, network, cfg=cfg), seeds, chunksize=8))
    summary = summarise(rows)
    gaps = {p: summary["policies"][p]["minus_decision_aware"] for p in ("lawnmower", "catalog_only")}
    print(f"{name}: {len(rows)} seeds in {time.time() - t:.0f} s; minus decision_aware: {gaps}")
    return {"run": name, "seeds": [seeds.start, seeds.stop - 1], "config": repr(cfg), "summary": summary, "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", choices=[*RUNS, "sensitivity"])
    args = parser.parse_args()
    network = load_network()
    order, metres = tour(network)
    assert order == TOUR, order
    assert abs(metres / FLIGHT_MS - BUDGET_S) < 0.05, metres
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        for name in args.runs:
            if name == "sensitivity":
                cells = []
                for i, cfg in enumerate(CELLS):
                    r = run(f"cell {i}", range(400000 + 1000 * i, 400000 + 1000 * i + 200), cfg, network, pool)
                    cells.append({"cell": i, "penalty": cfg.penalty, "price": cfg.price,
                                  "recall": cfg.detector.recall, "rho_per_km": round(cfg.detector.rho_per_m * 1000, 4),
                                  "summary": r["summary"], "rows": r["rows"]})
                (OUT / "sensitivity.json").write_text(json.dumps({"run": "sensitivity", "cells": cells}) + "\n")
                continue
            seeds, cfg = RUNS[name]
            folder, stem = ("w5", name.removeprefix("w5_")) if name.startswith("w5_") else ("w3", name)
            out = ROOT / "results" / folder / f"{stem}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(run(name, seeds, cfg, network, pool)) + "\n")


if __name__ == "__main__":
    main()
