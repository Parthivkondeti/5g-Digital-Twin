"""
Phase 13: FastAPI backend.

Connects a frontend (Phase 14, not yet built) to the simulator, the
Digital Twin, the trained ML model, the optimizer, and MySQL -- all of
which already exist and were tested independently in Phases 3-12. This
file does not reimplement any of that logic; it's a thin HTTP layer over
code that was already proven correct.

Run locally with:
    uvicorn api.main:app --reload

Configuration (environment variables, all optional, sensible defaults):
    STATE_FILE            digital_twin_state.json
    MODELS_DIR            models
    PROCESSED_DATA_PATH   processed_v1.csv
    DB_URL                mysql+pymysql://digital_twin_user:change_me@localhost/digital_twin
"""

import os
import sys
import uuid
from pathlib import Path
from typing import Optional

import pandas as pd
import time

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.auth import require_api_key
from api.schemas import ObserveRequest, OptimizationRequest, PredictionRequest, ScenarioRequest
from db.models import NetworkMetric, get_engine, get_session
from digital_twin.optimizer import OptimizationConstraints, optimize
from digital_twin.twin import DigitalTwin
from digital_twin.whatif_engine import ScenarioParams, run_whatif
from performance.estimate_performance import build_feature_matrix, load_model

STATE_FILE = os.environ.get("STATE_FILE", "digital_twin_state.json")
MODELS_DIR = os.environ.get("MODELS_DIR", "models")
PROCESSED_DATA_PATH = os.environ.get("PROCESSED_DATA_PATH", "processed_v1.csv")
DB_URL = os.environ.get(
    "DB_URL", "mysql+pymysql://digital_twin_user:change_me@localhost/digital_twin"
)
RECOMMENDATIONS_FILE = os.environ.get("RECOMMENDATIONS_FILE", "last_recommendation.json")

app = FastAPI(title="5G Digital Twin API", version="1.0")

# Phase 14's dashboard runs on a different port (Vite's dev server, typically
# :5173) than this API (:8000), so the browser needs explicit CORS
# permission to call it. Local-dev origins only -- tighten this before
# deploying anywhere reachable beyond your own machine.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Phase 15/17: real Prometheus instrumentation, not a placeholder ---
# Two metrics: how many requests each endpoint got (by path and status
# code), and how long they took. This is genuinely scraped by the
# Prometheus container in docker-compose.yml -- not a decorative endpoint
# with nothing behind it. Dashboards for this (Phase 17) aren't built yet;
# the data they'd read from is real as of this phase.
REQUEST_COUNT = Counter(
    "digital_twin_api_requests_total", "Total API requests", ["path", "method", "status_code"]
)
REQUEST_LATENCY = Histogram(
    "digital_twin_api_request_duration_seconds", "Request duration in seconds", ["path"]
)

# --- Phase 17: domain-level gauges, not just generic HTTP instrumentation ---
# These track the twin's actual network state and the optimizer's last
# decision, so the Grafana dashboard can show "what is the network doing"
# rather than only "how is the API performing."
NETWORK_PACKET_LOSS_PERCENT = Gauge(
    "digital_twin_network_packet_loss_percent", "Most recently observed/forecasted packet loss (%)"
)
NETWORK_LATENCY_MS = Gauge(
    "digital_twin_network_latency_ms", "Most recently observed/forecasted estimated latency (ms)"
)
NETWORK_THROUGHPUT_GBPS = Gauge(
    "digital_twin_network_throughput_gbps", "Most recently observed/forecasted throughput (Gbps)"
)
NETWORK_UPF_INSTANCES = Gauge(
    "digital_twin_network_upf_instances", "Most recently observed UPF instance count"
)
OPTIMIZER_RECOMMENDED_UPFS = Gauge(
    "digital_twin_optimizer_recommended_upfs", "UPF count recommended by the most recent optimization run"
)
OPTIMIZER_FEASIBLE = Gauge(
    "digital_twin_optimizer_feasible", "1 if the most recent optimization run found a feasible configuration, else 0"
)


def _record_network_state(state) -> None:
    """Push a NetworkState's fields into the domain gauges above. Called
    from every endpoint that produces a fresh state (observe, predictions)
    so the gauges always reflect the twin's latest known reading."""
    NETWORK_PACKET_LOSS_PERCENT.set(state.packet_loss_percent)
    NETWORK_LATENCY_MS.set(state.latency_ms)
    NETWORK_THROUGHPUT_GBPS.set(state.throughput_gbps)
    NETWORK_UPF_INSTANCES.set(state.upf_instances)


@app.middleware("http")
async def track_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start
    path = request.url.path
    REQUEST_COUNT.labels(path=path, method=request.method, status_code=response.status_code).inc()
    REQUEST_LATENCY.labels(path=path).observe(duration)
    return response


@app.get("/metrics")
async def prometheus_metrics():
    """Prometheus scrape endpoint -- distinct from /api/v1/metrics, which
    is this project's own MySQL-backed historical data endpoint. Naming
    collision avoided on purpose: Prometheus convention expects /metrics
    at the root."""
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def get_twin() -> DigitalTwin:
    """A fresh DigitalTwin wrapper per request, backed by the same
    persisted state file every time -- so state is consistent across
    requests without needing a long-lived global object."""
    return DigitalTwin(state_file=STATE_FILE)


def get_db_engine():
    """Separated into its own function so tests can override it with an
    in-memory database instead of requiring a real MySQL connection."""
    return get_engine(DB_URL)


def require_observed_state(twin: DigitalTwin) -> None:
    if not twin.history:
        raise HTTPException(
            status_code=400,
            detail="No observed state yet. Call POST /api/v1/network/observe "
                   "or POST /api/v1/predictions first to seed the twin with a state.",
        )


# ---------------------------------------------------------------------------
# GET /api/v1/health
# ---------------------------------------------------------------------------

@app.get("/api/v1/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# GET /api/v1/network/current
# ---------------------------------------------------------------------------

@app.get("/api/v1/network/current")
async def network_current(twin: DigitalTwin = Depends(get_twin)):
    require_observed_state(twin)
    return twin.latest().to_dict()


@app.post("/api/v1/network/observe", dependencies=[Depends(require_api_key)])
async def network_observe(body: ObserveRequest, twin: DigitalTwin = Depends(get_twin)):
    """Not in Plan.txt's suggested table, but needed: there has to be some
    way to seed the twin's first observed state over HTTP, matching
    twin.update_from_simulator() (Phase 10)."""
    state = twin.update_from_simulator(users=body.users, bandwidth_mbps=body.bandwidth_mbps, upfs=body.upfs)
    _record_network_state(state)
    return state.to_dict()


# ---------------------------------------------------------------------------
# GET /api/v1/metrics  -- historical metrics from MySQL (Phase 5)
# ---------------------------------------------------------------------------

@app.get("/api/v1/metrics")
async def metrics(
    scenario: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    engine=Depends(get_db_engine),
):
    try:
        session = get_session(engine)
        query = session.query(NetworkMetric)
        if scenario is not None:
            query = query.filter(NetworkMetric.scenario == scenario)  # parameterized by SQLAlchemy, never string-built
        rows = query.order_by(NetworkMetric.timestamp.desc()).limit(limit).all()
        session.close()
    except SQLAlchemyError as e:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {e}")

    return [
        {
            "run_id": r.run_id, "timestamp": r.timestamp.isoformat(), "scenario": r.scenario,
            "hour": r.hour, "users": r.users, "upf_instances": r.upf_instances,
            "bandwidth_mbps": r.bandwidth_mbps, "throughput_mbps": r.throughput_mbps,
            "estimated_latency_ms": r.estimated_latency_ms,
            "unserved_demand_percent": r.unserved_demand_percent,
            "packet_loss_percent": r.packet_loss_percent,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# POST /api/v1/predictions  -- generate a forecast (Phase 8 model)
# ---------------------------------------------------------------------------

@app.post("/api/v1/predictions")
async def predictions(body: PredictionRequest, twin: DigitalTwin = Depends(get_twin)):
    if not Path(PROCESSED_DATA_PATH).exists():
        raise HTTPException(status_code=503, detail=f"{PROCESSED_DATA_PATH} not found on the server.")

    def _run():
        df = pd.read_csv(PROCESSED_DATA_PATH)
        scenario_rows = df[df["scenario"] == body.scenario].sort_values("timestamp")
        if scenario_rows.empty:
            return None
        latest_row = scenario_rows.iloc[-1]

        observed = twin.update_from_simulator(
            users=int(latest_row["users"]),
            bandwidth_mbps=latest_row["bandwidth_gbps"] * 1000,
            upfs=int(latest_row["upf_instances"]),
            timestamp=latest_row["timestamp"],
        )

        model, feature_names = load_model(MODELS_DIR)
        X = build_feature_matrix(pd.DataFrame([latest_row]), feature_names)
        predicted_traffic_gbps = float(model.predict(X)[0])

        forecast = twin.record_forecast(
            predicted_traffic_gbps=predicted_traffic_gbps,
            model_version="xgb_current",
            horizon_minutes=15,
        )
        return observed, forecast

    result = await run_in_threadpool(_run)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No data found for scenario '{body.scenario}'")
    observed, forecast = result
    _record_network_state(observed)
    return {"observed": observed.to_dict(), "forecast": forecast.to_dict()}


# ---------------------------------------------------------------------------
# POST /api/v1/scenarios  -- run a what-if (Phase 11)
# ---------------------------------------------------------------------------

@app.post("/api/v1/scenarios")
async def create_scenario(body: ScenarioRequest, twin: DigitalTwin = Depends(get_twin)):
    require_observed_state(twin)
    baseline = twin.latest()

    upf_delta = 0
    if body.upf_instances is not None:
        upf_delta = body.upf_instances - baseline.upf_instances

    params = ScenarioParams(
        users_delta_pct=(body.users_multiplier - 1) * 100,
        traffic_delta_pct=(body.traffic_multiplier - 1) * 100,
        bandwidth_delta_pct=(body.bandwidth_multiplier - 1) * 100,
        upf_delta=upf_delta,
    )

    scenario_id = f"scenario_{uuid.uuid4().hex[:12]}"
    state = await run_in_threadpool(
        run_whatif, twin, scenario_id, params, horizon_minutes=body.forecast_horizon_minutes
    )
    return {"id": scenario_id, **state.to_dict()}


@app.get("/api/v1/scenarios/{scenario_id}")
async def get_scenario(scenario_id: str, twin: DigitalTwin = Depends(get_twin)):
    if scenario_id not in twin.scenarios:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found")
    return {"id": scenario_id, **twin.scenarios[scenario_id].to_dict()}


# ---------------------------------------------------------------------------
# POST /api/v1/optimizations  -- find the best configuration (Phase 12)
# ---------------------------------------------------------------------------

@app.post("/api/v1/optimizations")
async def create_optimization(body: OptimizationRequest, twin: DigitalTwin = Depends(get_twin)):
    traffic_mbps = body.traffic_mbps
    bandwidth_mbps = body.bandwidth_mbps
    if traffic_mbps is None or bandwidth_mbps is None:
        require_observed_state(twin)
        baseline = twin.latest()
        if traffic_mbps is None:
            traffic_mbps = baseline.traffic_gbps * 1000
        if bandwidth_mbps is None:
            bandwidth_mbps = baseline.bandwidth_gbps * 1000

    constraints = OptimizationConstraints(
        max_latency_ms=body.max_latency_ms,
        max_packet_loss_percent=body.max_packet_loss_percent,
        max_unserved_demand_percent=body.max_unserved_demand_percent,
        max_capacity_use_percent=body.max_capacity_use_percent,
        min_upfs=body.min_upfs,
        max_upfs=body.max_upfs,
    )

    result = await run_in_threadpool(optimize, traffic_mbps, bandwidth_mbps, constraints)

    response = {
        "feasible": result["feasible"],
        "message": result["message"],
        "recommendation": result["recommendation"].__dict__ if result["recommendation"] else None,
        "all_candidates": [c.__dict__ for c in result["all_candidates"]],
    }
    OPTIMIZER_FEASIBLE.set(1 if result["feasible"] else 0)
    if result["recommendation"] is not None:
        OPTIMIZER_RECOMMENDED_UPFS.set(result["recommendation"].upfs)
    Path(RECOMMENDATIONS_FILE).write_text(__import__("json").dumps(response, indent=2))
    return response


@app.get("/api/v1/recommendations")
async def get_recommendations():
    path = Path(RECOMMENDATIONS_FILE)
    if not path.exists():
        raise HTTPException(status_code=404, detail="No optimization has been run yet.")
    import json
    return json.loads(path.read_text())


# ---------------------------------------------------------------------------
# GET /api/v1/models  -- model versions and evaluation metrics (Phase 8)
# ---------------------------------------------------------------------------

@app.get("/api/v1/models")
async def models():
    registry_path = Path(MODELS_DIR) / "model_registry.json"
    if not registry_path.exists():
        raise HTTPException(status_code=404, detail="No model registry found. Train a model first.")
    import json
    return json.loads(registry_path.read_text())
