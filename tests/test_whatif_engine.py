"""
Phase 11 tests: every scenario parameter Plan.txt requires, plus the
execution flow and isolation guarantees.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from digital_twin.twin import DigitalTwin
from digital_twin.whatif_engine import ScenarioParams, run_whatif
from simulator import TRAFFIC_PER_USER_MBPS


@pytest.fixture
def twin_with_baseline(tmp_path):
    twin = DigitalTwin(state_file=tmp_path / "state.json")
    twin.update_from_simulator(users=3000, bandwidth_mbps=10000, upfs=5)
    return twin


def test_users_delta_pct_changes_user_count(twin_with_baseline):
    s = run_whatif(twin_with_baseline, "users_up", ScenarioParams(users_delta_pct=50))
    assert s.users == 4500  # 3000 * 1.5


def test_users_absolute_overrides_delta(twin_with_baseline):
    s = run_whatif(twin_with_baseline, "users_abs",
                    ScenarioParams(users_delta_pct=50, users_absolute=9999))
    assert s.users == 9999


def test_traffic_delta_pct_scales_traffic_independent_of_users(twin_with_baseline):
    baseline_traffic = twin_with_baseline.latest().users * TRAFFIC_PER_USER_MBPS / 1000
    s = run_whatif(twin_with_baseline, "traffic_up", ScenarioParams(traffic_delta_pct=20))
    assert s.users == twin_with_baseline.latest().users  # users unchanged
    assert s.traffic_gbps == pytest.approx(baseline_traffic * 1.2, rel=0.01)


def test_bandwidth_delta_pct_changes_bandwidth(twin_with_baseline):
    s = run_whatif(twin_with_baseline, "bw_down", ScenarioParams(bandwidth_delta_pct=-20))
    assert s.bandwidth_gbps == pytest.approx(8.0, rel=0.01)  # 10 * 0.8


def test_upf_delta_adds_and_removes(twin_with_baseline):
    s_add = run_whatif(twin_with_baseline, "add", ScenarioParams(upf_delta=2))
    s_remove = run_whatif(twin_with_baseline, "remove", ScenarioParams(upf_delta=-2))
    assert s_add.upf_instances == 7
    assert s_remove.upf_instances == 3


def test_upf_delta_cannot_go_negative(twin_with_baseline):
    s = run_whatif(twin_with_baseline, "remove_too_many", ScenarioParams(upf_delta=-100))
    assert s.upf_instances == 0  # clamped, not negative


def test_capacity_per_upf_override_changes_bottleneck(twin_with_baseline):
    baseline = twin_with_baseline.latest()
    s = run_whatif(twin_with_baseline, "bigger_upfs", ScenarioParams(capacity_per_upf_mbps=5000))
    # same user count/traffic, much higher per-UPF capacity -> less or equal packet loss
    assert s.packet_loss_percent <= baseline.packet_loss_percent


def test_burst_multiplier_spikes_traffic_temporarily(twin_with_baseline):
    baseline_traffic = twin_with_baseline.latest().traffic_gbps
    s = run_whatif(twin_with_baseline, "burst", ScenarioParams(burst_multiplier=2.0))
    assert s.traffic_gbps == pytest.approx(baseline_traffic * 2.0, rel=0.01)


def test_combined_parameters_match_the_plan_example(twin_with_baseline):
    """The Plan's own worked example: users +50%, bandwidth -20%, applied
    together, not just individually."""
    baseline = twin_with_baseline.latest()
    s = run_whatif(twin_with_baseline, "plan_example",
                    ScenarioParams(users_delta_pct=50, bandwidth_delta_pct=-20))
    assert s.users == round(baseline.users * 1.5)
    assert s.bandwidth_gbps == pytest.approx(baseline.bandwidth_gbps * 0.8, rel=0.01)


def test_scenario_never_touches_baseline(twin_with_baseline):
    before = twin_with_baseline.latest()
    run_whatif(twin_with_baseline, "a", ScenarioParams(users_delta_pct=200))
    run_whatif(twin_with_baseline, "b", ScenarioParams(upf_delta=-3))
    run_whatif(twin_with_baseline, "c", ScenarioParams(burst_multiplier=3.0))
    after = twin_with_baseline.latest()
    assert before == after
    assert len(twin_with_baseline.history) == 1


def test_multiple_scenarios_compare_side_by_side(twin_with_baseline):
    run_whatif(twin_with_baseline, "more_upfs", ScenarioParams(upf_delta=2))
    run_whatif(twin_with_baseline, "fewer_upfs", ScenarioParams(upf_delta=-2))
    rows = twin_with_baseline.compare("observed", "more_upfs", "fewer_upfs")
    assert set(rows.keys()) == {"observed", "more_upfs", "fewer_upfs"}
    assert rows["more_upfs"].packet_loss_percent <= rows["fewer_upfs"].packet_loss_percent


def test_no_hardcoded_result_different_params_give_different_results(twin_with_baseline):
    """Plan.txt: 'Do not hardcode a desired result.' Sanity check that
    varying a parameter actually changes the output, rather than the
    engine silently returning the same canned numbers regardless of input."""
    s1 = run_whatif(twin_with_baseline, "mild", ScenarioParams(upf_delta=1))
    s2 = run_whatif(twin_with_baseline, "severe", ScenarioParams(upf_delta=-4))
    assert s1.packet_loss_percent != s2.packet_loss_percent
