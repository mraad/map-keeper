"""Week-2 checks: network, catalog, monitors. No simulator.

Run: uv run --with fastmcp --with numpy python -m unittest discover -s tests -v
"""
import importlib.util
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import (Detector, Rates, Record, crossing_time, load_core,  # noqa: E402
                                load_network, p_blocked, sample, scenario)
from map_keeper.monitor import Risk, diff, stale, stale_age, tick  # noqa: E402

spec = importlib.util.spec_from_file_location("build_network", ROOT / "scripts" / "build_network.py")
assert spec and spec.loader
build_network = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_network)

NET = load_network()
CORE = load_core()
RATES = Rates()


class Network(unittest.TestCase):
    def test_build_matches_the_saved_network(self):
        built = build_network.build(json.loads(build_network.ROADS.read_text()))
        self.assertEqual(json.dumps(built, indent=1, ensure_ascii=False) + "\n", build_network.OUT.read_text())

    def test_fits_exact_inference(self):
        records, _ = sample(NET, 0)
        sc = CORE.Scenario.from_dict(scenario(NET, records, 0.0))  # raises past 24 nodes, 40 edges, 256 routes
        self.assertLessEqual(len(sc.nodes), 24)
        self.assertLessEqual(len(sc.edges), 40)
        self.assertEqual(sum(0 < e.p_open < 1 for e in sc.edges), 12)
        self.assertGreater(len(sc.routes), 1)


class Ageing(unittest.TestCase):
    def test_half_life(self):
        for p0 in (0.0, 0.009, 0.21, 1.0):
            mid = p_blocked(p0, RATES.half_life_s, RATES)
            self.assertAlmostEqual(mid - RATES.blocked_share, (p0 - RATES.blocked_share) / 2)
            self.assertAlmostEqual(p_blocked(p0, 0, RATES), p0)
            self.assertAlmostEqual(p_blocked(p0, 1e6, RATES), RATES.blocked_share)

    def test_crossing_time_inverts_p(self):
        for p0, theta in ((0.0, 0.05), (0.009, 0.09), (0.9, 0.3), (0.21, 0.15)):
            t = crossing_time(p0, theta, RATES)
            self.assertAlmostEqual(p_blocked(p0, t, RATES), theta)
        self.assertIsNone(crossing_time(0.0, 0.2, RATES))  # beyond pi
        self.assertIsNone(crossing_time(0.21, 0.3, RATES))  # moving away from pi

    def test_stale_after_one_half_life(self):
        r = Record("s00", 100.0, 0.009, -RATES.half_life_s + 1)
        self.assertAlmostEqual(stale_age(r), RATES.half_life_s)
        self.assertEqual(stale([r], 0.0), [])
        self.assertEqual(stale([r], 2.0), ["s00"])


class Detection(unittest.TestCase):
    def test_posterior_is_bayes(self):
        d = Detector()
        false = 1 - math.exp(-d.rho_per_m * 200.0)
        self.assertAlmostEqual(d.posterior(0.1, True, 200.0), 0.1 * 0.95 / (0.1 * 0.95 + 0.9 * false))
        self.assertAlmostEqual(d.posterior(0.1, False, 200.0), 0.1 * 0.05 / (0.1 * 0.05 + 0.9 * (1 - false)))

    def test_rate_is_the_measured_one(self):
        summary = json.loads((ROOT / "results" / "w2-fp" / "summary.json").read_text())
        self.assertEqual(round(summary["registered"]["rho_per_m"], 7), Detector().rho_per_m)

    def test_sensor_speaks_open(self):
        d = Detector()
        r = Record("s00", 300.0, 0.1, 0.0)
        s = d.sensor(CORE, r)
        for blocked in (False, True):
            self.assertAlmostEqual(s.likelihood(False, not blocked), d.p_report_blocked(blocked, 300.0))

    def test_catalog_is_calibrated(self):
        # Mean of P(blocked now | record) over records equals the share truly blocked, within 3 SE.
        ps, hits = [], []
        for seed in range(400):
            records, truth = sample(NET, seed)
            for r in records:
                ps.append(r.p(0.0, RATES))
                hits.append(truth[r.segment])
        n, mean_p = len(ps), sum(ps) / len(ps)
        se = math.sqrt(sum(p * (1 - p) for p in ps)) / n
        self.assertLess(abs(sum(hits) / n - mean_p), 3 * se)


class Monitors(unittest.TestCase):
    def test_value_matches_belief(self):
        for detector in (Detector(), Detector(1.0, 0.0)):
            for seed in (0, 7):
                records, _ = sample(NET, seed, detector=detector)
                risk = Risk(NET, records, detector=detector)
                for now in (0.0, 1800.0):
                    belief = CORE.Belief(CORE.Scenario.from_dict(scenario(NET, records, now)))
                    values = risk.values(now)
                    for r in records:
                        self.assertAlmostEqual(values[r.segment], belief.value(detector.sensor(CORE, r)), places=6)

    def test_risk_crossing_time(self):
        detector = Detector(1.0, 0.0)
        checked = 0
        for seed in range(20):
            records, _ = sample(NET, seed, detector=detector)
            risk = Risk(NET, records, detector=detector)
            for s, t in risk.crossing_times(threshold=30.0).items():
                if t is None or t == 0.0:
                    continue
                self.assertGreaterEqual(risk.values(t)[s], 30.0)
                self.assertLess(risk.values(t - 1.0)[s], 30.0)
                checked += 1
        self.assertGreater(checked, 0)

    def test_events(self):
        self.assertEqual(diff(None, ["a"]), {"enter": ["a"], "exit": []})
        self.assertEqual(diff(["a", "b"], ["b", "c"]), {"enter": ["c"], "exit": ["a"]})
        records, _ = sample(NET, 3)
        risk = Risk(NET, records)
        first = tick(None, records, risk, 0.0)
        later = tick({k: first[k]["ids"] for k in ("stale", "risk")}, records, risk, 600.0)
        self.assertEqual(first["stale"]["enter"], first["stale"]["ids"])
        self.assertEqual(set(later["stale"]["ids"]),
                         (set(first["stale"]["ids"]) | set(later["stale"]["enter"])) - set(later["stale"]["exit"]))


if __name__ == "__main__":
    unittest.main()
