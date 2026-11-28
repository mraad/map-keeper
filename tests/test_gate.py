"""Week-1 gate checks: no simulator, no detector, under a second.

Run: uv run --with fastmcp python -m unittest discover -s tests -v
(gate_capture imports fastmcp at module level.)
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "results" / "w1-gate"
# The Ile de la Cite scene, as drone-sim's get_extent reports it for data/cite_ortho.tif.
BOUNDS = {"min_lon": 2.3385, "min_lat": 48.8505, "max_lon": 2.354, "max_lat": 48.859}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


capture, score = load("gate_capture"), load("gate_score")


class SiteSampling(unittest.TestCase):
    def test_sites_match_the_saved_manifests(self):
        roads = json.loads((ROOT / "data" / "osm_roads.json").read_text())
        earlier = []
        for phase, (seed, n) in capture.PHASES.items():
            sites = capture.sample_sites(roads, BOUNDS, seed, n, avoid=earlier)
            earlier += sites
            saved = json.loads((GATE / f"manifest_{phase}.json").read_text())["sites"]
            self.assertEqual([{k: s[k] for k in ("lat", "lon", "bearing_deg")} for s in saved], sites, phase)


class Scoring(unittest.TestCase):
    def test_summaries_reproduce(self):
        for phase in score.DETECTOR:
            manifest = json.loads((GATE / f"manifest_{phase}.json").read_text())
            detections = json.loads((GATE / f"detections_{phase}.json").read_text())
            saved = (GATE / f"summary_{phase}.json").read_text()
            self.assertEqual(json.dumps(score.score(manifest, detections), indent=1) + "\n", saved, phase)

    def test_match_rules(self):
        # drone at (100, 50), 0.05 m per pixel; vehicles at the image centre and 10 m east
        rec = {"ground_m_per_px": 0.05, "width": 1280, "height": 720, "pos": {"x": 100, "z": 50},
               "objects": [{"x": 100, "z": 50, "length_m": 4.5}, {"x": 110, "z": 50, "length_m": 4.5}]}

        def box(u, v, name="car", conf=0.9):
            return {"name": name, "conf": conf, "xyxy": [u - 10, v - 10, u + 10, v + 10]}

        self.assertEqual(score.match(rec, [box(640, 360)]), ([True, False], 0))
        self.assertEqual(score.match(rec, [box(840, 360), box(640, 360), box(100, 100)]), ([True, True], 1))
        self.assertEqual(score.match(rec, [box(640, 360, name="small vehicle")]), ([True, False], 0))
        self.assertEqual(score.match(rec, [box(640, 360, name="person")]), ([False, False], 0))
        self.assertEqual(score.match(rec, [box(640, 360, conf=0.2)]), ([False, False], 0))
        self.assertEqual(score.match(rec, [box(640 + 44, 360)]), ([True, False], 0))   # 2.2 m <= 2.25 m
        self.assertEqual(score.match(rec, [box(640 + 46, 360)]), ([False, False], 1))  # 2.3 m > 2.25 m

    def test_wilson_interval(self):
        low, high = score.wilson(57, 60)
        self.assertAlmostEqual(low, 0.8630, places=4)
        self.assertAlmostEqual(high, 0.9829, places=4)


if __name__ == "__main__":
    unittest.main()
