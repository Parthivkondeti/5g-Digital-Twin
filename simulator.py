"""
Phase 3 network simulator — AI-Driven Digital Twin for 5G Network Resource
Optimization.

Models a simplified logical pipeline (Plan.txt, Phase 3, Step 1):
    Users/UE -> RAN -> AMF -> SMF -> UPF pool -> Data network

This is a parameter-driven time-step model, not a protocol implementation.
estimated_latency_ms and packet_loss_percent are simplified estimates, not
measured values (Plan.txt, Phase 3, Step 4) — they still need calibrating
against emulator/real data later, per the Plan's own caveat.
"""

import argparse
import csv
import random
import uuid
from datetime import datetime, timedelta, timezone

TRAFFIC_PER_USER_MBPS = 2.5
CAPACITY_PER_UPF_MBPS = 1000  # 1 Gbps per virtual UPF instance

HOURS_IN_DAY = 24

# ---------------------------------------------------------------------------
# Baseline demand shapes (users per hour). These are example profiles, not
# real measurements, per the original file's own comment. Random jitter is
# layered on top at run time (see apply_jitter) so a run is reproducible for
# a given --seed, but not frozen to one fixed dataset forever.
# ---------------------------------------------------------------------------

LOW_LOAD_USERS = [
    100, 90, 80, 75, 70, 80, 120, 200,
    350, 450, 500, 550, 600, 620, 650, 700,
    800, 950, 1100, 1200, 1100, 800, 500, 250,
]

DAILY_PEAK_USERS = [
    120, 100, 90, 80, 80, 100, 180, 350,
    500, 550, 600, 650, 700, 750, 800, 850,
    950, 1100, 1300, 1500, 1400, 1100, 700, 350,
]

BURST_USERS = LOW_LOAD_USERS.copy()
BURST_USERS[18] = 1800
BURST_USERS[19] = 2200
BURST_USERS[20] = 1800

# Congestion: demand stays saturated for a sustained stretch (hours 17-22),
# unlike `burst`, which is a 3-hour spike. This is what previously duplicated
# BURST_USERS and is now a genuinely different shape, as Plan.txt Phase 3
# Step 2 lists them as separate patterns.
CONGESTION_USERS = DAILY_PEAK_USERS.copy()
for _hr in range(17, 23):
    CONGESTION_USERS[_hr] = 2600

# Gradual increase: steady ramp with no plateau and no spike — exercises the
# model's response to a trend rather than a step change. Required pattern
# per Plan.txt Phase 3 Step 2 that was previously missing entirely.
GRADUAL_INCREASE_USERS = [
    int(150 + (2200 - 150) * (h / (HOURS_IN_DAY - 1))) for h in range(HOURS_IN_DAY)
]

# "upfs" lets each scenario test a different pool size, so the model can be
# exercised with one, two, three or more UPFs (Plan.txt Phase 3 Step 3),
# instead of a single hardcoded UPFS constant.
SCENARIOS = [
    {"name": "low_load", "users_by_hour": LOW_LOAD_USERS, "bandwidth_mbps": 5000, "upfs": 2},
    {"name": "daily_peak", "users_by_hour": DAILY_PEAK_USERS, "bandwidth_mbps": 5000, "upfs": 2},
    {"name": "burst", "users_by_hour": BURST_USERS, "bandwidth_mbps": 5000, "upfs": 2},
    {"name": "congestion", "users_by_hour": CONGESTION_USERS, "bandwidth_mbps": 5000, "upfs": 2},
    {"name": "gradual_increase", "users_by_hour": GRADUAL_INCREASE_USERS, "bandwidth_mbps": 5000, "upfs": 2},
    {"name": "reduced_bandwidth", "users_by_hour": DAILY_PEAK_USERS, "bandwidth_mbps": 1500, "upfs": 2},
    {"name": "daily_peak_1upf", "users_by_hour": DAILY_PEAK_USERS, "bandwidth_mbps": 5000, "upfs": 1},
    {"name": "daily_peak_3upf", "users_by_hour": DAILY_PEAK_USERS, "bandwidth_mbps": 5000, "upfs": 3},
]


def apply_jitter(users, rng, pct=0.05):
    """Add bounded random noise to a baseline demand curve.

    `rng` is a seeded random.Random instance supplied by the caller, so a
    run is reproducible for a given seed (Plan.txt Phase 3 Step 2: "Use a
    configurable random seed so that experiments are reproducible"). pct=0
    is the identity transform (no jitter).
    """
    jittered = []
    for u in users:
        delta = u * pct
        noisy = u + rng.uniform(-delta, delta)
        jittered.append(max(0, round(noisy)))
    return jittered


def simulate_hour(users, bandwidth_mbps, upfs):
    offered_traffic_mbps = users * TRAFFIC_PER_USER_MBPS
    upf_capacity_mbps = upfs * CAPACITY_PER_UPF_MBPS
    bottleneck_capacity_mbps = min(bandwidth_mbps, upf_capacity_mbps)

    throughput_mbps = min(offered_traffic_mbps, bottleneck_capacity_mbps)

    if bottleneck_capacity_mbps > 0:
        offered_load_percent = offered_traffic_mbps / bottleneck_capacity_mbps * 100
        capacity_use_percent = throughput_mbps / bottleneck_capacity_mbps * 100
    else:
        offered_load_percent = 0.0
        capacity_use_percent = 0.0

    # M/M/1 queueing delay: T = Ts / (1 - rho) -- the standard theoretical
    # mean sojourn time for a single-server queue with Poisson arrivals
    # and exponential service times (see e.g. Columbia EE6761 "Analysis
    # of Networks", Northeastern CSG150 queueing theory lecture notes).
    # This replaces an earlier ad-hoc linear formula with a real, citable
    # result: latency rises asymptotically, not linearly, as utilization
    # (rho) approaches 1 -- which is what real queueing systems actually
    # do. BASELINE_SERVICE_TIME_MS is still an assumed constant, not a
    # measured value -- same honesty caveat as before, just a better-
    # justified shape for how it scales with load.
    BASELINE_SERVICE_TIME_MS = 5.0
    rho = min(offered_load_percent / 100, 0.999)  # capped just under 1: M/M/1 is only defined for rho<1 (a stable queue); at/beyond 1 the queue is unstable and packet_loss_percent below is the correct signal, not latency
    estimated_latency_ms = BASELINE_SERVICE_TIME_MS / (1 - rho)

    if offered_traffic_mbps > 0:
        unserved_demand_percent = (
            (offered_traffic_mbps - throughput_mbps) / offered_traffic_mbps * 100
        )
    else:
        unserved_demand_percent = 0.0

    # Packet loss estimate: zero while under capacity, then rises with how
    # far offered demand exceeds capacity. This is a modeling stand-in, not
    # a measured value, same caveat as estimated_latency_ms. It was missing
    # from the previous version, which only had unserved_demand_percent
    # (a capacity-shortfall estimate, not packet loss).
    if offered_load_percent <= 100:
        packet_loss_percent = 0.0
    else:
        packet_loss_percent = min(100.0, (offered_load_percent - 100) * 0.4)

    return {
        "offered_traffic_mbps": round(offered_traffic_mbps, 1),
        "throughput_mbps": round(throughput_mbps, 1),
        "bottleneck_capacity_mbps": round(bottleneck_capacity_mbps, 1),
        "offered_load_percent": round(offered_load_percent, 1),
        "capacity_use_percent": round(capacity_use_percent, 1),
        "estimated_latency_ms": round(estimated_latency_ms, 1),
        "unserved_demand_percent": round(unserved_demand_percent, 1),
        "packet_loss_percent": round(packet_loss_percent, 1),
    }


def run_simulation(scenarios, duration_hours, seed, jitter_pct=0.05):
    """Run every scenario for duration_hours and return (run_id, rows).

    duration_hours can exceed 24; the 24h baseline shape repeats, then
    jitter is layered on so hours don't literally repeat identically.
    """
    rng = random.Random(seed)
    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}"
    start_time = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    results = []
    for scenario in scenarios:
        base_users = scenario["users_by_hour"]
        extended = [base_users[h % HOURS_IN_DAY] for h in range(duration_hours)]
        users_series = apply_jitter(extended, rng, pct=jitter_pct)

        for hour in range(duration_hours):
            users = users_series[hour]
            metrics = simulate_hour(users, scenario["bandwidth_mbps"], scenario["upfs"])
            results.append({
                "run_id": run_id,
                "timestamp": (start_time + timedelta(hours=hour)).isoformat(),
                "scenario": scenario["name"],
                "hour": hour,
                "users": users,
                "upf_instances": scenario["upfs"],
                "bandwidth_mbps": scenario["bandwidth_mbps"],
                **metrics,
            })
    return run_id, results


CSV_COLUMNS = [
    "run_id", "timestamp", "scenario", "hour", "users", "upf_instances",
    "bandwidth_mbps", "offered_traffic_mbps", "throughput_mbps",
    "bottleneck_capacity_mbps", "offered_load_percent", "capacity_use_percent",
    "estimated_latency_ms", "unserved_demand_percent", "packet_loss_percent",
]


def write_csv(results, path):
    with open(path, "w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(results)


def main():
    parser = argparse.ArgumentParser(description="5G network resource simulator (Phase 3)")
    parser.add_argument("--duration", type=int, default=HOURS_IN_DAY,
                         help="Hours to simulate per scenario (default: 24)")
    parser.add_argument("--seed", type=int, default=42,
                         help="Random seed for reproducible jitter (default: 42)")
    parser.add_argument("--jitter", type=float, default=0.05,
                         help="Fractional jitter on baseline demand, e.g. 0.05 = +/-5%% (default: 0.05)")
    parser.add_argument("--out", type=str, default="phase3_results.csv",
                         help="Output CSV path (default: phase3_results.csv)")
    args = parser.parse_args()

    run_id, results = run_simulation(SCENARIOS, args.duration, args.seed, args.jitter)
    write_csv(results, args.out)

    print(f"run_id: {run_id}")
    print(f"Simulated {len(SCENARIOS)} scenarios x {args.duration}h = {len(results)} rows")
    print(f"Saved to {args.out}")


if __name__ == "__main__":
    main()
