# Pre-registration: decision-aware flight against full coverage

Written 2026-11-28, before any policy code exists and before any evaluation seed is run. Committed to Git
before the first score; the commit time is the registration time. Results go in `docs/RESULTS_W3.md`
and are kept whichever policy wins.

## Claim under test

A drone that selects segments by value of information per flight metre keeps the route decision at a
lower total loss than full coverage (lawnmower), on the same worlds and the same flight budget.

## World (fixed in week 2, `map_keeper/catalog.py`)

| Item | Value |
|---|---|
| Network | `data/network.json`: 15 nodes, 23 segments, 140 simple routes from A (Place Saint-Michel) to B (Hotel de Ville). Streets are two-way. |
| Uncertain segments | 12 per world, drawn per seed; the other 11 are known open (and truly open) |
| Ageing | memoryless two-state chain, mean block 1/mu = 1,800 s, long-run blocked share pi = 0.10, half-life 1,123 s |
| Record ages | uniform 0 - 7,200 s; the catalog time is 0 and does not move during a flight |
| p0 | the detector posterior of the last pass, from a state drawn with P(blocked) = pi |
| Detector, blocked segment | reports "blocked" with P = 0.95 (gate 2, 45 m) |
| Detector, open segment of length L | reports "blocked" with P = 1 - exp(-rho L), rho = 1.9097 per km (`docs/FP_CARRIAGEWAY_RESULTS.md`) |
| Repeated looks | conditionally independent given the state |
| Truth (main run) | drawn from the same chain: the catalog is calibrated |

## Loss (seconds)

loss = route time + flight time x flight price + penalty x [the chosen route enters a truly blocked segment]

- Route time: route length / 8.333 m/s (30 km/h).
- Flight time: flight metres / 10 m/s. Flight price = 1 in the main run.
- Penalty: 600 s, once per route (the driver meets the first block and turns back). This is
  inquisitive-map's `failure_penalty`, and route loss is its `Belief.route_loss`.
- The vehicle waits at A until the drone ends its flight. The drone does not return; the return flight
  is not counted.

## Flight

- The drone starts at node A. It flies straight lines at 10 m/s.
- A **look** at a segment is one pass along it: fly to the nearer end, then along the segment to the
  other end. Cost = straight-line distance to the nearer end + segment length. The drone ends at the far
  end.
- **Flight budget:** 689.4 s (6,894 m), the length of the lawnmower tour over all 23 segments. No look
  starts if its cost exceeds the remaining budget.
- After the flight, the route is the one with the lowest expected loss under the posterior
  (`Belief.decide`), computed exactly over all 2^12 worlds.

## Policies (all on the same world and the same detector reports)

| Policy | Rule |
|---|---|
| **decision-aware** | Before each look, for every uncertain segment s: value v(s) = expected loss now minus expected loss after one look at s (exact, myopic); cost c(s) = flight seconds x price. Look at the segment with the largest v(s) / c(s). Stop when no segment has v(s) > c(s), or none fits the budget. A segment may be looked at again. |
| **lawnmower** | A fixed tour over all 23 segments, the same in every world: from A, go to the nearest end of the nearest segment not yet flown, fly it, repeat (ties by segment id). Order: s00 s04 s03 s06 s07 s10 s01 s08 s05 s11 s14 s16 s12 s13 s09 s18 s17 s15 s02 s21 s20 s19 s22. Every segment flown is a look. It uses the whole budget. |
| catalog-only | No flight. Decide on the catalog prior. |
| uncertainty-first | Look at the uncertain segment with P(blocked) nearest 0.5 (ties by id), each at most once, until all 12 are seen or the budget ends. No stopping rule. |
| random | Look at the 12 uncertain segments in a random order (seeded), each once, until done or the budget ends. No stopping rule. |
| decision-aware, no stop | As decision-aware, but it does not stop when v(s) <= c(s); it stops only when the budget ends or every remaining value is 0. Separates the ranking from the stopping rule. |

**Paired randomness.** The world comes from `catalog.sample(network, seed)`. The k-th look at segment s
in world `seed` uses the uniform number SHA-256(seed, s, k), so two policies that look at the same
segment the same number of times get the same reports. Random's order uses its own seeded stream.

## Seeds

| Run | Seeds | Count |
|---|---|---|
| Development (code checks only) | 0 - 99 | 100 |
| Main | 100000 - 100999 | 1,000 |
| Wrong rate | 200000 - 200999 | 1,000 |
| Wrong shape | 300000 - 300999 | 1,000 |
| Sensitivity cell i (i = 0, 1, ...) | 400000 + 1000 i ... + 199 | 200 each |

Seeds 0 - 399 were already used in week 2 (calibration test, monitor report). No evaluation seed was run
before this file was committed.

## Main gate

Per seed, d = loss(lawnmower) - loss(decision-aware). The gate **passes** if mean(d) > 2 x SE(d),
SE = sample standard deviation / sqrt(1000), on the main seeds.

Reported for every run, with mean, SE and the paired difference to decision-aware: total loss, route
time, flight time, penalty paid, share of worlds where the chosen route enters a blocked segment, number
of looks. Secondary comparisons (decision-aware against catalog-only, uncertainty-first, random,
decision-aware without stop) use the same statistic and are reported, not gated. No correction for
multiple comparisons; there is one gate.

## Registered arms (catalog unchanged, truth different)

- **Wrong rate.** The true chain has half-life 2x the catalog's: mean block 3,600 s, same pi = 0.10.
  The catalog and every policy still use mean block 1,800 s.
- **Wrong shape.** True block durations follow a Weibull distribution with shape 0.5 and the same mean
  (1,800 s, scale 900 s); open durations stay exponential with mean 16,200 s, so the long-run blocked
  share stays 0.10. The truth comes from simulating this alternating process per segment from 40 mean
  cycles (720,000 s) before the last pass up to now; the state at the last pass feeds the detector
  report, as in the main run. The catalog stays memoryless.

Each arm reports the main-gate statistic on its own seeds. The result is reported whichever way it goes.

## Sensitivity (200 seeds per cell; the catalog and the policies know the changed value)

- Penalty x {0.5, 1, 2, 4} by flight price x {0.5, 1, 2, 4}: 16 cells, i = 0 - 15, penalty-major.
- Detector: recall {0.95, 0.85, 0.75} by rho {0.52, 1.91, 4.89} per km (the 95 % interval of the
  carriageway count): 9 cells, i = 16 - 24, recall-major.

Each cell reports mean d and its SE. No cell is a gate.

## What does not change after this commit

Rates, detector values, penalty, speeds, budget, start node, tour, policies, stopping rules, seeds, the
gate statistic. A code bug found later is fixed and reported in `docs/RESULTS_W3.md` as a deviation, with
the reason, and every run is repeated from the start.

## Known limits

- Two-way streets, a reduced network, independent segments, a world that does not change during a
  flight, a myopic (one-step) policy.
- The flight budget equals full coverage, so lawnmower always pays 689 s of flight. Catalog-only pays
  none. The comparison against catalog-only shows whether flying is worth it at all.
- The detector model is simulated from gate-2 rates; the real detector is used only in the week-4 demo.
