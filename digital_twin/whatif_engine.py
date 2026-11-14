"""
Phase 11: Build the what-if simulation engine.

Supported scenario parameters, per Plan.txt:
  - change the number of users
  - increase or decrease traffic
  - reduce available bandwidth
  - add or remove a UPF
  - change the assumed capacity per UPF
  - apply a temporary traffic burst

Execution flow, per Plan.txt (each step below is labeled in run_whatif()):
  copy current twin state -> apply hypothetical changes -> forecast future
  traffic -> evaluate network performance -> calculate resource
  utilization -> save scenario results -> (display comparison is
  twin.compare(), already built in Phase 10)

This is a thin orchestration layer -- the actual physics still comes from
simulator.py / estimate_performance.py's evaluate_configuration(), same as
every phase since 3. Nothing here invents new formulas; it only decides
which inputs to feed them, per Plan.txt's own warning: "The exact latency,
CPU and throughput values must come from your implemented model or
measurements. Do not hardcode a desired result."
"""

import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from simulator import TRAFFIC_PER_USER_MBPS, CAPACITY_PER_UPF_MBPS
from performance.estimate_performance import evaluate_configuration
from digital_twin.twin import VirtualState


@dataclass
class ScenarioParams:
    """Every lever Plan.txt requires. All optional -- unset means 'no
    change from the baseline state'. Percent fields take e.g. 50 for
    '+50%', -20 for '-20%', matching the Plan's own example."""
    users_delta_pct: Optional[float] = None
    users_absolute: Optional[int] = None       # overrides users_delta_pct if both are set
    traffic_delta_pct: Optional[float] = None  # applied on top of whatever traffic was computed
    bandwidth_delta_pct: Optional[float] = None
    upf_delta: int = 0                         # +1 adds a UPF, -1 removes one
    capacity_per_upf_mbps: Optional[float] = None
    burst_multiplier: Optional[float] = None   # e.g. 1.5 = temporary +50% traffic spike, this scenario only


def run_whatif(twin, name, params: ScenarioParams, model=None, feature_row=None, horizon_minutes=15):
    """Runs the full Plan.txt flow and returns the resulting VirtualState.
    Saved under twin.scenarios[name]; twin.history (the observed baseline)
    is never touched -- same isolation guarantee as Phase 10."""

    # Step: copy current twin state (read-only -- baseline is never mutated)
    baseline = twin.latest()

    # Step: apply hypothetical changes
    if params.users_absolute is not None:
        new_users = params.users_absolute
    elif params.users_delta_pct is not None:
        new_users = round(baseline.users * (1 + params.users_delta_pct / 100))
    else:
        new_users = baseline.users

    new_bandwidth_mbps = baseline.bandwidth_gbps * 1000
    if params.bandwidth_delta_pct is not None:
        new_bandwidth_mbps *= (1 + params.bandwidth_delta_pct / 100)

    new_upfs = max(0, baseline.upf_instances + params.upf_delta)
    capacity_per_upf = (params.capacity_per_upf_mbps if params.capacity_per_upf_mbps is not None
                         else CAPACITY_PER_UPF_MBPS)

    # Step: forecast future traffic. If a trained model + feature row are
    # given, use its real prediction (scaled by any requested deltas). If
    # not, recompute demand directly from the (possibly changed) user
    # count using the SAME formula the simulator itself uses -- never a
    # hardcoded number.
    if model is not None and feature_row is not None:
        predicted_traffic_gbps = float(model.predict(feature_row)[0])
        traffic_mbps = predicted_traffic_gbps * 1000
    else:
        traffic_mbps = new_users * TRAFFIC_PER_USER_MBPS

    if params.traffic_delta_pct is not None:
        traffic_mbps *= (1 + params.traffic_delta_pct / 100)
    if params.burst_multiplier is not None:
        traffic_mbps *= params.burst_multiplier

    # Step: evaluate network performance + Step: calculate resource
    # utilization (both come out of evaluate_configuration together --
    # capacity_use_percent IS the utilization figure)
    perf = evaluate_configuration(
        traffic_mbps, new_bandwidth_mbps, new_upfs,
        capacity_per_upf_mbps=capacity_per_upf,
    )

    # Step: save scenario results (isolated -- never appended to twin.history)
    state = VirtualState(
        version=twin._next_version,
        timestamp=datetime.now(timezone.utc).isoformat(),
        source=f"scenario:{name}",
        users=new_users,
        upf_instances=new_upfs,
        bandwidth_gbps=round(new_bandwidth_mbps / 1000, 3),
        traffic_gbps=round(perf["offered_traffic_mbps"] / 1000, 4),
        throughput_gbps=round(perf["throughput_mbps"] / 1000, 4),
        latency_ms=perf["estimated_latency_ms"],
        packet_loss_percent=perf["packet_loss_percent"],
        unserved_demand_percent=perf["unserved_demand_percent"],
        capacity_use_percent=perf["capacity_use_percent"],
        prediction=({"model_version": "xgb_current", "horizon_minutes": horizon_minutes}
                    if model is not None else None),
    )
    twin._next_version += 1
    twin.scenarios[name] = state
    twin._save()
    return state
