"""The catalog: one record per uncertain segment, aged by a memoryless two-state model.

A segment is blocked or open. A block arrives at rate lam and clears at rate mu, with
exponential waiting times. With p0 = P(blocked) right after the last pass:

    p(t) = pi + (p0 - pi) * exp(-(lam + mu) * t),    pi = lam / (lam + mu)

All rates, speeds and the penalty are labelled assumptions (frozen in docs/PREREG.md).
Times are in seconds. The catalog's clock: now = 0; a record observed `age` seconds ago
has observed_at = -age.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NETWORK = ROOT / "data" / "network.json"
ROUTE_SPEED_MS = 30 / 3.6  # car, 30 km/h
PENALTY_S = 600.0  # once per route that enters a blocked segment (inquisitive-map's failure_penalty)
N_UNCERTAIN = 12  # the exact-inference limit
MAX_AGE_S = 7200.0
ALTITUDE_M = 45  # flight height above ground: the lowest that passed gate 2 (docs/GATE2_W1_RESULTS.md)
HALF_WIDTH_M = 4.0  # a vehicle box is on the carriageway within this of the centreline (docs/FP_CARRIAGEWAY.md)

# inquisitive-map's core (inquisitive_map/core.py), copied unchanged: inquisitive-map is not public.
# The same SHA-256 pin as recursive-improvement-lab; never edit the copy.
CORE = Path(__file__).resolve().parent / "inquisitive_core.py"
CORE_SHA256 = "b59f67212f921bc12abf5a05a0125329ac4ba97f912b545318e34cd1ea4e1f33"


def load_core():
    """The copied inquisitive-map core, checked by SHA-256."""
    if hashlib.sha256(CORE.read_bytes()).hexdigest() != CORE_SHA256:
        raise ValueError(f"{CORE} does not match the pinned SHA-256")
    name = "_map_keeper_inquisitive_core"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, CORE)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


@dataclass(frozen=True)
class Rates:
    mean_block_s: float = 1800.0  # 1 / mu
    blocked_share: float = 0.10  # pi, the long-run share of time a segment is blocked

    @property
    def mu(self) -> float:
        return 1 / self.mean_block_s

    @property
    def lam(self) -> float:
        return self.mu * self.blocked_share / (1 - self.blocked_share)

    @property
    def k(self) -> float:
        return self.lam + self.mu

    @property
    def half_life_s(self) -> float:
        return math.log(2) / self.k


def p_blocked(p0: float, age_s: float, rates: Rates) -> float:
    pi = rates.blocked_share
    return pi + (p0 - pi) * math.exp(-rates.k * age_s)


def crossing_time(p0: float, theta: float, rates: Rates) -> float | None:
    """Age at which p(t) reaches theta; None if theta is not strictly between p0 and pi."""
    pi = rates.blocked_share
    if not (min(p0, pi) < theta < max(p0, pi)):
        return None
    return math.log((p0 - pi) / (theta - pi)) / rates.k


@dataclass(frozen=True)
class Detector:
    """One look at a segment of length L, in blocked terms.

    Blocked: reports 'blocked' with P = recall (gate 2 at 45 m, docs/GATE2_W1_RESULTS.md).
    Open: false vehicle boxes on the carriageway are Poisson with rho per metre of street
    (docs/FP_CARRIAGEWAY_RESULTS.md), so it reports 'blocked' with P = 1 - exp(-rho * L).
    """
    recall: float = 0.95
    rho_per_m: float = 0.0019097  # 4 boxes on 2,094.5 m of street, results/w2-fp/summary.json

    def p_report_blocked(self, blocked: bool, length_m: float) -> float:
        return self.recall if blocked else 1 - math.exp(-self.rho_per_m * length_m)

    def posterior(self, prior_blocked: float, reported_blocked: bool, length_m: float) -> float:
        hit, false = self.p_report_blocked(True, length_m), self.p_report_blocked(False, length_m)
        if not reported_blocked:
            hit, false = 1 - hit, 1 - false
        return prior_blocked * hit / (prior_blocked * hit + (1 - prior_blocked) * false)

    def sensor(self, core, record: "Record"):
        """The same detector as an inquisitive-map Sensor, which speaks in 'open' terms:
        sensitivity = P(report open | open), specificity = P(report blocked | blocked)."""
        return core.Sensor(f"look_{record.segment}", record.segment, 1.0,
                           1 - self.p_report_blocked(False, record.length_m), self.recall)


@dataclass(frozen=True)
class Record:
    segment: str
    length_m: float
    p0: float  # P(blocked) right after the last pass
    observed_at: float  # seconds; the catalog's now is 0

    def p(self, now: float, rates: Rates) -> float:
        return p_blocked(self.p0, now - self.observed_at, rates)


def load_network(path: Path = NETWORK) -> dict:
    return json.loads(path.read_text())


def sample(network: dict, seed: int, rates: Rates = Rates(), detector: Detector = Detector(),
           n_uncertain: int = N_UNCERTAIN, max_age_s: float = MAX_AGE_S,
           true_rates: Rates | None = None, block_shape: float | None = None) -> tuple[list[Record], dict[str, bool]]:
    """One world: the catalog's records and the hidden truth now (True = blocked).

    Per seed, n_uncertain segments are drawn; the rest are known open. For each drawn
    segment: age ~ U(0, max_age_s), the state at the last pass ~ Bernoulli(pi), the report
    comes from the detector, p0 is the posterior, and the state now follows the two-state
    chain over the age. The catalog is therefore calibrated: P(blocked now | record) = p(age).

    Registered arms (docs/PREREG.md) change only the truth: `true_rates` runs the chain with
    other rates; `block_shape` draws block durations from a Weibull with that shape and the
    true mean block, open durations exponential, simulated from BURN_CYCLES mean cycles
    before the last pass. The catalog always uses `rates`.
    """
    truth_rates = true_rates or rates
    rng = random.Random(seed)
    length = {e["id"]: e["length_m"] for e in network["edges"]}
    segments = sorted(rng.sample(sorted(length), n_uncertain))
    pi, records, truth = rates.blocked_share, [], {}
    for s in segments:
        age = rng.uniform(0, max_age_s)
        if block_shape is None:
            then = rng.random() < pi
            report = rng.random() < detector.p_report_blocked(then, length[s])
            now = rng.random() < p_blocked(1.0 if then else 0.0, age, truth_rates)
        else:
            then, now = renewal_states(rng, age, truth_rates, block_shape)
            report = rng.random() < detector.p_report_blocked(then, length[s])
        p0 = detector.posterior(pi, report, length[s])
        records.append(Record(s, length[s], p0, -age))
        truth[s] = now
    return records, truth


BURN_CYCLES = 40


def renewal_states(rng: random.Random, age: float, rates: Rates, block_shape: float) -> tuple[bool, bool]:
    """Blocked at the last pass (time -age) and now (time 0), for alternating Weibull blocks and
    exponential opens with the same means as `rates`."""
    mean_open = rates.mean_block_s * (1 - rates.blocked_share) / rates.blocked_share
    scale = rates.mean_block_s / math.gamma(1 + 1 / block_shape)
    t = -age - BURN_CYCLES * (rates.mean_block_s + mean_open)
    blocked = rng.random() < rates.blocked_share
    then = None
    while True:
        end = t + (rng.weibullvariate(scale, block_shape) if blocked else rng.expovariate(1 / mean_open))
        if then is None and end > -age:
            then = blocked
        if end > 0:
            return then, blocked
        t, blocked = end, not blocked


def scenario(network: dict, records: list[Record], now: float, rates: Rates = Rates(),
             penalty: float = PENALTY_S) -> dict:
    """An inquisitive-map scenario: costs in seconds of driving, p_open from the catalog."""
    p = {r.segment: r.p(now, rates) for r in records}
    return {
        "name": "map_keeper",
        "nodes": {k: [v["x"], v["y"]] for k, v in network["nodes"].items()},
        "edges": [{"id": e["id"], "u": e["u"], "v": e["v"], "length": e["length_m"] / ROUTE_SPEED_MS,
                   "p_open": 1 - p.get(e["id"], 0.0)} for e in network["edges"]],
        "sensors": [], "start": network["start"], "goal": network["goal"], "budget": 0,
        "failure_penalty": penalty,
    }
