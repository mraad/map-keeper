"""Two monitors over the catalog, and their enter / exit events.

- stale: the record's P(blocked) has moved at least STALE_DRIFT of the way from p0 to pi.
  Under the memoryless model this is an age test (STALE_DRIFT = 0.5: one half-life), and
  it ignores the route.
- risk: one detector look at the segment would lower the expected route loss by at least
  RISK_S seconds (value of information, exact over all 2^12 worlds).

Events follow geo-ontology's monitor semantics (GEO-ONTOLOGY.md A33): a rule's extension
at each tick; enter = now minus before, exit = before minus now.

The value of information is computed with numpy on Belief's own worlds and loss table
(inquisitive-map, read-only); tests check it against Belief.value.
"""
from __future__ import annotations

import numpy as np

from .catalog import PENALTY_S, Detector, Rates, Record, crossing_time, load_core, scenario

STALE_DRIFT = 0.5
RISK_S = 30.0  # 300 m of flight at 10 m/s
STEP_S = 60.0  # forward scan for the risk crossing time
HORIZON_S = 7200.0


def diff(previous: list[str] | None, current: list[str]) -> dict[str, list[str]]:
    """enter = ext_t minus ext_(t-1), exit = ext_(t-1) minus ext_t; ext_(-1) is empty (A33)."""
    before, now = set(previous or []), set(current)
    return {"enter": sorted(now - before), "exit": sorted(before - now)}


def stale(records: list[Record], now: float, rates: Rates = Rates(), drift: float = STALE_DRIFT) -> list[str]:
    return sorted(r.segment for r in records if now - r.observed_at >= stale_age(r, rates, drift))


def stale_age(record: Record, rates: Rates = Rates(), drift: float = STALE_DRIFT) -> float:
    """Age at which the record turns stale, from the closed-form crossing time."""
    pi = rates.blocked_share
    if record.p0 == pi:
        return 0.0
    age = crossing_time(record.p0, record.p0 + drift * (pi - record.p0), rates)
    assert age is not None  # 0 < drift < 1 puts the target strictly between p0 and pi
    return age


class Risk:
    """Value of one detector look per uncertain segment, at any catalog time."""

    def __init__(self, network: dict, records: list[Record], rates: Rates = Rates(), detector: Detector = Detector(),
                 penalty: float = PENALTY_S):
        self.core = load_core()
        self.records, self.rates, self.detector = records, rates, detector
        sc = self.core.Scenario.from_dict(scenario(network, records, 0.0, rates, penalty=penalty))
        self.belief = self.core.Belief(sc)  # worlds and losses do not depend on time
        columns = [self.belief.edge_index[r.segment] for r in records]
        self.open = np.array([[w[c] for c in columns] for w in self.belief.worlds], dtype=bool)  # worlds x segments
        self.losses = np.array(self.belief.losses)  # routes x worlds
        sensors = [detector.sensor(self.core, r) for r in records]
        # P(report open | world) for a look at each segment: worlds x segments
        self.lik_open = np.where(self.open, [s.sensitivity for s in sensors], [1 - s.specificity for s in sensors])

    def weights(self, now: float) -> np.ndarray:
        p_open = np.array([1 - r.p(now, self.rates) for r in self.records])
        return np.where(self.open, p_open, 1 - p_open).prod(axis=1)

    def values(self, now: float) -> dict[str, float]:
        """Expected loss now minus expected loss after one look, per segment (seconds)."""
        return self.values_for(self.weights(now))

    def values_for(self, w: np.ndarray) -> dict[str, float]:
        """As `values`, for any (possibly unnormalised) world weights, e.g. a posterior."""
        w = w / w.sum()
        risk = (self.losses @ w).min()
        # Unnormalised posteriors: P(report) * min expected loss = min of (losses @ (w * likelihood)).
        after = (self.losses @ (w[:, None] * self.lik_open)).min(axis=0) \
            + (self.losses @ (w[:, None] * (1 - self.lik_open))).min(axis=0)
        return {r.segment: max(0.0, float(risk - a)) for r, a in zip(self.records, after)}

    def flagged(self, now: float, threshold: float = RISK_S) -> list[str]:
        return sorted(s for s, v in self.values(now).items() if v >= threshold)

    def crossing_times(self, now: float = 0.0, threshold: float = RISK_S,
                       step: float = STEP_S, horizon: float = HORIZON_S) -> dict[str, float | None]:
        """First time >= now at which each segment's value reaches the threshold.

        The value is not monotone in time, so: scan forward in steps, then bisect inside
        the first step that crosses, to 1 s. None if no crossing within the horizon.
        """
        out: dict[str, float | None] = {r.segment: None for r in self.records}
        prev_t, prev = now, self.values(now)
        for s, v in prev.items():
            if v >= threshold:
                out[s] = now
        t = now
        while t < now + horizon and any(v is None for v in out.values()):
            t = min(t + step, now + horizon)
            cur = self.values(t)
            for s, v in cur.items():
                if out[s] is None and v >= threshold:
                    lo, hi = prev_t, t
                    while hi - lo > 1.0:
                        mid = (lo + hi) / 2
                        lo, hi = (lo, mid) if self.values(mid)[s] >= threshold else (mid, hi)
                    out[s] = hi
            prev_t = t
        return out


def tick(previous: dict[str, list[str]] | None, records: list[Record], risk: Risk, now: float) -> dict:
    """One monitor tick: both extensions and their events."""
    current = {"stale": stale(records, now, risk.rates), "risk": risk.flagged(now)}
    return {"at": now, **{name: {"ids": ids, **diff((previous or {}).get(name), ids)}
                          for name, ids in current.items()}}
