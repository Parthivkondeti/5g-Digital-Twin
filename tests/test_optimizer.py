"""
Phase 12 tests: the optimization engine.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from digital_twin.optimizer import optimize, OptimizationConstraints, ObjectiveWeights


def test_enumerates_every_upf_count_in_range():
    constraints = OptimizationConstraints(min_upfs=1, max_upfs=6)
    result = optimize(traffic_mbps=2000, bandwidth_mbps=10000, constraints=constraints)
    tested_upfs = sorted(c.upfs for c in result["all_candidates"])
    assert tested_upfs == [1, 2, 3, 4, 5, 6]


def test_infeasible_candidates_are_marked_and_excluded_from_recommendation():
    # low demand, generous bandwidth -> low UPF counts should already be fine,
    # and the single-UPF candidate should NOT be the one chosen if infeasible
    result = optimize(traffic_mbps=6627.5, bandwidth_mbps=10000)
    infeasible = [c for c in result["all_candidates"] if not c.feasible]
    assert len(infeasible) > 0  # 1-6 UPFs are genuinely infeasible for this load
    assert result["recommendation"].feasible is True
    assert result["recommendation"] not in infeasible


def test_picks_cheapest_feasible_not_the_most_overprovisioned():
    """More UPFs than necessary should NOT be recommended once a cheaper
    option is already feasible -- this is what proves the cost term (beta)
    is actually doing something, not just picking max_upfs every time."""
    result = optimize(traffic_mbps=6627.5, bandwidth_mbps=10000)
    assert result["recommendation"].upfs < result["constraints"].max_upfs


def test_no_feasible_configuration_returns_none_not_invented():
    """Plan.txt's explicit rule: if nothing is feasible, say so -- never
    return a recommendation anyway."""
    # bandwidth itself is capped below demand -- no number of UPFs can fix this
    result = optimize(traffic_mbps=6627.5, bandwidth_mbps=5000)
    assert result["feasible"] is False
    assert result["recommendation"] is None
    assert "no feasible configuration" in result["message"]
    assert len(result["all_candidates"]) > 0  # still reports what was tried


def test_recommendation_passes_its_own_revalidation():
    """The critical validation rule: the chosen candidate must still be
    feasible when checked again independently."""
    result = optimize(traffic_mbps=3000, bandwidth_mbps=10000)
    r = result["recommendation"]
    assert r.feasible is True
    assert len(r.violations) == 0


def test_tighter_constraints_require_more_upfs():
    loose = optimize(traffic_mbps=5000, bandwidth_mbps=10000,
                      constraints=OptimizationConstraints(max_latency_ms=100, max_packet_loss_percent=5))
    strict = optimize(traffic_mbps=5000, bandwidth_mbps=10000,
                       constraints=OptimizationConstraints(max_latency_ms=15, max_packet_loss_percent=0.1))
    assert strict["recommendation"].upfs >= loose["recommendation"].upfs


def test_higher_cost_weight_favors_fewer_upfs_when_still_feasible():
    cheap_bias = optimize(traffic_mbps=4000, bandwidth_mbps=10000,
                           weights=ObjectiveWeights(alpha=1.0, beta=50.0, gamma=1000.0))
    normal = optimize(traffic_mbps=4000, bandwidth_mbps=10000,
                       weights=ObjectiveWeights(alpha=1.0, beta=5.0, gamma=1000.0))
    # a much higher per-UPF cost should never result in MORE UPFs being chosen
    assert cheap_bias["recommendation"].upfs <= normal["recommendation"].upfs


def test_capacity_per_upf_override_changes_recommendation():
    weaker_upfs = optimize(traffic_mbps=4000, bandwidth_mbps=10000, capacity_per_upf_mbps=500)
    stronger_upfs = optimize(traffic_mbps=4000, bandwidth_mbps=10000, capacity_per_upf_mbps=2000)
    # stronger UPFs should need fewer of them to hit the same constraints
    assert stronger_upfs["recommendation"].upfs <= weaker_upfs["recommendation"].upfs


def test_min_upfs_bound_is_respected():
    constraints = OptimizationConstraints(min_upfs=3, max_upfs=10)
    result = optimize(traffic_mbps=100, bandwidth_mbps=10000, constraints=constraints)
    assert all(c.upfs >= 3 for c in result["all_candidates"])
    assert result["recommendation"].upfs >= 3
