"""Exact finite-world inference and myopic value-of-information planning.

The policy sees Scenario and Belief only; Simulator holds the private true world.
All costs use the same arbitrary loss unit, not claimed real travel minutes.
"""

from __future__ import annotations

from dataclasses import dataclass
from copy import deepcopy
import hashlib
import itertools
import json
import math
from pathlib import Path


def number(value, name, low=0, high=1e9, strict=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < low or value > high or (strict and value == low):
        raise ValueError(f"{name} outside allowed range")
    return float(value)


def keys(obj, required, optional=()):
    if not isinstance(obj, dict) or set(obj) - set(required) - set(optional) or set(required) - set(obj):
        raise ValueError(f"Expected fields {sorted(required)}; optional {sorted(optional)}")


def identifier(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise ValueError("Identifiers must be nonempty strings up to 100 characters")
    return value


@dataclass(frozen=True)
class Edge:
    id: str
    u: str
    v: str
    length: float
    p_open: float


@dataclass(frozen=True)
class Sensor:
    id: str
    edge: str
    cost: float
    sensitivity: float
    specificity: float

    def likelihood(self, reported_open, true_open):
        p = self.sensitivity if true_open else 1 - self.specificity
        return p if reported_open else 1 - p


@dataclass
class Scenario:
    raw: dict
    name: str
    nodes: dict
    edges: tuple[Edge, ...]
    sensors: tuple[Sensor, ...]
    start: str
    goal: str
    budget: float
    failure_penalty: float
    routes: tuple[tuple[str, ...], ...]

    @classmethod
    def from_dict(cls, data):
        keys(data, {"name", "nodes", "edges", "sensors", "start", "goal", "budget", "failure_penalty"}, {"joint_prior"})
        name = identifier(data["name"])
        nodes = data["nodes"]
        if not isinstance(nodes, dict) or not 2 <= len(nodes) <= 24:
            raise ValueError("nodes must contain 2..24 node IDs mapped to [x, y]")
        for node, xy in nodes.items():
            identifier(node)
            if not isinstance(xy, list) or len(xy) != 2:
                raise ValueError("Node coordinates must be [x, y]")
            for coordinate in xy:
                number(coordinate, "coordinate", -1e6, 1e6)
        start, goal = data["start"], data["goal"]
        if not isinstance(start, str) or not isinstance(goal, str) or start not in nodes or goal not in nodes or start == goal:
            raise ValueError("start and goal must be distinct existing nodes")
        edges = []
        if not isinstance(data["edges"], list) or not 1 <= len(data["edges"]) <= 40:
            raise ValueError("Expected 1..40 edges")
        for e in data["edges"]:
            keys(e, {"id", "u", "v", "length", "p_open"})
            eid, u, v = map(identifier, (e["id"], e["u"], e["v"]))
            if u not in nodes or v not in nodes or u == v or eid in {x.id for x in edges}:
                raise ValueError("Edges require unique IDs, existing endpoints and no self-loops")
            edges.append(Edge(eid, u, v, number(e["length"], "length", strict=True), number(e["p_open"], "p_open", 0, 1)))
        if sum(0 < e.p_open < 1 for e in edges) > 12:
            raise ValueError("Exact enumeration supports at most 12 uncertain edges")
        if "joint_prior" in data:
            hypotheses = data["joint_prior"]
            if not isinstance(hypotheses, list) or not 1 <= len(hypotheses) <= 4096:
                raise ValueError("joint_prior requires 1..4096 hypotheses")
            uncertain_ids = {e.id for e in edges if 0 < e.p_open < 1}
            seen = set()
            for h in hypotheses:
                keys(h, {"probability", "open"})
                number(h["probability"], "hypothesis probability", 0, 1, strict=True)
                if not isinstance(h["open"], dict) or set(h["open"]) != uncertain_ids or any(type(v) is not bool for v in h["open"].values()):
                    raise ValueError("Each joint hypothesis must assign booleans to all and only uncertain edges")
                signature = tuple(sorted(h["open"].items()))
                if signature in seen:
                    raise ValueError("Duplicate joint hypothesis")
                seen.add(signature)
            if abs(sum(h["probability"] for h in hypotheses) - 1) > 1e-10:
                raise ValueError("Joint probabilities must sum to one")
            for e in edges:
                if e.id in uncertain_ids:
                    marginal = sum(h["probability"] for h in hypotheses if h["open"][e.id])
                    if abs(marginal - e.p_open) > 1e-10:
                        raise ValueError(f"Joint prior marginal disagrees with p_open for {e.id}")
        sensors = []
        if not isinstance(data["sensors"], list) or len(data["sensors"]) > 24:
            raise ValueError("Expected 0..24 sensors")
        for s in data["sensors"]:
            keys(s, {"id", "edge", "cost", "sensitivity", "specificity"})
            sid, eid = identifier(s["id"]), identifier(s["edge"])
            if eid not in {e.id for e in edges} or sid in {x.id for x in sensors}:
                raise ValueError("Sensor requires unique ID and existing edge")
            sensors.append(Sensor(sid, eid, number(s["cost"], "cost", strict=True),
                                  number(s["sensitivity"], "sensitivity", 0, 1),
                                  number(s["specificity"], "specificity", 0, 1)))
        # ponytail: enumerate simple paths exactly; reject >256 rather than silently truncate.
        adjacency = {node: [] for node in nodes}
        for e in edges:
            if e.p_open > 0:
                adjacency[e.u].append((e.v, e.id))
                adjacency[e.v].append((e.u, e.id))
        for neighbors in adjacency.values():
            neighbors.sort()
        routes = []
        expansions = 0

        def walk(node, seen, route):
            nonlocal expansions
            expansions += 1
            if expansions > 100_000:
                raise ValueError("Path enumeration exceeded 100,000 expansions")
            if node == goal:
                routes.append(route)
                if len(routes) > 256:
                    raise ValueError("Exact solver supports at most 256 simple routes")
                return
            for neighbor, eid in adjacency[node]:
                if neighbor not in seen:
                    walk(neighbor, seen | {neighbor}, route + (eid,))

        walk(start, {start}, ())
        if not routes:
            raise ValueError("No potentially open route between start and goal")
        return cls(deepcopy(data), name, nodes, tuple(edges), tuple(sensors), start, goal,
                   number(data["budget"], "budget"), number(data["failure_penalty"], "failure_penalty", strict=True),
                   tuple(sorted(routes)))

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text()))


class Belief:
    def __init__(self, scenario):
        self.scenario = scenario
        self.edge_index = {e.id: i for i, e in enumerate(scenario.edges)}
        if "joint_prior" in scenario.raw:
            self.worlds = [tuple(h["open"].get(e.id, e.p_open == 1) for e in scenario.edges)
                           for h in scenario.raw["joint_prior"]]
            total = sum(h["probability"] for h in scenario.raw["joint_prior"])
            self.weights = [h["probability"] / total for h in scenario.raw["joint_prior"]]
        else:
            uncertain = [i for i, e in enumerate(scenario.edges) if 0 < e.p_open < 1]
            self.worlds, self.weights = [], []
            for bits in itertools.product((False, True), repeat=len(uncertain)):
                world = [e.p_open == 1 for e in scenario.edges]
                weight = 1.0
                for index, bit in zip(uncertain, bits):
                    p = scenario.edges[index].p_open
                    world[index] = bit
                    weight *= p if bit else 1 - p
                self.worlds.append(tuple(world))
                self.weights.append(weight)
        self.losses = []
        for route in scenario.routes:
            indices = [self.edge_index[e] for e in route]
            length = sum(scenario.edges[i].length for i in indices)
            self.losses.append([length + scenario.failure_penalty * any(not w[i] for i in indices)
                                for w in self.worlds])

    def route_loss(self, route, world):
        length = sum(self.scenario.edges[self.edge_index[e]].length for e in route)
        failed = any(not world[self.edge_index[e]] for e in route)
        return length + self.scenario.failure_penalty * failed

    def decide(self, weights=None):
        weights = self.weights if weights is None else weights
        expected = [sum(p * loss for p, loss in zip(weights, row)) for row in self.losses]
        index = min(range(len(expected)), key=expected.__getitem__)
        return index, expected[index]

    def marginal(self, edge):
        index = self.edge_index[edge]
        return sum(p for p, w in zip(self.weights, self.worlds) if w[index])

    def posterior(self, sensor, observed, weights=None):
        if not isinstance(observed, bool):
            raise ValueError("Observation must be a JSON boolean")
        weights = self.weights if weights is None else weights
        index = self.edge_index[sensor.edge]
        likelihood = (sensor.likelihood(observed, False), sensor.likelihood(observed, True))
        masses = [p * likelihood[w[index]] for p, w in zip(weights, self.worlds)]
        evidence = sum(masses)
        return evidence, [p / evidence for p in masses] if evidence else []

    def update(self, sensor, observed):
        evidence, weights = self.posterior(sensor, observed)
        if not evidence:
            raise ValueError("Observation is impossible under the specified model")
        self.weights = weights

    def value(self, sensor, risk=None):
        risk = self.decide()[1] if risk is None else risk
        after = 0.0
        for observed in (False, True):
            p, weights = self.posterior(sensor, observed)
            if p:
                after += p * self.decide(weights)[1]
        return max(0.0, risk - after)


def uniform(seed, namespace, identity):
    payload = json.dumps([seed, namespace, identity], ensure_ascii=True).encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") / 2**64


class Simulator:
    """Privileged world/scoring boundary. Policies never receive this object."""
    def __init__(self, scenario, seed):
        self.scenario = scenario
        self.seed = seed
        if "joint_prior" in scenario.raw:
            draw = uniform(seed, "joint-world", scenario.name) * sum(h["probability"] for h in scenario.raw["joint_prior"])
            cumulative = 0.0
            for h in scenario.raw["joint_prior"]:
                cumulative += h["probability"]
                if draw < cumulative:
                    break
            self.world = tuple(h["open"].get(e.id, e.p_open == 1) for e in scenario.edges)
        else:
            self.world = tuple(e.p_open == 1 or (e.p_open > 0 and uniform(seed, "world", e.id) < e.p_open)
                               for e in scenario.edges)
        index = {e.id: i for i, e in enumerate(scenario.edges)}
        self.observations = {s.id: uniform(seed, "sensor", s.id) < s.likelihood(True, self.world[index[s.edge]])
                             for s in scenario.sensors}

    def observe(self, sensor):
        return self.observations[sensor.id]


def select(belief, used, remaining, policy, seed):
    """Pure policy boundary: no environment/world/truth argument."""
    candidates = []
    risk = belief.decide()[1]
    for sensor in belief.scenario.sensors:
        if sensor.id in used or sensor.cost > remaining + 1e-12:
            continue
        p = belief.marginal(sensor.edge)
        entropy = -sum(x * math.log2(x) for x in (p, 1 - p) if x > 0)
        voi = belief.value(sensor, risk)
        candidates.append({"sensor": sensor.id, "edge": sensor.edge, "p_open": p,
                           "entropy_bits": entropy, "cost": sensor.cost, "voi": voi,
                           "net_value": voi - sensor.cost})
    if not candidates:
        return None, candidates, "budget_or_actions_exhausted"
    if policy == "decision":
        choice = min(candidates, key=lambda c: (-c["net_value"], c["sensor"]))
        if choice["net_value"] <= 1e-10:
            return None, candidates, "no_positive_one_step_value"
    elif policy == "uncertainty":
        choice = min(candidates, key=lambda c: (-c["entropy_bits"], c["cost"], c["sensor"]))
    elif policy == "random":
        choice = min(candidates, key=lambda c: (uniform(seed, "policy", [len(used), c["sensor"]]), c["sensor"]))
    else:
        raise ValueError(f"Unknown policy: {policy}")
    return next(s for s in belief.scenario.sensors if s.id == choice["sensor"]), candidates, "observe"


def run(scenario, seed=0, policy="decision", observations=None):
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if policy not in {"decision", "uncertainty", "random"}:
        raise ValueError(f"Unknown policy: {policy}")
    belief = Belief(scenario)
    simulator = Simulator(scenario, seed) if observations is None else None
    used, steps, spent = set(), [], 0.0
    initial_risk = belief.decide()[1]
    while True:
        sensor, candidates, reason = select(belief, used, scenario.budget - spent, policy, seed)
        if sensor is None:
            break
        if observations is not None and sensor.id not in observations:
            raise ValueError(f"Replay missing observation for {sensor.id}")
        observed = simulator.observe(sensor) if simulator else observations[sensor.id]
        before = belief.marginal(sensor.edge)
        belief.update(sensor, observed)
        spent += sensor.cost
        used.add(sensor.id)
        route, risk = belief.decide()
        steps.append({"step": len(steps) + 1, "sensor": sensor.id, "edge": sensor.edge,
                      "reported_open": observed, "prior_p_open": before,
                      "posterior_p_open": belief.marginal(sensor.edge), "spent": spent,
                      "expected_route_loss": risk, "route": list(scenario.routes[route]), "candidates": candidates})
    route_index, risk = belief.decide()
    result = {"format_version": 1, "simulated": True, "scenario": scenario.raw, "seed": seed,
              "policy": policy, "world_count": len(belief.worlds), "route_count": len(scenario.routes),
              "initial_expected_route_loss": initial_risk, "steps": steps, "stop_reason": reason,
              "stop_candidates": candidates, "final_route": list(scenario.routes[route_index]),
              "final_expected_route_loss": risk, "sensing_cost": spent,
              "posterior_marginals": {e.id: belief.marginal(e.id) for e in scenario.edges}}
    if simulator:
        losses = [belief.route_loss(r, simulator.world) for r in scenario.routes]
        result["scoring_only"] = {"true_open": dict(zip(belief.edge_index, simulator.world)),
                                  "route_loss": losses[route_index], "oracle_loss": min(losses),
                                  "regret": losses[route_index] - min(losses),
                                  "total_loss": losses[route_index] + spent}
    return result


def replay(record):
    if not isinstance(record, dict) or type(record.get("format_version")) is not int or record.get("format_version") != 1 or not isinstance(record.get("steps"), list):
        raise ValueError("Unsupported replay record")
    if any(not isinstance(step, dict) for step in record["steps"]):
        raise ValueError("Replay steps must be objects")
    ids = [step["sensor"] for step in record["steps"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Repeated sensor in replay")
    result = run(Scenario.from_dict(record["scenario"]), record["seed"], record["policy"],
                 {s["sensor"]: s["reported_open"] for s in record["steps"]})
    for key, value in result.items():
        if record.get(key) != value:
            raise ValueError(f"Replay mismatch at {key}")
    if "scoring_only" in record:
        scored = run(Scenario.from_dict(record["scenario"]), record["seed"], record["policy"])
        if scored != record:
            raise ValueError("Simulator seed replay disagrees with record or scoring")
    return result
