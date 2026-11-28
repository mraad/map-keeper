"""The week-3 evaluation, as registered in docs/PREREG.md.

One world per seed; six policies fly on it with the same detector reports (paired by
SHA-256(seed, segment, k)). Exact posterior over Belief's 2^12 worlds, in numpy; the route
loss itself is inquisitive-map's Belief.route_loss.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import numpy as np

from .catalog import PENALTY_S, Detector, Rates, Record, load_core, sample
from .monitor import Risk

FLIGHT_MS = 10.0
BUDGET_S = 689.4  # registered: the lawnmower tour over all 23 segments
TOUR = ("s00 s04 s03 s06 s07 s10 s01 s08 s05 s11 s14 s16 s12 s13 s09 s18 s17 s15 s02 s21 s20 s19 s22").split()
POLICIES = ("decision_aware", "lawnmower", "catalog_only", "uncertainty_first", "random", "decision_aware_no_stop")


@dataclass(frozen=True)
class Config:
    rates: Rates = field(default_factory=Rates)
    detector: Detector = field(default_factory=Detector)
    penalty: float = PENALTY_S
    price: float = 1.0
    true_rates: Rates | None = None
    block_shape: float | None = None


def uniform(seed: int, segment: str, k: int) -> float:
    """SHA-256(seed, segment, k) as a uniform number: inquisitive-map's own `uniform`."""
    return load_core().uniform(seed, segment, k)


def tour(network: dict) -> tuple[list[str], float]:
    """Nearest-neighbour tour over all segments from A (ties by segment id); returns order and metres."""
    xy = {k: (v["x"], v["y"]) for k, v in network["nodes"].items()}
    segs = {e["id"]: e for e in network["edges"]}
    pos, left, order, metres = xy[network["start"]], set(segs), [], 0.0
    while left:
        d, s, end = min((math.dist(pos, xy[segs[s][end]]), s, end) for s in left for end in ("u", "v"))
        metres += d + segs[s]["length_m"]
        pos = xy[segs[s]["v" if end == "u" else "u"]]
        left.remove(s)
        order.append(s)
    return order, metres


class Flight:
    """One policy's flight on one world: position, metres flown, looks, posterior weights."""

    def __init__(self, world: World):
        self.world = world
        self.pos = world.xy[world.network["start"]]
        self.metres = 0.0
        self.looks: dict[str, int] = {}
        self.w = world.prior.copy()

    def cost_m(self, s: str) -> tuple[float, str]:
        e = self.world.segs[s]
        du, dv = math.dist(self.pos, self.world.xy[e["u"]]), math.dist(self.pos, self.world.xy[e["v"]])
        return (du, e["v"]) if du <= dv else (dv, e["u"])  # ties: enter at u

    def look_cost_m(self, s: str) -> float:
        return self.cost_m(s)[0] + self.world.segs[s]["length_m"]

    def fits(self, s: str) -> bool:
        return self.metres + self.look_cost_m(s) <= self.world.budget_m + 1e-9

    def look(self, s: str, report_blocked: bool | None = None) -> bool:
        """Fly one look at s and update the posterior. The report is simulated (paired by
        SHA-256(seed, s, k)) unless given, e.g. by the real detector in the week-4 demo."""
        d, far = self.cost_m(s)
        length = self.world.segs[s]["length_m"]
        self.metres += d + length
        self.pos = self.world.xy[far]
        k = self.looks.get(s, 0)
        self.looks[s] = k + 1
        if report_blocked is None:
            blocked = self.world.truth.get(s, False)
            report_blocked = uniform(self.world.seed, s, k) < self.world.cfg.detector.p_report_blocked(blocked, length)
        j = self.world.column.get(s)
        if j is not None:  # a known-open segment: the report cannot move the posterior
            lik = self.world.risk.lik_open[:, j]
            self.w = self.w * (1 - lik if report_blocked else lik)
            self.w = self.w / self.w.sum()
        return report_blocked

    def p_blocked(self, s: str) -> float:
        return float(self.w[~self.world.risk.open[:, self.world.column[s]]].sum())

    def route(self) -> tuple[str, ...]:
        """The route with the lowest expected loss under the current posterior (first on ties)."""
        risk = self.world.risk
        return risk.belief.scenario.routes[int(np.argmin(risk.losses @ self.w))]

    def result(self) -> dict:
        belief = self.world.risk.belief
        route = self.route()
        realised = belief.route_loss(route, self.world.true_world)
        route_s = sum(belief.scenario.edges[belief.edge_index[e]].length for e in route)
        flight_s = self.metres / FLIGHT_MS * self.world.cfg.price
        penalty_s = realised - route_s
        return {"loss": realised + flight_s, "route_s": route_s, "flight_s": flight_s,
                "penalty_s": penalty_s, "blocked": penalty_s > 0, "looks": sum(self.looks.values())}


@dataclass
class World:
    network: dict
    seed: int
    cfg: Config
    records: list[Record]
    truth: dict[str, bool]
    risk: Risk
    budget_m: float

    def __post_init__(self):
        self.xy = {k: (v["x"], v["y"]) for k, v in self.network["nodes"].items()}
        self.segs = {e["id"]: e for e in self.network["edges"]}
        self.column = {r.segment: j for j, r in enumerate(self.records)}
        self.prior = self.risk.weights(0.0)
        self.prior = self.prior / self.prior.sum()
        b = self.risk.belief
        self.true_world = tuple(not self.truth.get(e.id, False) for e in b.scenario.edges)


def make_world(network: dict, seed: int, cfg: Config) -> World:
    """One world; the flight budget is the registered lawnmower tour."""
    records, truth = sample(network, seed, cfg.rates, cfg.detector, true_rates=cfg.true_rates,
                            block_shape=cfg.block_shape)
    risk = Risk(network, records, cfg.rates, cfg.detector, penalty=cfg.penalty)
    return World(network, seed, cfg, records, truth, risk, tour(network)[1])


def next_look(f: Flight, stop: bool = True) -> str | None:
    """Decision-aware choice: the largest value of a look per flight second; None to stop."""
    values = f.world.risk.values_for(f.w)
    best = None
    for s in sorted(values):
        if not f.fits(s):
            continue
        c = f.look_cost_m(s) / FLIGHT_MS * f.world.cfg.price
        ratio = values[s] / c
        if best is None or ratio > best[0]:
            best = (ratio, s, values[s], c)
    if best is None or best[2] <= 0 or (stop and best[2] <= best[3]):
        return None
    return best[1]


def decision_aware(world: World, stop: bool = True) -> dict:
    f = Flight(world)
    while (s := next_look(f, stop)) is not None:
        f.look(s)
    return f.result()


def fly_in_order(world: World, order: list[str]) -> dict:
    """Look at the segments in order; stop at the first one that does not fit the budget."""
    f = Flight(world)
    for s in order:
        if not f.fits(s):
            break
        f.look(s)
    return f.result()


def lawnmower(world: World) -> dict:
    return fly_in_order(world, TOUR)


def catalog_only(world: World) -> dict:
    return Flight(world).result()


def uncertainty_first(world: World) -> dict:
    f = Flight(world)
    left = sorted(world.column)
    while left:
        s = min(left, key=lambda x: (abs(f.p_blocked(x) - 0.5), x))
        if not f.fits(s):
            break
        f.look(s)
        left.remove(s)
    return f.result()


def random_order(world: World) -> dict:
    order = sorted(world.column)
    random.Random(f"random-{world.seed}").shuffle(order)
    return fly_in_order(world, order)


RUN = {"decision_aware": decision_aware, "lawnmower": lawnmower, "catalog_only": catalog_only,
       "uncertainty_first": uncertainty_first, "random": random_order,
       "decision_aware_no_stop": lambda w: decision_aware(w, stop=False)}


def run_seed(network: dict, seed: int, cfg: Config) -> dict:
    world = make_world(network, seed, cfg)
    return {"seed": seed, **{p: RUN[p](world) for p in POLICIES}}


def summarise(rows: list[dict]) -> dict:
    """Per policy: mean and SE of each measure, and the paired difference to decision-aware."""
    n = len(rows)

    def stats(xs: list[float]) -> dict:
        m = sum(xs) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
        return {"mean": round(m, 3), "se": round(sd / math.sqrt(n), 3)}

    out = {"n": n, "policies": {}}
    for p in POLICIES:
        out["policies"][p] = {k: stats([float(r[p][k]) for r in rows])
                              for k in ("loss", "route_s", "flight_s", "penalty_s", "blocked", "looks")}
        d = stats([r[p]["loss"] - r["decision_aware"]["loss"] for r in rows])
        d["passes_2se"] = d["mean"] > 2 * d["se"]
        out["policies"][p]["minus_decision_aware"] = d
    return out
