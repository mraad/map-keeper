"""Week-3 evaluation checks, on development seeds only (docs/PREREG.md).

Run: uv run --with fastmcp --with numpy python -m unittest discover -s tests -v
"""
import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from map_keeper.catalog import Rates, load_core, load_network, renewal_states, sample, scenario  # noqa: E402
from map_keeper.evaluate import (BUDGET_S, FLIGHT_MS, TOUR, Config, Flight, decision_aware,  # noqa: E402
                                 make_world, run_seed, tour, uniform)

NET = load_network()
CORE = load_core()
_, TOUR_M = tour(NET)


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
            world = make_world(NET, seed, cfg, TOUR_M)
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
            world = make_world(NET, seed, cfg, TOUR_M)
            looks = decision_aware(world)["looks"]
            f = Flight(world)  # replay to the stop and check the rule there
            while sum(f.looks.values()) < looks:
                values = world.risk.values_for(f.w)
                s = max((v / (f.look_cost_m(s) / FLIGHT_MS), s) for s, v in sorted(values.items()) if f.fits(s))[1]
                f.look(s)
            values = world.risk.values_for(f.w)
            for s, v in values.items():
                if f.fits(s):
                    self.assertLessEqual(v, f.look_cost_m(s) / FLIGHT_MS + 1e-9)

    def test_run_seed_is_deterministic(self):
        self.assertEqual(run_seed(NET, 4, Config(), TOUR_M), run_seed(NET, 4, Config(), TOUR_M))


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
        memoryless = rates.blocked_share + (1 - rates.blocked_share) * math.exp(-rates.k * age)
        self.assertGreater(stay, memoryless)


if __name__ == "__main__":
    unittest.main()
