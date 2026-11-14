"""
Phase 3, Step 5 tests. Run with: pytest

Covers the exact cases Plan.txt asks for:
- zero/low demand, normal demand, near-capacity, above-capacity
- one UPF vs. multiple UPFs
- repeatability with the same random seed
"""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from simulator import simulate_hour, apply_jitter, run_simulation, SCENARIOS


def test_zero_demand():
    m = simulate_hour(users=0, bandwidth_mbps=5000, upfs=2)
    assert m["offered_traffic_mbps"] == 0
    assert m["throughput_mbps"] == 0
    assert m["unserved_demand_percent"] == 0
    assert m["packet_loss_percent"] == 0


def test_low_demand_is_fully_served():
    m = simulate_hour(users=100, bandwidth_mbps=5000, upfs=2)
    assert m["throughput_mbps"] == m["offered_traffic_mbps"]
    assert m["unserved_demand_percent"] == 0
    assert m["packet_loss_percent"] == 0


def test_demand_near_capacity_is_still_fully_served():
    # 2 UPFs * 1000 Mbps = 2000 Mbps capacity.
    # 790 users * 2.5 Mbps = 1975 Mbps -> ~98.75% load, just under saturation.
    m = simulate_hour(users=790, bandwidth_mbps=5000, upfs=2)
    assert m["offered_load_percent"] < 100
    assert m["throughput_mbps"] == m["offered_traffic_mbps"]
    assert m["packet_loss_percent"] == 0


def test_demand_above_capacity_is_capped_and_lossy():
    # 2000 users * 2.5 Mbps = 5000 Mbps offered, capacity = 2000 Mbps.
    m = simulate_hour(users=2000, bandwidth_mbps=5000, upfs=2)
    assert m["throughput_mbps"] == pytest.approx(2000, abs=0.1)
    assert m["throughput_mbps"] < m["offered_traffic_mbps"]
    assert m["unserved_demand_percent"] > 0
    assert m["packet_loss_percent"] > 0


def test_more_upfs_increase_capacity_and_reduce_unserved_demand():
    m_1upf = simulate_hour(users=1000, bandwidth_mbps=5000, upfs=1)
    m_3upf = simulate_hour(users=1000, bandwidth_mbps=5000, upfs=3)
    assert m_3upf["bottleneck_capacity_mbps"] > m_1upf["bottleneck_capacity_mbps"]
    assert m_3upf["unserved_demand_percent"] <= m_1upf["unserved_demand_percent"]


def test_bandwidth_can_be_the_bottleneck_instead_of_upfs():
    # 3 UPFs = 3000 Mbps capacity, but available bandwidth capped at 500 Mbps.
    m = simulate_hour(users=1000, bandwidth_mbps=500, upfs=3)
    assert m["bottleneck_capacity_mbps"] == 500


def test_jitter_is_reproducible_with_same_seed():
    base = [100, 200, 300]
    out1 = apply_jitter(base, random.Random(7), pct=0.1)
    out2 = apply_jitter(base, random.Random(7), pct=0.1)
    assert out1 == out2


def test_jitter_zero_percent_is_identity():
    base = [100, 200, 300]
    out = apply_jitter(base, random.Random(1), pct=0.0)
    assert out == base


def test_full_run_is_reproducible_with_same_seed():
    _, results_a = run_simulation(SCENARIOS, duration_hours=24, seed=99)
    _, results_b = run_simulation(SCENARIOS, duration_hours=24, seed=99)
    users_a = [r["users"] for r in results_a]
    users_b = [r["users"] for r in results_b]
    assert users_a == users_b


def test_congestion_scenario_is_distinct_from_burst():
    congestion = next(s for s in SCENARIOS if s["name"] == "congestion")
    burst = next(s for s in SCENARIOS if s["name"] == "burst")
    assert congestion["users_by_hour"] != burst["users_by_hour"]
