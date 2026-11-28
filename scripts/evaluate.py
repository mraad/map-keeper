#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Run the registered week-3 evaluation (docs/PREREG.md).

Usage: scripts/evaluate.py dev                     seeds 0-99, code checks only
       scripts/evaluate.py main wrong_rate wrong_shape sensitivity
Writes results/w3/<run>.json: per-seed rows and the summary.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import PENALTY_S, Detector, Rates, load_network  # noqa: E402
from map_keeper.evaluate import BUDGET_S, FLIGHT_MS, TOUR, Config, run_seed, summarise, tour  # noqa: E402

OUT = ROOT / "results" / "w3"
BASE = Config()
RUNS = {
    "dev": (range(0, 100), BASE),
    "main": (range(100000, 101000), BASE),
    "wrong_rate": (range(200000, 201000), replace(BASE, true_rates=Rates(mean_block_s=3600.0))),
    "wrong_shape": (range(300000, 301000), replace(BASE, block_shape=0.5)),
}
CELLS = [replace(BASE, penalty=PENALTY_S * a, price=b) for a in (0.5, 1, 2, 4) for b in (0.5, 1, 2, 4)] + \
        [replace(BASE, detector=Detector(r, rho / 1000)) for r in (0.95, 0.85, 0.75) for rho in (0.52, 1.91, 4.89)]


def work(args):
    network, seed, cfg, budget_m = args
    return run_seed(network, seed, cfg, budget_m)


def run(name: str, seeds: range, cfg: Config, network: dict, budget_m: float, pool) -> dict:
    t = time.time()
    rows = list(pool.map(work, [(network, s, cfg, budget_m) for s in seeds], chunksize=8))
    summary = summarise(rows)
    print(f"{name}: {len(rows)} seeds in {time.time() - t:.0f} s; "
          f"lawnmower - decision_aware = {summary['policies']['lawnmower']['minus_decision_aware']}")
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
                    r = run(f"cell {i}", range(400000 + 1000 * i, 400000 + 1000 * i + 200), cfg, network, metres, pool)
                    cells.append({"cell": i, "penalty": cfg.penalty, "price": cfg.price,
                                  "recall": cfg.detector.recall, "rho_per_km": round(cfg.detector.rho_per_m * 1000, 4),
                                  "summary": r["summary"], "rows": r["rows"]})
                (OUT / "sensitivity.json").write_text(json.dumps({"run": "sensitivity", "cells": cells}) + "\n")
                continue
            seeds, cfg = RUNS[name]
            (OUT / f"{name}.json").write_text(json.dumps(run(name, seeds, cfg, network, metres, pool)) + "\n")


if __name__ == "__main__":
    main()
