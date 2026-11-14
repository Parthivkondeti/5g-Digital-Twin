"""
Phase 6: Dataset design and preparation.

Builds a per-minute synthetic dataset for the 15-minute-ahead traffic
forecasting task (XGBoost regression vs. a last-value/seasonal-naive
baseline -- see Plan.txt Phase 6 and HANDOFF.md's "Fixed ML decision").

Why this is a separate generator from simulator.py's run_simulation():
Phase 3/5 use hourly steps, which is enough to validate scenario behavior
and exercise the MySQL pipeline. Phase 6 explicitly needs finer resolution
("several days of simulated time at one-minute intervals" -- Plan.txt),
because a 15-minutes-ahead target sampled every minute can't be built from
hourly data at all. This script reuses simulate_hour() and SCENARIOS from
simulator.py (it's a per-step physics function, not actually hour-specific)
but drives it minute-by-minute instead.

Known, documented limitation: Plan.txt's minimum feature schema also lists
active_sessions, cpu_percent and memory_percent. None of those are modeled
anywhere in this project, so they're left out of this dataset rather than
filled with invented numbers -- same reasoning as Phase 5's schema.sql.

This version is synthetic-only. Plan.txt's "hybrid dataset" option (public
traffic data + Mininet emulation measurements) isn't included: no public
dataset has been sourced, and Phase 4 (Mininet) was explicitly skipped.
"""

import argparse
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from simulator import SCENARIOS, simulate_hour, HOURS_IN_DAY

MINUTES_PER_HOUR = 60
DATASET_VERSION = "v1"
FORECAST_HORIZON_MINUTES = 15


def interpolate_minute_users(hourly_users, minute_of_day, rng, jitter_pct=0.02):
    """Linearly interpolate between consecutive hourly baseline values to
    get a per-minute user count, then add small jitter.

    minute_of_day wraps via % so this works for any number of simulated
    days -- day 2's minute 0 behaves like day 1's minute 0, plus jitter.
    """
    hour = (minute_of_day // MINUTES_PER_HOUR) % HOURS_IN_DAY
    next_hour = (hour + 1) % HOURS_IN_DAY
    frac = (minute_of_day % MINUTES_PER_HOUR) / MINUTES_PER_HOUR

    u0 = hourly_users[hour]
    u1 = hourly_users[next_hour]
    base = u0 + (u1 - u0) * frac

    delta = base * jitter_pct
    noisy = base + rng.uniform(-delta, delta)
    return max(0, round(noisy))


def build_scenario_series(scenario, days, seed, jitter_pct=0.02):
    rng = random.Random(seed)
    total_minutes = days * HOURS_IN_DAY * MINUTES_PER_HOUR
    start_time = datetime.now(timezone.utc).replace(second=0, microsecond=0)

    rows = []
    for minute_of_run in range(total_minutes):
        minute_of_day = minute_of_run % (HOURS_IN_DAY * MINUTES_PER_HOUR)
        users = interpolate_minute_users(
            scenario["users_by_hour"], minute_of_day, rng, jitter_pct
        )
        metrics = simulate_hour(users, scenario["bandwidth_mbps"], scenario["upfs"])
        rows.append({
            "timestamp": (start_time + timedelta(minutes=minute_of_run)).isoformat(),
            "scenario": scenario["name"],
            "users": users,
            "upf_instances": scenario["upfs"],
            "bandwidth_gbps": round(scenario["bandwidth_mbps"] / 1000, 3),
            "traffic_gbps": round(metrics["offered_traffic_mbps"] / 1000, 4),
            "throughput_gbps": round(metrics["throughput_mbps"] / 1000, 4),
            "latency_ms": metrics["estimated_latency_ms"],
            "packet_loss_pct": metrics["packet_loss_percent"],
            "unserved_demand_pct": metrics["unserved_demand_percent"],
        })
    return rows


def add_forecast_target(df, horizon_minutes=FORECAST_HORIZON_MINUTES):
    """target_t = traffic_gbps at t + horizon_minutes.

    Grouped by scenario so one scenario's series never leaks into another's
    target, and built purely from future values of the target column itself
    -- no feature at time t is allowed to see anything after t. Rows at the
    tail of each scenario (where t+15min doesn't exist yet) are dropped,
    since there's no real target for them -- matches Plan.txt's "the model
    must not see information from the future" requirement.
    """
    df = df.sort_values(["scenario", "timestamp"]).reset_index(drop=True)
    df["target_traffic_gbps_t_plus_15m"] = (
        df.groupby("scenario")["traffic_gbps"].shift(-horizon_minutes)
    )
    total_rows = len(df)
    df = df.dropna(subset=["target_traffic_gbps_t_plus_15m"]).reset_index(drop=True)
    dropped = total_rows - len(df)
    return df, dropped


def main():
    parser = argparse.ArgumentParser(description="Phase 6: build a per-minute forecasting dataset")
    parser.add_argument("--days", type=int, default=7, help="Simulated days per scenario (default: 7)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--jitter", type=float, default=0.02, help="Per-minute jitter, default +/-2%%")
    parser.add_argument("--out", type=str, default="dataset_v1.csv")
    args = parser.parse_args()

    all_rows = []
    for scenario in SCENARIOS:
        all_rows.extend(build_scenario_series(scenario, args.days, args.seed, args.jitter))

    df = pd.DataFrame(all_rows)
    total_generated = len(df)
    df, dropped = add_forecast_target(df)
    df.to_csv(args.out, index=False)

    print(f"Scenarios: {len(SCENARIOS)}, days each: {args.days}, minutes/day: {HOURS_IN_DAY * MINUTES_PER_HOUR}")
    print(f"Rows generated: {total_generated}")
    print(f"Dropped {dropped} tail rows with no {FORECAST_HORIZON_MINUTES}-min-ahead target available")
    print(f"Final dataset: {len(df)} rows -> saved to {args.out} ({DATASET_VERSION})")


if __name__ == "__main__":
    main()
