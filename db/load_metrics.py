"""
Phase 5 pipeline: Simulator -> Metric collector -> Data validation -> MySQL
-> Dataset export (Plan.txt, Phase 5).

Usage:
    python db/load_metrics.py --db-url mysql+pymysql://digital_twin_user:change_me@localhost/digital_twin
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # for simulator.py
sys.path.insert(0, str(Path(__file__).resolve().parent))         # for models.py

from simulator import SCENARIOS, run_simulation
from models import Base, NetworkMetric, SimulationRun, get_engine, get_session


def validate_row(row):
    """Range checks before a row is trusted into MySQL (Plan.txt's
    'Validate numeric ranges' rule under Phase 5 Data rules)."""
    assert row["users"] >= 0, "users must be >= 0"
    assert row["offered_load_percent"] >= 0, "offered_load_percent must be >= 0"
    assert 0 <= row["packet_loss_percent"] <= 100, "packet_loss_percent out of range"
    assert 0 <= row["unserved_demand_percent"] <= 100, "unserved_demand_percent out of range"
    assert row["throughput_mbps"] <= row["bottleneck_capacity_mbps"] + 1e-6, \
        "throughput cannot exceed bottleneck capacity"


def load_run_into_mysql(session, run_id, duration_hours, seed, jitter_pct, results):
    session.add(SimulationRun(
        run_id=run_id,
        created_at=datetime.now(timezone.utc),
        duration_hours=duration_hours,
        random_seed=seed,
        jitter_pct=jitter_pct,
    ))

    for row in results:
        validate_row(row)
        session.add(NetworkMetric(
            run_id=row["run_id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            scenario=row["scenario"],
            hour=row["hour"],
            users=row["users"],
            upf_instances=row["upf_instances"],
            bandwidth_mbps=row["bandwidth_mbps"],
            offered_traffic_mbps=row["offered_traffic_mbps"],
            throughput_mbps=row["throughput_mbps"],
            bottleneck_capacity_mbps=row["bottleneck_capacity_mbps"],
            offered_load_percent=row["offered_load_percent"],
            capacity_use_percent=row["capacity_use_percent"],
            estimated_latency_ms=row["estimated_latency_ms"],
            unserved_demand_percent=row["unserved_demand_percent"],
            packet_loss_percent=row["packet_loss_percent"],
        ))
    session.commit()


def export_dataset(engine, out_path):
    import pandas as pd
    df = pd.read_sql("SELECT * FROM network_metrics ORDER BY run_id, scenario, hour", engine)
    df.to_csv(out_path, index=False)
    return len(df)


def main():
    parser = argparse.ArgumentParser(description="Phase 5: simulate, validate, store in MySQL, export dataset CSV")
    parser.add_argument("--duration", type=int, default=24)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--jitter", type=float, default=0.05)
    parser.add_argument("--db-url", type=str,
                         default="mysql+pymysql://digital_twin_user:change_me@localhost/digital_twin",
                         help="SQLAlchemy MySQL URL. Override this, don't hardcode real credentials.")
    parser.add_argument("--export", type=str, default="dataset_export.csv")
    args = parser.parse_args()

    engine = get_engine(args.db_url)
    Base.metadata.create_all(engine)  # no-op if schema.sql was already applied
    session = get_session(engine)

    run_id, results = run_simulation(SCENARIOS, args.duration, args.seed, args.jitter)
    load_run_into_mysql(session, run_id, args.duration, args.seed, args.jitter, results)
    print(f"Inserted run {run_id}: {len(results)} rows into MySQL")

    n = export_dataset(engine, args.export)
    print(f"Exported {n} rows to {args.export}")


if __name__ == "__main__":
    main()
