"""
Phase 13 tests: every endpoint in api/main.py.

Uses FastAPI's TestClient (in-process, no real network needed) and
dependency overrides so these tests need neither a running MySQL server
nor sudo -- an in-memory SQLite engine stands in for MySQL via the same
SQLAlchemy models (db/models.py), and a temp directory stands in for the
real project folder's processed dataset / models / state file.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from xgboost import XGBRegressor

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import api.main as api_main
from api.main import app, get_db_engine, get_twin
from db.models import Base, NetworkMetric, SimulationRun, get_session
from digital_twin.twin import DigitalTwin
from training.train_models import CATEGORICAL_FEATURES, NUMERIC_FEATURES


@pytest.fixture
def client(tmp_path, monkeypatch):
    # --- isolated twin state ---
    state_file = tmp_path / "state.json"
    app.dependency_overrides[get_twin] = lambda: DigitalTwin(state_file=state_file)

    # --- isolated in-memory DB instead of real MySQL ---
    # StaticPool + check_same_thread=False: FastAPI's TestClient can run
    # sync code on a worker thread, and a plain sqlite:///:memory: engine
    # refuses to share its connection across threads by default. This is
    # purely a test-harness detail -- the real app uses a real MySQL URL
    # via pymysql, which has no such restriction.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_db_engine] = lambda: engine

    # --- a tiny, genuinely-trained model + matching processed CSV ---
    feature_names = [c for c in NUMERIC_FEATURES] + ["scenario_test_scenario"]
    import numpy as np
    X_train = pd.DataFrame(
        {name: np.random.rand(20) for name in NUMERIC_FEATURES}
    )
    X_train["scenario_test_scenario"] = 1
    y_train = np.random.rand(20)
    model = XGBRegressor(n_estimators=5, max_depth=2)
    model.fit(X_train[feature_names], y_train)

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    joblib.dump(model, models_dir / "xgb_current.joblib")
    (models_dir / "xgb_current_feature_names.json").write_text(json.dumps(feature_names))
    (models_dir / "model_registry.json").write_text(json.dumps({
        "runs": [{"version": "xgb_v1", "test_mae": 0.05, "test_rmse": 0.07}]
    }))

    processed_csv = tmp_path / "processed_v1.csv"
    row = {name: 0.5 for name in NUMERIC_FEATURES}
    row.update({"scenario": "test_scenario", "timestamp": "2026-01-01T00:00:00+00:00",
                "users": 1000, "upf_instances": 2, "bandwidth_gbps": 5.0})
    pd.DataFrame([row]).to_csv(processed_csv, index=False)

    monkeypatch.setattr(api_main, "PROCESSED_DATA_PATH", str(processed_csv))
    monkeypatch.setattr(api_main, "MODELS_DIR", str(models_dir))
    monkeypatch.setattr(api_main, "RECOMMENDATIONS_FILE", str(tmp_path / "last_recommendation.json"))

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_network_current_404_before_any_observation(client):
    r = client.get("/api/v1/network/current")
    assert r.status_code == 400  # no observed state yet


def test_network_observe_then_current(client):
    r = client.post("/api/v1/network/observe", json={"users": 1000, "bandwidth_mbps": 5000, "upfs": 2})
    assert r.status_code == 200
    assert r.json()["users"] == 1000

    r2 = client.get("/api/v1/network/current")
    assert r2.status_code == 200
    assert r2.json()["users"] == 1000


def test_metrics_empty_db_returns_empty_list(client):
    r = client.get("/api/v1/metrics")
    assert r.status_code == 200
    assert r.json() == []


def test_metrics_returns_inserted_rows(client):
    engine = app.dependency_overrides[get_db_engine]()
    session = get_session(engine)
    ts = datetime(2026, 1, 1, tzinfo=timezone.utc)
    session.add(SimulationRun(run_id="run1", created_at=ts,
                               duration_hours=24, random_seed=42, jitter_pct=0.05))
    # id= given explicitly: SQLite's autoincrement handling for BigInteger
    # primary keys differs from MySQL's BIGINT AUTO_INCREMENT (which
    # schema.sql relies on in production) -- a test-harness detail only.
    session.add(NetworkMetric(
        id=1, run_id="run1", timestamp=ts, scenario="congestion", hour=0,
        users=1000, upf_instances=2, bandwidth_mbps=5000, offered_traffic_mbps=2500,
        throughput_mbps=2000, bottleneck_capacity_mbps=2000, offered_load_percent=125,
        capacity_use_percent=100, estimated_latency_ms=37.5, unserved_demand_percent=20,
        packet_loss_percent=10,
    ))
    session.commit()
    session.close()

    r = client.get("/api/v1/metrics")
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["scenario"] == "congestion"

    r2 = client.get("/api/v1/metrics", params={"scenario": "nonexistent"})
    assert r2.json() == []


def test_predictions_generates_forecast(client):
    r = client.post("/api/v1/predictions", json={"scenario": "test_scenario"})
    assert r.status_code == 200
    body = r.json()
    assert "observed" in body and "forecast" in body
    assert body["forecast"]["source"] == "forecast"
    assert body["forecast"]["prediction"]["model_version"] == "xgb_current"


def test_predictions_unknown_scenario_404(client):
    r = client.post("/api/v1/predictions", json={"scenario": "does_not_exist"})
    assert r.status_code == 404


def test_scenario_rejects_wrong_horizon():
    r = TestClient(app).post("/api/v1/scenarios", json={
        "users_multiplier": 1.5, "bandwidth_multiplier": 0.8,
        "upf_instances": 3, "forecast_horizon_minutes": 30,
    })
    assert r.status_code == 422  # pydantic validation error, caught before reaching the twin


def test_scenario_requires_observed_state_first(client):
    r = client.post("/api/v1/scenarios", json={
        "users_multiplier": 1.5, "bandwidth_multiplier": 0.8, "upf_instances": 3,
    })
    assert r.status_code == 400


def test_scenario_create_and_retrieve(client):
    client.post("/api/v1/network/observe", json={"users": 3000, "bandwidth_mbps": 10000, "upfs": 5})

    r = client.post("/api/v1/scenarios", json={
        "users_multiplier": 1.5, "bandwidth_multiplier": 0.8, "upf_instances": 5,
    })
    assert r.status_code == 200
    scenario_id = r.json()["id"]
    assert r.json()["users"] == 4500  # 3000 * 1.5

    r2 = client.get(f"/api/v1/scenarios/{scenario_id}")
    assert r2.status_code == 200
    assert r2.json()["users"] == 4500


def test_scenario_traffic_multiplier_independent_of_users(client):
    client.post("/api/v1/network/observe", json={"users": 3000, "bandwidth_mbps": 10000, "upfs": 5})

    r = client.post("/api/v1/scenarios", json={"traffic_multiplier": 1.5})
    assert r.status_code == 200
    body = r.json()
    assert body["users"] == 3000  # unchanged -- only traffic was scaled
    # baseline traffic = 3000 users * 2.5 Mbps = 7.5 Gbps -> 1.5x = 11.25 Gbps
    assert body["traffic_gbps"] == pytest.approx(11.25, rel=0.01)


def test_scenario_not_found(client):
    r = client.get("/api/v1/scenarios/does_not_exist")
    assert r.status_code == 404


def test_optimization_requires_observed_state_or_explicit_traffic(client):
    r = client.post("/api/v1/optimizations", json={})
    assert r.status_code == 400


def test_optimization_with_explicit_traffic(client):
    r = client.post("/api/v1/optimizations", json={
        "traffic_mbps": 5000, "bandwidth_mbps": 10000, "max_latency_ms": 100,
    })
    assert r.status_code == 200
    body = r.json()
    assert "feasible" in body and "all_candidates" in body


def test_optimization_invalid_bounds_rejected(client):
    r = client.post("/api/v1/optimizations", json={
        "traffic_mbps": 5000, "bandwidth_mbps": 10000, "min_upfs": 8, "max_upfs": 2,
    })
    assert r.status_code == 422  # min > max caught by the pydantic validator


def test_recommendations_404_before_any_optimization(client):
    r = client.get("/api/v1/recommendations")
    assert r.status_code == 404


def test_recommendations_after_optimization(client):
    client.post("/api/v1/optimizations", json={"traffic_mbps": 5000, "bandwidth_mbps": 10000})
    r = client.get("/api/v1/recommendations")
    assert r.status_code == 200
    assert "recommendation" in r.json()


def test_models_endpoint_returns_registry(client):
    r = client.get("/api/v1/models")
    assert r.status_code == 200
    assert r.json()["runs"][0]["version"] == "xgb_v1"
