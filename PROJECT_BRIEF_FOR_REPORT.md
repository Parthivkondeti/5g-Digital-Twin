# Project Brief — for writing the formal report

This is raw material, not a report draft. Pull from this; don't copy it in verbatim.

## 1. Title & one-line description
**AI-Driven Digital Twin for 5G Network Resource Optimization**
A software prototype that simulates 5G network behavior, forecasts traffic demand with machine learning, evaluates the consequences of different resource configurations, and automatically recommends the best one — built as a complete pipeline from physics simulation through a working web dashboard.

## 2. Problem statement (for the Introduction)
Telecom operators must provision network resources (specifically UPFs — User Plane Functions, the components that actually move data traffic) to handle variable demand. Over-provisioning wastes money; under-provisioning causes congestion, dropped packets, and high latency. This project builds a "digital twin" — a software model of the network — that can forecast upcoming demand and test hypothetical resource configurations *before* committing to them in the real world.

## 3. What was actually built — phase by phase

| # | Phase | What it does | Status |
|---|---|---|---|
| 3 | Network simulator | Hand-built physics model: given user count, bandwidth, and UPF count, computes offered traffic, throughput, latency, packet loss, across 8 traffic scenarios (low load, daily peak, burst, congestion, etc.) | Done, 10 automated tests |
| 4 | Mininet emulation | Real virtual network (hosts→switch→server) using actual Linux networking, real `iperf3`/`ping` measurements, compared against the simulator's assumptions | Done |
| 5 | MySQL pipeline | Stores simulation runs and metrics in a relational database with a validated schema | Done |
| 6 | ML dataset | Builds an 80,000-row, per-minute synthetic dataset with a leakage-safe "15 minutes ahead" forecasting target | Done |
| 7 | Preprocessing | Cleans data, engineers time/lag features, splits chronologically (not randomly) into train/validation/test | Done |
| 8 | ML training | Trains XGBoost regression vs. a naive baseline; versions every model trained | Done |
| 9 | Performance prediction | Feeds the traffic forecast through capacity equations to predict resulting latency/packet loss | Done |
| 10 | Digital Twin core | Tracks network state over time, with isolated "what-if" sandboxing (hypothetical scenarios never alter the real recorded state) | Done, 10 tests |
| 11 | What-if engine | Lets you test: more/fewer users, more/less traffic, more/less bandwidth, add/remove UPFs, bigger/smaller UPFs, temporary traffic bursts | Done, 12 tests |
| 12 | Optimization engine | Automatically searches UPF configurations and recommends the cheapest one that meets your latency/packet-loss targets — or honestly reports "no feasible configuration" rather than guessing | Done, 9 tests |
| 13 | REST API | FastAPI backend exposing all of the above over HTTP, with input validation and error handling | Done, 18 tests |
| 14 | Web dashboard | React frontend: network overview, topology diagram, traffic forecast chart, what-if simulator, optimization results | Done |
| 15 | Deployment | Full Docker Compose stack: frontend, backend, MySQL, Prometheus, Grafana, with health checks and persistent storage | Done |
| 16 | Kubernetes deployment | Kustomize-managed manifests for the full stack (MySQL, backend, frontend, Prometheus, Grafana) plus a one-shot training `Job` that decouples retraining from the API server | Done — reviewed for correctness, not yet applied against a live cluster (no cluster in the build environment) |
| 17 | Prometheus & Grafana dashboards | Added domain-level gauges (packet loss, latency, throughput, UPF counts, optimizer feasibility/recommendation) alongside the existing HTTP metrics; two provisioned Grafana dashboards | Done |
| 18 | CI/CD | GitHub Actions workflow: backend tests, frontend production build, both Docker images, on every push/PR | Done |
| 19 | Formal validation | Strategy comparison (fixed vs. threshold-reactive vs. predictive) now repeated across 5 independent random seeds, reporting mean ± standard deviation instead of a single run | Done |
| 20 | Final docs | This report, `README.md`, `k8s/README.md`, `validation/VALIDATION_REPORT.md` | Done |

**59 automated tests, all passing**, across the core simulation/ML/twin/API layers.

## 4. Technology stack (for an Implementation/Tools section)
- **Language:** Python (simulation, ML, backend), JavaScript/React (frontend)
- **ML:** XGBoost regression, scikit-learn, pandas
- **Backend:** FastAPI, SQLAlchemy, Pydantic
- **Database:** MySQL
- **Networking emulation:** Mininet, Open vSwitch/Linux bridging, iperf3
- **Frontend:** React, Vite, React Router
- **Deployment:** Docker, Docker Compose, Kubernetes (Kustomize-managed manifests), nginx, Prometheus, Grafana
- **CI/CD:** GitHub Actions (automated tests, frontend build, Docker image builds on every push/PR)
- **Testing:** pytest (59 tests), FastAPI TestClient

## 5. Key quantitative results (for a Results section — use these real numbers)
- **Forecasting accuracy:** XGBoost achieves a Mean Absolute Error of 0.0246 Gbps on held-out test data, a **75.5% improvement** over a naive last-value baseline (0.1002 Gbps MAE)
- **Feature importance:** current user count explains ~94% of the model's predictive power (explainable: in the synthetic training data, traffic demand is mathematically defined as proportional to user count)
- **What-if example:** in a congested scenario, increasing from 2 to 4 UPFs reduced predicted packet loss from 92.6% to 25.1%
- **Real-world validation (Mininet):** the simulator assumes 100% bandwidth efficiency (no overhead); real measured network tests showed actual efficiency ranging from 95% (light load) down to 21% under combined delay and bandwidth constraints — a measured, quantified gap between the theoretical model and real network behavior, caused by TCP's bandwidth-delay-product effect
- **Optimizer correctness:** when tested against a genuinely over-constrained scenario (bandwidth itself below demand), the optimizer correctly reported no feasible configuration exists, rather than recommending something that wouldn't actually work
- **Allocation strategy comparison, validated across 5 independent random seeds** (not a single run): predictive optimization achieves **13.08% ± 0.11** worst-case packet loss, vs. 17.12% ± 0.70 for threshold-reactive scaling and 92.60% ± 0.00 for fixed allocation. Both adaptive strategies cut average packet loss by roughly **8–9x** versus fixed allocation, for about the same average resource cost (~4 UPFs vs. 2). Every strategy's standard deviation across seeds is tiny relative to its mean — the result reproduces consistently, not a one-off lucky dataset draw

## 6. Methodology notes worth including (shows rigor)
- Train/validation/test split is **chronological**, not random — standard practice for time-series forecasting, prevents the model from "seeing the future"
- The 15-minute-ahead forecasting label was built with explicit leakage checks (verified programmatically that no row's label uses information from after its own timestamp)
- The optimizer re-validates its own chosen recommendation independently before returning it, rather than trusting the search process blindly
- Model training is versioned: every retrain is compared against the previous best, and only promoted if it's actually better — not just the most recent

## 7. Known limitations — **include these explicitly; it strengthens the report, doesn't weaken it**
- Most ML training data is synthetic (formula-generated), not captured from a real cellular network — this is standard and disclosed, and Mininet emulation (Phase 4) was specifically used as an independent check against the formulas
- The latency model uses M/M/1 queueing theory (a standard, citable single-server queueing result: *T = Ts / (1 − ρ)*), with an assumed baseline service time rather than a measured one
- No CPU/memory utilization model; a proxy metric (capacity utilization %) is used instead and explicitly labeled as such
- The Kubernetes manifests (Phase 16) were built and reviewed for correctness but not applied against a live cluster — there is no cluster available in the build environment. The backend is also deliberately pinned to a single replica: its state is a single JSON file with no locking, so scaling out would need that state moved into MySQL/Redis first
- No comparison against a real telecom operator's actual provisioning decisions exists (no such ground truth is available for a student project)

## 8. Suggested report structure
1. Introduction & problem statement
2. Literature review / related work (your friend may need to add citations here — M/M/1 queueing theory, XGBoost, digital twin concept in telecom)
3. System architecture (use the phase table above + a diagram of the pipeline: Simulator → Dataset → ML Model → Digital Twin → What-if/Optimizer → API → Dashboard)
4. Implementation details (phase by phase, using section 3 above)
5. Results & evaluation (section 5 above, with the real numbers)
6. Limitations & future work (section 7 above)
7. Conclusion

## 9. For diagrams/figures
- Pipeline flow diagram: Users/Traffic → Simulator → Dataset → Preprocessing → XGBoost Model → Digital Twin State → What-if Engine / Optimizer → API → Dashboard
- The "congestion" scenario before/after chart (2 UPFs vs 4 UPFs packet loss)
- A screenshot of the dashboard's Optimization screen showing the candidate table
- The feature importance bar chart (`training/feature_importance.py` output)
