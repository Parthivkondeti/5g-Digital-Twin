# AI-Driven Digital Twin for 5G Network Resource Optimization

Final-year project (B.Tech CSE, JNTU Hyderabad, IDDMP program). A
software prototype that simulates 5G network behavior, forecasts traffic
with XGBoost, evaluates the consequences of different resource
configurations, and automatically recommends a configuration. It does
not connect to or control any live telecom network -- everything here is
simulation, emulation, and (as of the real-data integration below)
real captured traffic data.

## Status

| Phase | What it is | Status |
|---|---|---|
| 1 | Problem definition and research | done |
| 2 | Repository and development setup | done |
| 3 | Build the network model | **done** -- `simulator.py`, 10/10 tests passing |
| 4 | Mininet network emulation | **done** -- `emulation/`, real tc-shaped topology, measured a genuine gap vs. the simulator's assumptions |
| 5 | MySQL data pipeline | **done** -- `db/` |
| 6 | Dataset design and preparation | **done** -- `dataset/`, see `dataset/DATASET_CARD.md` |
| 7 | Preprocessing and feature engineering | **done** -- `preprocessing/` |
| 8 | Train and evaluate ML models | **done** -- `training/`, XGBoost beats baseline by ~75% MAE |
| 9 | Predict future network performance | **done** -- `performance/` |
| 10 | Implement the Digital Twin | **done** -- `digital_twin/twin.py`, 10/10 tests passing |
| 11 | What-if simulation engine | **done** -- `digital_twin/whatif_engine.py`, 12/12 tests passing |
| 12 | Optimization engine | **done** -- `digital_twin/optimizer.py`, 9/9 tests passing |
| 13 | FastAPI backend | **done** -- `api/`, 18/18 tests passing |
| 14 | React dashboard | **done** -- `frontend/` |
| 15 | Docker and local deployment | **done** -- `docker-compose.yml`, backend/frontend/MySQL/Prometheus/Grafana |
| 16 | Kubernetes deployment | not started |
| 17 | Prometheus and Grafana dashboards | partially done -- real `/metrics` instrumentation exists (Phase 15); dashboards not yet built |
| 18 | CI/CD with GitHub Actions | not started |
| 19 | Testing and scientific validation | partially covered by the automated test suite below |
| 20 | Documentation and final demonstration | in progress -- this README, `dataset/DATASET_CARD.md` |

**59/59 automated tests passing** (`pytest tests/ -v`).

## Project structure

```
simulator.py              Phase 3 -- the core network model every other phase builds on
tests/                     Automated tests for every phase below
emulation/                 Phase 4 -- Mininet topology, real tc-shaped measurements, comparison vs. simulator.py
db/                        Phase 5 -- MySQL schema, ORM models, load pipeline
dataset/                   Phase 6 -- per-minute dataset builder + its documentation card
preprocessing/             Phase 7 -- cleaning, feature engineering, train/val/test split
training/                  Phase 8 -- baseline + XGBoost training, versioning, feature importance
performance/               Phase 9 -- forecast -> capacity-equation performance estimates
digital_twin/              Phase 10-12 -- the twin itself, what-if engine, optimizer
api/                        Phase 13 -- FastAPI backend
frontend/                   Phase 14 -- React dashboard
live/                        Continuous ingestion of real traffic data into the twin
docker-compose.yml, Dockerfile.backend, docker/   Phase 15 -- containerized deployment
models/                    Trained model artifacts + model_registry.json (generated, not hand-edited)
```

Generated at runtime, not tracked in git (see `.gitignore`):
`dataset_v1.csv`, `processed_v1.csv`, `phase3_results.csv`,
`dataset_export.csv`, `digital_twin_state.json`, `models/*.joblib`,
`.env`, `last_recommendation.json`.
`emulation_results.csv` IS tracked -- it's small and is real measured
evidence, not a large regenerable artifact.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

MySQL (only needed if not using Docker):
```bash
sudo mysql -u root < db/schema.sql
```

Mininet (only needed for Phase 4, requires a real Linux kernel with `tc`
qdisc support -- standard on any normal Ubuntu install, not a container):
```bash
sudo apt-get install -y mininet iperf3 bridge-utils
```

## Running everything

**Option A -- Docker (recommended, runs the full stack at once):**
```bash
cp .env.example .env   # edit the passwords inside
docker compose up --build
```
Dashboard: `http://localhost:3000` -- API docs: `http://localhost:8000/docs`
Prometheus: `http://localhost:9090` -- Grafana: `http://localhost:3001`

**Option B -- run each phase manually:**
```bash
# Phase 3
python3 simulator.py --seed 42 --out phase3_results.csv
pytest tests/test_simulator.py -v

# Phase 4 (needs sudo -- creates real network namespaces)
sudo python3 emulation/run_emulation.py --out emulation_results.csv
python3 emulation/compare_with_simulator.py --in emulation_results.csv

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

# Phase 13 (API)
uvicorn api.main:app --reload

# Phase 14 (dashboard, needs the API running separately)
cd frontend && npm install && npm run dev

# All automated tests
pytest tests/ -v
```

## Continuous real-data ingestion (`live/`)

There is no live 5G network anywhere in this project. `live/ingest.py`
replays a real traffic dataset into the twin on a timer, as if it were
arriving continuously -- the standard, honest way to simulate "live"
ingestion when no real-time infrastructure exists. Real-data integration
(blending or replacing the synthetic training data) is in progress.

## Key results

- **XGBoost forecasting:** 75.5% lower test-set MAE than a last-value
  baseline (0.0246 Gbps vs. 0.1002 Gbps, 15-minute-ahead traffic forecast)
- **Feature importance:** `users` accounts for ~94% of the model's
  predictive signal -- expected, since traffic demand is defined as a
  near-linear function of user count in the synthetic simulator
- **What-if example:** in a congested scenario, going from 2 to 4 UPFs
  drops predicted packet loss from ~92.6% to ~25.1% at the same traffic level
- **Optimizer example:** correctly refuses to recommend a configuration
  when none satisfies the constraints (bandwidth itself was the limiting
  factor, not UPF count) -- rather than inventing one
- **Mininet emulation, real measured packets:** the simulator assumes
  100% bandwidth efficiency; real measurements showed actual efficiency
  ranging from 95% (light load) down to 21% under combined delay +
  bandwidth constraints -- a real, measured gap caused by TCP's
  bandwidth-delay-product behavior

## Known limitations (stated here deliberately, not hidden)

- **Most ML training data is still synthetic**, generated by
  `simulator.py`'s own formulas. Phase 4 added one small real emulated
  data source; real-dataset integration into training is in progress
  (see `live/`).
- **Latency formula is M/M/1 queueing theory** (`T = Ts / (1 - rho)`,
  the standard single-server queueing result), a real, citable model --
  but `BASELINE_SERVICE_TIME_MS` is still an assumed constant, not a
  measured value.
- **No CPU/memory model.** The optimizer substitutes `capacity_use_percent`
  for "CPU utilization" -- documented in `digital_twin/optimizer.py`.
- **Because traffic demand = users x a fixed constant**, the trained model
  has little else to learn from with purely synthetic data -- this is
  exactly what real-dataset integration (`live/`) is intended to address.
- **Mininet's topology is small** (up to 3 hosts, one switch, one server)
  and applies delay/loss on both the host-side and server-side links, so
  measured round-trip latency/loss are roughly double the single
  configured value per hop -- documented in `emulation/run_emulation.py`.
