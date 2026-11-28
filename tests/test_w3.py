"""Week-3 evaluation checks, on development seeds only (docs/PREREG.md).

Run: uv run --with fastmcp --with numpy python -m unittest discover -s tests -v
"""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import Rates, load_core, load_network, p_blocked, renewal_states, sample, scenario  # noqa: E402
from map_keeper.evaluate import (BUDGET_S, FLIGHT_MS, POLICIES, TOUR, Config, Flight,  # noqa: E402
                                 decision_aware, make_world, next_look, run_seed, summarise, tour, uniform)

NET = load_network()
CORE = load_core()


class Setup(unittest.TestCase):
    def test_tour_is_the_registered_one(self):
        order, metres = tour(NET)
        self.assertEqual(order, TOUR)
        self.assertAlmostEqual(metres / FLIGHT_MS, BUDGET_S, delta=0.05)

    def test_reports_are_paired(self):
        self.assertEqual(uniform(5, "s01", 0), uniform(5, "s01", 0))
        self.assertNotEqual(uniform(5, "s01", 0), uniform(5, "s01", 1))


class Posterior(unittest.TestCase):
    def test_flight_matches_belief_update(self):
        cfg = Config()
        for seed in (1, 2, 3):
            world = make_world(NET, seed, cfg)
            f = Flight(world)
            belief = CORE.Belief(CORE.Scenario.from_dict(scenario(NET, world.records, 0.0)))
            for r in world.records[:4] + world.records[:1]:  # one segment twice
                k = f.looks.get(r.segment, 0)
                f.look(r.segment)
                blocked = world.truth[r.segment]
                report_blocked = uniform(seed, r.segment, k) < cfg.detector.p_report_blocked(blocked, r.length_m)
                belief.update(cfg.detector.sensor(CORE, r), not report_blocked)
            for r in world.records:
                self.assertAlmostEqual(f.p_blocked(r.segment), 1 - belief.marginal(r.segment), places=9)
            route = belief.scenario.routes[belief.decide()[0]]
            self.assertEqual(f.result()["route_s"], sum(belief.scenario.edges[belief.edge_index[e]].length for e in route))

    def test_decision_aware_stops_only_when_no_look_pays(self):
        cfg = Config()
        for seed in range(10):
            world = make_world(NET, seed, cfg)
            looks = decision_aware(world)["looks"]
            f = Flight(world)  # replay to the stop and check the rule there
            while (s := next_look(f)) is not None:
                f.look(s)
            self.assertEqual(sum(f.looks.values()), looks)
            values = world.risk.values_for(f.w)
            for s, v in values.items():
                if f.fits(s):
                    self.assertLessEqual(v, f.look_cost_m(s) / FLIGHT_MS + 1e-9)

    def test_run_seed_is_deterministic(self):
        self.assertEqual(run_seed(NET, 4, Config()), run_seed(NET, 4, Config()))


class Gate(unittest.TestCase):
    def test_summarise_paired_difference(self):
        # lawnmower - decision-aware = 10, 12, 14: mean 12, sd 2, SE 2/sqrt(3) = 1.155 -> passes (12 > 2.31).
        # catalog-only - decision-aware = 1, -1, 0: mean 0 -> does not pass.
        base = {"route_s": 100.0, "flight_s": 0.0, "penalty_s": 0.0, "blocked": False, "looks": 0}
        rows = []
        for da, lm, co in ((200.0, 210.0, 201.0), (300.0, 312.0, 299.0), (400.0, 414.0, 400.0)):
            row = {p: {**base, "loss": da} for p in POLICIES}
            row["lawnmower"]["loss"], row["catalog_only"]["loss"] = lm, co
            rows.append(row)
        out = summarise(rows)["policies"]
        self.assertEqual(out["lawnmower"]["minus_decision_aware"], {"mean": 12.0, "se": 1.155, "passes_2se": True})
        self.assertEqual(out["catalog_only"]["minus_decision_aware"], {"mean": 0.0, "se": 0.577, "passes_2se": False})
        self.assertEqual(out["decision_aware"]["loss"], {"mean": 300.0, "se": 57.735})


class Arms(unittest.TestCase):
    def test_truth_arms_keep_the_blocked_share(self):
        rates = Rates()
        for kwargs in ({}, {"true_rates": Rates(mean_block_s=3600.0)}, {"block_shape": 0.5}):
            hits = n = 0
            for seed in range(300):
                _, truth = sample(NET, seed, **kwargs)
                hits += sum(truth.values())
                n += len(truth)
            se = (0.1 * 0.9 / n) ** 0.5
            self.assertLess(abs(hits / n - rates.blocked_share), 4 * se, kwargs)

    def test_weibull_blocks_are_sticky(self):
        # Heavy-tailed blocks: blocked then -> blocked now is more likely after a long age than memoryless says.
        rng, rates, age = random.Random(0), Rates(), 3 * Rates().mean_block_s
        pairs = [renewal_states(rng, age, rates, 0.5) for _ in range(20000)]
        stay = sum(t and n for t, n in pairs) / sum(t for t, _ in pairs)
        memoryless = p_blocked(1.0, age, rates)
        self.assertGreater(stay, memoryless)


if __name__ == "__main__":
    unittest.main()
