# Pre-registration, week 5: decision-aware flight against no flight

Written 2026-11-28, before any week-5 seed is run. Committed to Git before the first score; the commit time
is the registration time. Results go in `docs/RESULTS_W5.md` and are kept whichever way they go.

## Why a second registration

The week-3 gate (`docs/PREREG.md`) compared decision-aware flight with full coverage (lawnmower). It passed
by 663 s, but the lawnmower always pays 689 s of flight, so a policy that never flies passes too. The test
that matters is against no flight (catalog-only). On the week-3 main seeds that difference was 8.8 s
(SE 2.9). It was reported, not gated, and those seeds now show the answer. So this gate uses new seeds.

## Claim under test

A drone that selects segments by value of information per flight second, and stops when no look pays,
keeps the route decision at a lower total loss than deciding on the catalog alone, on the same worlds.

## What does not change

Everything in `docs/PREREG.md` other than the gate and the seeds: the network, the catalog and its
ageing, the detector, the loss (600 s penalty, flight price 1), the speeds, the 689.4 s flight budget, the
start node, the six policies, the stopping rule and the paired randomness. The code is
`map_keeper/evaluate.py` at the commit of this file. Only `scripts/evaluate.py` gets new run names.

## Main gate

Per seed, d = loss(catalog-only) - loss(decision-aware). The gate **passes** if mean(d) > 2 x SE(d),
SE = sample standard deviation / sqrt(n), on the main seeds. There is one gate.

## Seeds

| Run | Seeds | Count | Truth |
|---|---|---|---|
| Main (gated) | 500000 - 509999 | 10,000 | calibrated, as the week-3 main run |
| Wrong rate | 600000 - 609999 | 10,000 | as the week-3 wrong-rate arm (true mean block 3,600 s) |
| Wrong shape | 700000 - 709999 | 10,000 | as the week-3 wrong-shape arm (Weibull shape 0.5) |

No seed in these ranges was used before. Week 3 used 0 - 99, 100000 - 100999, 200000 - 200999,
300000 - 300999 and 400000 - 424199.

**Sample size.** On the week-3 main seeds the per-seed SD of d was 91.4 s: 42 of 1,000 worlds gain (a
block avoided, worth up to 600 s), 376 lose a few seconds of flight, 582 tie. With n = 10,000 the SE is
about 0.9 s and the pass line about 1.8 s. If the true mean is 3.0 s (the low end of the week-3 interval,
8.8 - 2 x 2.9), the power is about 0.9; at 8.8 s it is above 0.999.

## Reported, not gated

- The two arms: mean(d) and SE on their own seeds.
- For each run: the share of worlds where d > 0, d = 0 and d < 0, and the mean d within each group.
- Every measure of every policy, as in week 3 (`summarise` in `map_keeper/evaluate.py`), including
  lawnmower - decision-aware.

No correction for multiple comparisons; there is one gate.

## Deviations

A code bug found later is fixed and reported in `docs/RESULTS_W5.md`, with the reason, and every week-5
run is repeated from the start.

## Known limits

The same as week 3: two-way streets, a reduced network, independent segments and independent repeated
looks, a world that does not change during a flight, a myopic policy, a simulated detector. The value of
flight against no flight grows with the penalty (week-3 sensitivity); this gate tests the 600 s penalty
only.
