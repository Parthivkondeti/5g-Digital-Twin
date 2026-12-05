"""
Phase 10, Step 4: Validate the twin.

Feeds the twin known simulator inputs and checks its outputs match the
simulator's own measured outputs exactly -- plus checks the two properties
the Plan explicitly requires: scenario isolation (what-ifs never touch the
observed baseline) and state continuity (persistence across twin instances).
"""

import json
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from simulator import simulate_hour
from digital_twin.twin import DigitalTwin


@pytest.fixture
def twin(tmp_path):
    return DigitalTwin(state_file=tmp_path / "state.json")


def test_twin_matches_simulator_directly(twin):
    """The twin must reproduce simulate_hour()'s own numbers exactly --
    it's a thin wrapper, not a second source of truth for the physics."""
    users, bandwidth_mbps, upfs = 1000, 5000, 2
    expected = simulate_hour(users, bandwidth_mbps, upfs)

    state = twin.update_from_simulator(users, bandwidth_mbps, upfs)

    assert state.throughput_gbps * 1000 == pytest.approx(expected["throughput_mbps"], abs=0.1)
    assert state.latency_ms == pytest.approx(expected["estimated_latency_ms"], abs=0.01)
    assert state.packet_loss_percent == pytest.approx(expected["packet_loss_percent"], abs=0.01)
    assert state.unserved_demand_percent == pytest.approx(expected["unserved_demand_percent"], abs=0.01)


def test_twin_matches_simulator_across_multiple_configs(twin):
    """Same check across several configurations, including an
    above-capacity one, to make sure the match isn't a coincidence of one
    easy case."""
    cases = [(0, 5000, 2), (500, 5000, 2), (2000, 5000, 2), (1000, 500, 3)]
    for users, bandwidth_mbps, upfs in cases:
        expected = simulate_hour(users, bandwidth_mbps, upfs)
        state = twin.update_from_simulator(users, bandwidth_mbps, upfs)
        assert state.throughput_gbps * 1000 == pytest.approx(expected["throughput_mbps"], abs=0.1)
        assert state.packet_loss_percent == pytest.approx(expected["packet_loss_percent"], abs=0.01)


def test_observe_real_traffic_is_tagged_and_has_no_user_count(twin):
    """Real-data observations must be distinguishable from synthetic
    simulator ones, and must never invent a user count."""
    state = twin.observe_real_traffic(
        traffic_mbps=4500, bandwidth_mbps=10000, upfs=5, source_label="telecom_italia_grid42"
    )
    assert state.source == "real_data:telecom_italia_grid42"
    assert state.users is None
    assert state.traffic_gbps == pytest.approx(4.5)
    assert state in twin.history  # it IS an observed state, just a real one


def test_observe_real_traffic_uses_same_equations_as_simulator(twin):
    """A real traffic figure run through observe_real_traffic() must
    match evaluate_configuration() called directly with the same
    numbers -- same physics, different entry point."""
    from performance.estimate_performance import evaluate_configuration

    traffic_mbps, bandwidth_mbps, upfs = 4500, 10000, 5
    expected = evaluate_configuration(traffic_mbps, bandwidth_mbps, upfs)

    state = twin.observe_real_traffic(traffic_mbps, bandwidth_mbps, upfs)
    assert state.throughput_gbps * 1000 == pytest.approx(expected["throughput_mbps"], abs=0.1)
    assert state.latency_ms == pytest.approx(expected["estimated_latency_ms"], abs=0.01)


def test_scenario_never_touches_observed_history(twin):
    """Step 3's core requirement: running a what-if must not change
    self.history or self.latest()."""
    twin.update_from_simulator(users=1000, bandwidth_mbps=5000, upfs=2)
    before = twin.latest()

    twin.run_scenario("more_upfs", upfs=4)

    after = twin.latest()
    assert before == after  # observed state is byte-for-byte unchanged
    assert len(twin.history) == 1  # scenario did not get appended to history


def test_scenario_is_stored_separately_and_correctly(twin):
    twin.update_from_simulator(users=2000, bandwidth_mbps=5000, upfs=2)
    scenario = twin.run_scenario("more_upfs", upfs=4)

    assert "more_upfs" in twin.scenarios
    assert scenario.source == "scenario:more_upfs"
    assert scenario.upf_instances == 4
    # same traffic demand as the observed state (not overridden), different
    # config -> less packet loss than the observed 2-UPF baseline
    assert scenario.packet_loss_percent <= twin.latest().packet_loss_percent


def test_forecast_is_isolated_from_history(twin):
    twin.update_from_simulator(users=1000, bandwidth_mbps=5000, upfs=2)
    twin.record_forecast(predicted_traffic_gbps=3.0, model_version="xgb_v1")

    assert len(twin.forecasts) == 1
    assert len(twin.history) == 1  # forecast did not touch observed history
    assert twin.forecasts[0].source == "forecast"
    assert twin.forecasts[0].prediction["model_version"] == "xgb_v1"


def test_compare_lines_up_observed_forecast_and_scenarios(twin):
    twin.update_from_simulator(users=1000, bandwidth_mbps=5000, upfs=2)
    twin.record_forecast(predicted_traffic_gbps=3.0, model_version="xgb_v1")
    twin.run_scenario("more_upfs", upfs=4)

    rows = twin.compare("observed", "forecast", "more_upfs")
    assert set(rows.keys()) == {"observed", "forecast", "more_upfs"}
    assert rows["observed"].source == "simulator"
    assert rows["forecast"].source == "forecast"
    assert rows["more_upfs"].source == "scenario:more_upfs"


def test_versions_increment_and_never_repeat(twin):
    s1 = twin.update_from_simulator(users=100, bandwidth_mbps=5000, upfs=2)
    s2 = twin.run_scenario("a", upfs=3)
    s3 = twin.record_forecast(predicted_traffic_gbps=1.0, model_version="xgb_v1")
    assert s1.version < s2.version < s3.version


def test_state_persists_across_twin_instances(tmp_path):
    """A new DigitalTwin() pointed at the same file must pick up exactly
    where the last one left off -- this is what makes 'continuous'
    operation across separate script runs possible."""
    state_file = tmp_path / "state.json"

    twin_a = DigitalTwin(state_file=state_file)
    twin_a.update_from_simulator(users=1500, bandwidth_mbps=5000, upfs=2)
    twin_a.run_scenario("more_upfs", upfs=4)

    twin_b = DigitalTwin(state_file=state_file)
    assert len(twin_b.history) == 1
    assert "more_upfs" in twin_b.scenarios
    assert twin_b.latest().users == 1500

    # continuing to use twin_b must not collide version numbers with
    # what twin_a already wrote
    s = twin_b.update_from_simulator(users=1600, bandwidth_mbps=5000, upfs=2)
    assert s.version == 3  # 1=observed, 2=scenario, 3=this new observed
