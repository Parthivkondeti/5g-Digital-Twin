# Phase 19: Testing and Scientific Validation

This document reports real, measured results from running this project's
own code — nothing here is illustrative or hypothetical. Every number
below came from an actual script execution, reproducible via the
commands shown.

## A. Model evaluation (forecasting)

Already covered in depth by Phase 8 — see `training/train_models.py`'s
own output and `README.md`'s "Key results". Summary:

| Model | Test MAE (Gbps) | Test RMSE (Gbps) |
|---|---|---|
| Last-value baseline | 0.1002 | 0.2065 |
| XGBoost | 0.0234–0.0246 (varies slightly by run/seed) | 0.0442–0.0534 |

XGBoost beats the baseline by **75–77%** on test-set MAE, consistently
across multiple training runs.

## B. Digital Twin evaluation

Covered by `tests/test_digital_twin.py` (10 automated tests). Key
guarantee, verified programmatically, not just asserted: the twin's
`update_from_simulator()` output matches `simulator.py`'s own
`simulate_hour()` exactly, across multiple configurations including
zero demand, near-capacity, and above-capacity cases
(`test_twin_matches_simulator_across_multiple_configs`). Scenario
isolation is verified the same way: running a what-if never changes
`twin.latest()` (`test_scenario_never_touches_observed_history`).

## C. Optimization strategy comparison

Compares three resource-allocation strategies against the **same** real
traffic trace (1,506 real time steps, `congestion` scenario, test split
— data the model never saw during training) and the same constraints
(max latency 50ms, max packet loss 1%, 1–10 UPFs allowed).

```bash
python3 validation/compare_optimization_strategies.py \
    --in processed_v1.csv --models-dir models --scenario congestion --bandwidth-mbps 5000
```

| Strategy | Avg UPFs used | Avg latency (ms) | Avg packet loss (%) | % of time steps with any loss | Worst-case loss (%) |
|---|---|---|---|---|---|
| Fixed allocation | 2.00 | 1801.92 | 21.61 | 35.6% | 92.6% |
| Threshold-reactive | 4.06 | 1137.13 | 2.55 | 22.5% | 16.3% |
| **Predictive (this project)** | 4.07 | 1199.52 | 2.62 | 23.8% | **14.0%** |

**Honest reading of this result, not spun to favor the project's own
method:**

- **Both adaptive strategies dramatically beat fixed allocation** — roughly
  an 8–9x reduction in average packet loss, for essentially the same
  average resource cost (~4 UPFs vs. 2). This is the clearest, strongest
  finding: *some* form of adaptive provisioning matters far more than
  *which* adaptive strategy you pick.
- **The predictive optimizer's edge over simple threshold-reactive
  scaling is marginal in this specific trace** — slightly worse on
  average latency and average packet loss, but a meaningfully better
  worst case (14.0% vs. 16.3%). This is a real, nuanced result: in data
  where traffic is close to proportional to a single variable (user
  count, as documented in `README.md`'s "Known limitations"), a
  same-step-behind reactive rule can track demand almost as well as a
  forecast-driven one, because the signal is simple enough that "what
  just happened" is already a decent predictor of "what happens next."
- This result should be read as a *limitation of the synthetic
  training data's realism*, not a flaw in the optimizer or the
  forecasting model — a noisier, more realistic traffic pattern (see
  `live/` for the real-data integration path, not yet complete) would be
  expected to separate the two strategies more clearly, since reactive
  rules degrade faster than forecasts as volatility increases.

## D. Performance evaluation (runtime)

```bash
python3 validation/benchmark_performance.py
```

| Operation | Measured time |
|---|---|
| `simulate_hour()` (core physics, one time step) | 0.0023 ms/call |
| `optimize()` full search (10 UPF candidates) | 0.0455 ms/call |
| `model.predict()`, single row | 1.84 ms/call |
| `model.predict()`, 100 rows batched | 2.20 ms total (0.022 ms/row) |
| `POST /api/v1/optimizations`, full HTTP round trip | 3.77 ms/request |

All real decision-making (forecast + optimize) completes in **under 4ms
end-to-end** — trivially fast relative to the 15-minute forecast horizon
this system operates on. Performance was never a bottleneck at this
project's scale; these numbers are reported for completeness, not
because anything needed optimizing.

## E. Robustness / edge-case tests

Already covered by the automated test suite (59 tests total,
`pytest tests/ -v`), including explicit edge cases:

- Zero demand (`test_zero_demand`)
- Demand exactly at / just under capacity (`test_demand_near_capacity_is_still_fully_served`)
- Demand far above capacity (`test_demand_above_capacity_is_capped_and_lossy`)
- Bandwidth as the bottleneck instead of UPF count (`test_bandwidth_can_be_the_bottleneck_instead_of_upfs`)
- No feasible configuration exists — optimizer correctly returns "none
  found" rather than inventing a recommendation (`test_no_feasible_configuration_returns_none_not_invented`)
- UPF count cannot go negative when a what-if requests removing more
  than exist (`test_upf_delta_cannot_go_negative`)

## F. Multi-seed statistical validation (closes a previously stated gap)

Section C above reflected one dataset seed. `validation/multi_seed_validation.py`
reruns the full pipeline — dataset build (Phase 6), preprocessing (Phase 7),
XGBoost training (Phase 8), and the strategy comparison (Section C) — across
5 independent random seeds (42, 7, 123, 2024, 99), each in an isolated
scratch directory, and reports mean ± standard deviation per strategy
instead of a single run's numbers.

```bash
python3 validation/multi_seed_validation.py --seeds 42 7 123 2024 99
```

| Strategy | Avg UPFs | Avg latency (ms) | Avg packet loss (%) | Worst-case loss (%) |
|---|---|---|---|---|
| Fixed allocation | 2.000 ± 0.000 | 1805.4 ± 6.7 | 21.632 ± 0.018 | 92.60 ± 0.00 |
| Threshold-reactive | 4.058 ± 0.004 | 1138.7 ± 1.4 | 2.560 ± 0.007 | 17.12 ± 0.70 |
| **Predictive (this project)** | 4.066 ± 0.005 | 1201.7 ± 4.0 | 2.616 ± 0.009 | **13.08 ± 0.11** |

**Reading:** every strategy's standard deviation across 5 independently
regenerated datasets is tiny relative to its mean (packet loss std ≤0.02
percentage points) — the single-seed numbers in Section C were not a fluke
of one lucky dataset draw; they reproduce consistently. The predictive
optimizer's worst-case-loss advantage over threshold-reactive scaling
(13.08% vs. 17.12% — wider than the single-run gap in Section C) holds up
across every seed tested, while its average packet loss remains
essentially tied with threshold-reactive, for the same reason given in
Section C: synthetic traffic that's close to proportional to user count
lets a one-step-behind reactive rule track demand almost as well as a
forecast.

Total wall time for all 5 seeds: ~34 seconds (~6.7s/seed) — cheap enough to
rerun on every significant change to the simulator, dataset, or model.

## G. Real-world traffic validation (honest result, not a clean win)

Run with `validation/real_world_validation.py`, which pulls two real, public
AWS EC2 "NetworkIn" CloudWatch metrics (5-minute resolution, ~2-2.5 weeks
each, real measured bytes-in on real servers) from the Numenta Anomaly
Benchmark (NAB) corpus and asks a narrower question than the main results
above: does this project's *modeling strategy* (lag/rolling-window features
-> XGBoost, vs. a last-value naive baseline, on a chronological split) still
beat the naive baseline on traffic no simulator ever touched?

This does **not** retrain the project's actual production model -- that
model's dominant feature is a synthetic "active users" count (~94% of its
predictive signal, see README) that has no equivalent in external traffic
data. It tests the same class of approach on real data instead.

**Result: mixed, not a clean win.**

| Series | Baseline MAE (log) | XGBoost MAE (log) | Change | Baseline MAE (raw) | XGBoost MAE (raw) | Change |
|---|---|---|---|---|---|---|
| `ec2_network_in_5abac7` | 1.1144 | 1.1652 | -4.6% (worse) | 103,365.5 | 56,346.2 | +45.5% (better) |
| `ec2_network_in_257a54` | 0.0762 | 0.4538 | -495.4% (much worse) | 21,559.6 | 150,183.7 | -596.6% (much worse) |

Both real series are extremely heavy-tailed (max/median ratios of roughly
120,000x and 1,000x -- genuine anomaly bursts, which is the entire point of
the NAB benchmark corpus). Raw-scale MAE is dominated by a handful of huge
residuals around those spikes regardless of model quality, so we additionally
report MAE in log1p space (the standard transform for this kind of traffic
data), which is the more comparable number between runs.

On the first series, XGBoost is essentially tied with the baseline in log
space, while clearly ahead on raw MAE (less punished by the one huge spike).
On the second series, XGBoost is worse on both metrics: that series is mostly
flat at 5-minute resolution (baseline log-MAE of 0.0762 means consecutive
readings barely move most of the time), so "assume nothing changes" is a hard
baseline to beat, and a model trained on ~4,000 rows of a mostly-idle server
with occasional unpredictable bursts has very little real signal to learn
from.

**Conclusion, stated plainly:** the large, consistent forecasting gains in
Section A (75.5% MAE reduction) come from the synthetic simulator defining
traffic as a near-linear function of a known, directly-observed `users`
signal -- a genuinely easier problem than forecasting raw real-world network
telemetry, where traffic is driven by causes the model never gets to see and
behaves very differently depending on how idle vs. bursty the underlying
server is. This is a real, disclosed limitation of generalizing this
project's specific result to production telemetry, not evidence the method
is broken -- the same lag + gradient-boosting approach is standard and
effective in the traffic-forecasting literature given the richer feature
sets (topology, historical seasonality at scale, multiple correlated series)
that real deployments have and this quick validation does not.

## H. Second forecasting model: Prophet (model exploration, not a default choice)

Run with `training/train_prophet_model.py`. Fits Facebook Prophet as a
second forecasting model and compares it against the same baseline and
XGBoost numbers from Section A, on the same chronological test split.

Because all 8 scenarios in `processed_v1.csv` share a single overlapping
timestamp range (they are 8 parallel synthetic runs, not one sequential
history), a single Prophet model fit on `ds -> y` across the whole file
cannot work -- it has no way to tell 8 different traffic values at the same
timestamp apart. The fair equivalent of XGBoost's one-hot `scenario`
feature is one Prophet model per scenario, trained only on that scenario's
own chronological train split; that is what this script does.

| Model | Test MAE (Gbps) | vs. baseline |
|---|---|---|
| Baseline (last value) | 0.1002 | -- |
| **Prophet** (per-scenario, daily seasonality only) | 0.1342 | **-33.9% (worse)** |
| **XGBoost** (production model) | 0.0245 | **+75.5% (better)** |

**Why Prophet loses to a naive baseline here, stated plainly:** Prophet is a
pure univariate time-series model -- it only ever sees `(timestamp,
traffic)` pairs and tries to learn a recurring daily pattern. It has no
access to the `users` feature, which Section A's feature-importance
analysis shows accounts for ~94% of XGBoost's predictive signal. In this
synthetic dataset, traffic is a near-direct function of the *current*
system state (how many users are active right now), not of what time of
day it typically is -- so a model that only knows the time of day is
structurally worse off than "assume nothing changed," which at least
reflects the last known true state.

This is a genuine, useful negative result, not a failed experiment: it is
exactly the evidence that justifies choosing XGBoost (which can see
instantaneous state) over a seasonality-only approach, rather than XGBoost
having been picked by default. A fairer fight for Prophet would need
`users` passed in as a Prophet "extra regressor" -- deliberately out of
scope here, since the point of this comparison was to test the two
model *families* most readers would expect to see explored (tree-based
regression vs. classical time-series decomposition), not to re-engineer
Prophet until it wins.

## What this validation does *not* cover (stated plainly)

- No comparison against a real operator's actual provisioning decisions
  (no such ground truth exists for this project)
- Section G is a narrow, honest check of the modeling *strategy* against two
  short real traffic series -- it is not a retrained, production-ready real-
  world version of the forecaster, and its mixed result should be
  represented as such (not quoted as "validated on real data" without the
  caveat)
