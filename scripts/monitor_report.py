#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Describe the week-2 monitors on sampled catalogs. Descriptive only: no policy, no gate.

For seeds 0..N-1 at catalog time 0, per detector: segments stale, segments whose value of
one look reaches RISK_S, and the largest value of one look. Then one seed's timeline of
monitor events every 10 minutes for 2 hours.

Usage: scripts/monitor_report.py [--seeds 200]
Writes results/w2-monitors/summary.json.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import Detector, Rates, load_network, sample  # noqa: E402
from map_keeper.monitor import RISK_S, Risk, stale, tick  # noqa: E402

OUT = ROOT / "results" / "w2-monitors" / "summary.json"
DETECTORS = {"carriageway": Detector(), "no_false_positives": Detector(0.95, 0.0), "perfect": Detector(1.0, 0.0)}
TIMELINE_SEED = 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", type=int, default=200)
    args = parser.parse_args()
    network, rates = load_network(), Rates()
    summary: dict = {"seeds": args.seeds, "risk_s": RISK_S, "half_life_s": round(rates.half_life_s, 1),
                     "detectors": {}}
    for name, detector in DETECTORS.items():
        n_stale, n_risk, best = [], [], []
        for seed in range(args.seeds):
            records, _ = sample(network, seed, rates, detector)
            values = Risk(network, records, rates, detector).values(0.0)
            n_stale.append(len(stale(records, 0.0, rates)))
            n_risk.append(sum(v >= RISK_S for v in values.values()))
            best.append(max(values.values()))
        best.sort()
        summary["detectors"][name] = {
            "recall": detector.recall, "rho_per_km": round(1000 * detector.rho_per_m, 4),
            "mean_stale": round(statistics.mean(n_stale), 2), "mean_risk": round(statistics.mean(n_risk), 3),
            "share_with_risk": round(sum(n > 0 for n in n_risk) / args.seeds, 3),
            "best_value_s": {"median": round(statistics.median(best), 1),
                             "p90": round(best[int(0.9 * (args.seeds - 1))], 1)},
        }
        print(name, summary["detectors"][name])

    records, _ = sample(network, TIMELINE_SEED, rates)
    risk, previous, timeline = Risk(network, records, rates), None, []
    for minute in range(0, 121, 10):
        t = tick(previous, records, risk, minute * 60.0)
        previous = {k: t[k]["ids"] for k in ("stale", "risk")}
        timeline.append({"minute": minute, **{k: {e: t[k][e] for e in ("enter", "exit")} for k in ("stale", "risk")}})
    summary["timeline"] = {"seed": TIMELINE_SEED, "detector": "carriageway", "ticks": timeline}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=1) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
