# AI-Driven Digital Twin for 5G Network Resource Optimization

Final-year project (B.Tech CSE, JNTU Hyderabad, IDDMP program). A
software prototype that simulates 5G network behavior, forecasts traffic
with XGBoost, evaluates the consequences of different resource
configurations, and automatically recommends a configuration. It does
not connect to or control any live telecom network -- everything here is
simulation, emulation, and synthetic data, not a real cellular network.

See `Plan.txt` for the full 20-phase specification this project follows.

## Status

| Phase | What it is | Status |
|---|---|---|
| 1 | Problem definition and research | done (prior to this repo's code) |
| 2 | Repository and development setup | done |
| 3 | Build the network model | **done** -- `simulator.py`, 10/10 tests passing |
| 4 | Mininet network emulation | **done** -- `emulation/`, real tc-shaped topology, measured a genuine gap vs. the simulator's assumptions |
| 5 | MySQL data pipeline | **done** -- `db/` |
| 6 | Dataset design and preparation | **done** -- `dataset/`, see `dataset/DATASET_CARD.md` |
| 7 | Preprocessing and feature engineering | **done** -- `preprocessing/` |
| 8 | Train and evaluate ML models | **done** -- `training/`, XGBoost beats baseline by ~75% MAE |
| 9 | Predict future network performance | **done** -- `performance/` |
| 10 | Implement the Digital Twin | **done** -- `digital_twin/twin.py`, 8/8 tests passing |
| 11 | What-if simulation engine | **done** -- `digital_twin/whatif_engine.py`, 12/12 tests passing |
| 12 | Optimization engine | **done** -- `digital_twin/optimizer.py`, 9/9 tests passing |
| 13 | FastAPI backend | not started |
| 14 | React dashboard | not started |
| 15 | Docker and local deployment | not started |
| 16 | Kubernetes deployment | not started |
| 17 | Prometheus and Grafana | not started |
| 18 | CI/CD with GitHub Actions | not started |
| 19 | Testing and scientific validation | partially covered -- see "Automated tests" below; not yet formalized as its own phase |
| 20 | Documentation and final demonstration | in progress -- this README, `dataset/DATASET_CARD.md`, and inline docstrings throughout |

**39/39 automated tests passing** across Phases 3 and 10-12 (`pytest tests/ -v`).
Phases 4-9 were validated by direct execution and manual cross-checking
rather than a formal pytest suite -- see each phase's own script output
for how its results were confirmed.

## Project structure

```
simulator.py              Phase 3 -- the core network model every other phase builds on
tests/                     Automated tests for Phases 3, 10, 11, 12
emulation/                 Phase 4 -- Mininet topology, real tc-shaped measurements, comparison vs. simulator.py
db/                        Phase 5 -- MySQL schema, ORM models, load pipeline
dataset/                   Phase 6 -- per-minute dataset builder + its documentation card
preprocessing/             Phase 7 -- cleaning, feature engineering, train/val/test split
training/                  Phase 8 -- baseline + XGBoost training, versioning, feature importance
performance/               Phase 9 -- forecast -> capacity-equation performance estimates
digital_twin/              Phase 10-12 -- the twin itself, what-if engine, optimizer
models/                    Trained model artifacts + model_registry.json (generated, not hand-edited)
Plan.txt, handover.md       The original project specification and handoff notes
```

Generated at runtime, not tracked in git (see `.gitignore`):
`dataset_v1.csv`, `processed_v1.csv`, `phase3_results.csv`,
`dataset_export.csv`, `digital_twin_state.json`, `models/*.joblib`.
`emulation_results.csv` IS tracked -- it's small and is real measured
evidence, not a large regenerable artifact.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

MySQL (only needed for Phase 5):
```bash
sudo mysql -u root < db/schema.sql
```

Mininet (only needed for Phase 4, requires a real Linux kernel with `tc`
qdisc support -- standard on any normal Ubuntu install, not a container):
```bash
sudo apt-get install -y mininet iperf3 bridge-utils
```

## Running everything, in order

```bash
# Phase 3
python3 simulator.py --seed 42 --out phase3_results.csv
pytest tests/test_simulator.py -v

# Phase 4 (needs sudo -- creates real network namespaces)
sudo python3 emulation/run_emulation.py --out emulation_results.csv
python3 emulation/compare_with_simulator.py --in emulation_results.csv
sudo mn -c   # cleanup if a run gets interrupted

# Phase 5
python3 db/load_metrics.py --db-url "mysql+pymysql://digital_twin_user:change_me@localhost/digital_twin" --seed 42 --export dataset_export.csv

# Phase 6
python3 dataset/build_dataset.py --days 7 --seed 42 --out dataset_v1.csv

# Phase 7
python3 preprocessing/preprocess.py --in dataset_v1.csv --out processed_v1.csv

# Phase 8
python3 training/train_models.py --in processed_v1.csv --models-dir models
python3 training/feature_importance.py --models-dir models

# Phase 9
python3 performance/estimate_performance.py --in processed_v1.csv --models-dir models --split test

# Phase 10-12: see digital_twin/run_twin_cycle.py for a worked example
# combining a real forecast with the twin, or import DigitalTwin /
# run_whatif / optimize directly -- see each module's own docstring.

# All automated tests (Phases 3, 10-12)
pytest tests/ -v
```

## Key results (synthetic data plus real Mininet measurements)

- **XGBoost forecasting:** 75.5% lower test-set MAE than a last-value
  baseline (0.0246 Gbps vs. 0.1002 Gbps, 15-minute-ahead traffic forecast)
- **Feature importance:** `users` accounts for ~94% of the model's
  predictive signal -- expected, since traffic demand is defined as a
  near-linear function of user count in this simulator (see "Known
  limitations")
- **What-if example:** in a congested scenario, going from 2 to 4 UPFs
  drops predicted packet loss from ~92.6% to ~25.1% at the same traffic level
- **Optimizer example:** for a fixed traffic/bandwidth scenario, the
  optimization engine correctly refuses to recommend a configuration when
  none satisfies the constraints (bandwidth itself was the limiting
  factor, not UPF count) -- rather than inventing one
- **Mininet emulation (Phase 4), real measured packets:** `simulator.py`
  assumes throughput hits exactly 100% of configured bandwidth, with no
  overhead. Real measurements showed actual efficiency ranging from 95%
  (light load) down to as low as 21% under combined delay + bandwidth
  constraints -- a real, measured gap, not a hypothetical one, caused by
  TCP's bandwidth-delay-product behavior, which `simulator.py`'s formulas
  don't model at all

## Known limitations (stated here deliberately, not hidden)

- **Most data is still synthetic.** Phase 4 added one real, small-scale
  emulated data source (`emulation/`), but Phases 5-9's forecasting
  pipeline still trains entirely on `simulator.py`'s own generated data --
  no public dataset or large-scale real network trace is mixed in.
- **`estimated_latency_ms` and `packet_loss_percent` (simulator.py) are
  still uncalibrated formulas**, not measurements, for the forecasting
  pipeline specifically. Phase 4 measured real latency/loss/throughput
  for a small set of scenarios and found a concrete gap (see "Key
  results" above) -- but that comparison hasn't been fed back into
  calibrating the simulator's formulas themselves, nor into retraining
  the XGBoost model.
- **No CPU/memory model.** The optimizer substitutes `capacity_use_percent`
  for "CPU utilization" where the Plan's example constraints mention it --
  documented in `digital_twin/optimizer.py`.
- **Because traffic demand = users x a fixed constant**, the trained model
  has little else to learn from -- a richer, noisier traffic generator
  (via a larger Mininet deployment or real traffic traces) would likely
  surface more complex feature dependencies than the current ~94%-on-users
  result shows.
- **Phase 4's topology is small** (up to 3 hosts, one switch, one server)
  and applies delay/loss on both the host-side and server-side links, so
  measured round-trip latency/loss are roughly double the single
  configured value per hop -- a real experimental-design detail, not a bug,
  documented in `emulation/run_emulation.py`.
