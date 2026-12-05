"""
Phase 10: Implement the Digital Twin.

Wraps Phases 3-9 into one object with:
  Step 1: a defined virtual state (VirtualState)
  Step 2: state synchronization -- latest observed state, timestamp,
          source, version, and any prediction tied to that version
  Step 3: scenario isolation -- what-ifs run in a separate context and
          never overwrite the observed baseline
  Step 4: validation against the simulator (see tests/test_digital_twin.py)

This does not reimplement any physics. It reuses:
  - simulator.py's simulate_hour() for "observe a state from the simulator"
  - performance/estimate_performance.py's evaluate_configuration() for
    "evaluate a candidate configuration against a given traffic figure"
Both were already tested in Phases 3 and 9 -- the twin is a coordination
layer on top of them, not a new source of truth for the physics.
"""

import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from simulator import simulate_hour
from performance.estimate_performance import evaluate_configuration


@dataclass
class VirtualState:
    """Step 1: the virtual state. One snapshot of the network, however it
    was produced (observed from the simulator, a forecast, or a what-if
    scenario) -- 'source' says which."""
    version: int
    timestamp: str
    source: str  # "simulator" | "forecast" | "scenario:<name>"
    users: Optional[int]
    upf_instances: int
    bandwidth_gbps: float
    traffic_gbps: float
    throughput_gbps: float
    latency_ms: float
    packet_loss_percent: float
    unserved_demand_percent: float
    capacity_use_percent: float
    prediction: Optional[dict] = None  # e.g. {"model_version": "xgb_v1", "horizon_minutes": 15}

    def to_dict(self):
        return asdict(self)


class DigitalTwin:
    """Step 2 (history/versioning) + Step 3 (scenario isolation) live here.

    self.history   -- observed states only, append-only, never edited.
    self.scenarios -- what-ifs, keyed by name, isolated from history.
    self.forecasts -- model predictions, also isolated from history.
    State persists to a JSON file between runs, so the twin has continuity
    across separate script executions, not just within one process.
    """

    def __init__(self, state_file="digital_twin_state.json"):
        self.state_file = Path(state_file)
        self.history = []
        self.scenarios = {}
        self.forecasts = []
        self._next_version = 1
        if self.state_file.exists():
            self._load()

    # ---------- Step 2: state synchronization ----------

    def update_from_simulator(self, users, bandwidth_mbps, upfs, timestamp=None):
        """Observe a new state by running it through the simulator's own
        equations. This is the only way self.history ever grows."""
        metrics = simulate_hour(users, bandwidth_mbps, upfs)
        state = VirtualState(
            version=self._next_version,
            timestamp=timestamp or datetime.now(timezone.utc).isoformat(),
            source="simulator",
            users=users,
            upf_instances=upfs,
            bandwidth_gbps=round(bandwidth_mbps / 1000, 3),
            traffic_gbps=round(metrics["offered_traffic_mbps"] / 1000, 4),
            throughput_gbps=round(metrics["throughput_mbps"] / 1000, 4),
            latency_ms=metrics["estimated_latency_ms"],
            packet_loss_percent=metrics["packet_loss_percent"],
            unserved_demand_percent=metrics["unserved_demand_percent"],
            capacity_use_percent=metrics["capacity_use_percent"],
        )
        self._next_version += 1
        self.history.append(state)
        self._save()
        return state

    def observe_real_traffic(self, traffic_mbps, bandwidth_mbps, upfs, timestamp=None,
                              source_label="real_data"):
        """Observe a new state from a REAL measured traffic figure, not a
        synthetic user count. Real datasets (e.g. a captured cellular
        traffic trace) give you demand directly -- forcing that through
        the users -> traffic formula (users * TRAFFIC_PER_USER_MBPS)
        would mean pretending the real measurement came from that
        formula, which it didn't. This reuses evaluate_configuration()
        (same capacity/latency/packet-loss equations as everywhere else)
        starting from the real traffic figure directly.

        users is recorded as None -- a real trace generally doesn't tell
        you a user count, and inventing one would misrepresent the data.
        source is tagged "real_data:<label>" so it's never confused with
        a synthetic "simulator" observation when reading history back.
        """
        perf = evaluate_configuration(traffic_mbps, bandwidth_mbps, upfs)
        state = VirtualState(
            version=self._next_version,
            timestamp=timestamp or datetime.now(timezone.utc).isoformat(),
            source=f"real_data:{source_label}",
            users=None,
            upf_instances=upfs,
            bandwidth_gbps=round(bandwidth_mbps / 1000, 3),
            traffic_gbps=round(perf["offered_traffic_mbps"] / 1000, 4),
            throughput_gbps=round(perf["throughput_mbps"] / 1000, 4),
            latency_ms=perf["estimated_latency_ms"],
            packet_loss_percent=perf["packet_loss_percent"],
            unserved_demand_percent=perf["unserved_demand_percent"],
            capacity_use_percent=perf["capacity_use_percent"],
        )
        self._next_version += 1
        self.history.append(state)
        self._save()
        return state

    def latest(self):
        """The latest OBSERVED state. Never a scenario or forecast."""
        if not self.history:
            raise ValueError("No observed state yet -- call update_from_simulator() first.")
        return self.history[-1]

    # ---------- Step 3: scenario isolation ----------

    def run_scenario(self, name, bandwidth_mbps=None, upfs=None, traffic_gbps_override=None):
        """Run a what-if WITHOUT touching the observed baseline. Starts from
        the latest observed state's traffic unless overridden, applies a
        candidate configuration, and stores the result under its own name
        -- self.history is never appended to here."""
        base = self.latest()
        traffic_mbps = (traffic_gbps_override if traffic_gbps_override is not None
                         else base.traffic_gbps) * 1000
        bw = bandwidth_mbps if bandwidth_mbps is not None else base.bandwidth_gbps * 1000
        n_upfs = upfs if upfs is not None else base.upf_instances

        perf = evaluate_configuration(traffic_mbps, bw, n_upfs)
        state = VirtualState(
            version=self._next_version,
            timestamp=datetime.now(timezone.utc).isoformat(),
            source=f"scenario:{name}",
            users=base.users,
            upf_instances=n_upfs,
            bandwidth_gbps=round(bw / 1000, 3),
            traffic_gbps=round(perf["offered_traffic_mbps"] / 1000, 4),
            throughput_gbps=round(perf["throughput_mbps"] / 1000, 4),
            latency_ms=perf["estimated_latency_ms"],
            packet_loss_percent=perf["packet_loss_percent"],
            unserved_demand_percent=perf["unserved_demand_percent"],
            capacity_use_percent=perf["capacity_use_percent"],
        )
        self._next_version += 1
        self.scenarios[name] = state
        self._save()
        return state

    def record_forecast(self, predicted_traffic_gbps, model_version, horizon_minutes=15,
                         bandwidth_mbps=None, upfs=None):
        """Attach a model prediction to the twin without touching the
        observed baseline -- kept in its own list, same isolation principle
        as run_scenario()."""
        base = self.latest()
        bw = bandwidth_mbps if bandwidth_mbps is not None else base.bandwidth_gbps * 1000
        n_upfs = upfs if upfs is not None else base.upf_instances
        perf = evaluate_configuration(predicted_traffic_gbps * 1000, bw, n_upfs)

        state = VirtualState(
            version=self._next_version,
            timestamp=datetime.now(timezone.utc).isoformat(),
            source="forecast",
            users=base.users,
            upf_instances=n_upfs,
            bandwidth_gbps=round(bw / 1000, 3),
            traffic_gbps=round(predicted_traffic_gbps, 4),
            throughput_gbps=round(perf["throughput_mbps"] / 1000, 4),
            latency_ms=perf["estimated_latency_ms"],
            packet_loss_percent=perf["packet_loss_percent"],
            unserved_demand_percent=perf["unserved_demand_percent"],
            capacity_use_percent=perf["capacity_use_percent"],
            prediction={"model_version": model_version, "horizon_minutes": horizon_minutes},
        )
        self._next_version += 1
        self.forecasts.append(state)
        self._save()
        return state

    def compare(self, *names):
        """Line up the observed baseline against named scenarios/forecast,
        e.g. twin.compare('observed', 'forecast', 'more_upfs')."""
        rows = {}
        for name in names:
            if name == "observed":
                rows[name] = self.latest()
            elif name == "forecast":
                if self.forecasts:
                    rows[name] = self.forecasts[-1]
            elif name in self.scenarios:
                rows[name] = self.scenarios[name]
        return rows

    # ---------- persistence ----------

    def _save(self):
        data = {
            "next_version": self._next_version,
            "history": [s.to_dict() for s in self.history],
            "scenarios": {k: v.to_dict() for k, v in self.scenarios.items()},
            "forecasts": [s.to_dict() for s in self.forecasts],
        }
        self.state_file.write_text(json.dumps(data, indent=2))

    def _load(self):
        data = json.loads(self.state_file.read_text())
        self._next_version = data.get("next_version", 1)
        self.history = [VirtualState(**s) for s in data.get("history", [])]
        self.scenarios = {k: VirtualState(**v) for k, v in data.get("scenarios", {}).items()}
        self.forecasts = [VirtualState(**s) for s in data.get("forecasts", [])]
