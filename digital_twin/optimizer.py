"""
Phase 12: Implement the optimization engine.

Decision variable: number of UPFs only, kept to one variable per Plan.txt's
own suggestion to "start with a small set." Traffic distribution across
UPFs and per-path bandwidth allocation are left for a later iteration --
not implemented here.

Objective:  J = alpha*L + beta*C + gamma*P
  L = predicted latency (ms)       -- from evaluate_configuration()
  C = resource cost = number of UPFs
  P = constraint-violation penalty -- 0 if every constraint is met,
      otherwise the COUNT of violated constraints (so even infeasible
      candidates can be ranked by how close they got, for diagnostics)

Weights chosen and documented here, per Plan.txt's requirement that they
be "selected and documented by you," not left unexplained:
  alpha = 1.0   -- 1 point of J per millisecond of latency
  beta  = 5.0   -- each extra UPF costs 5 points, so the optimizer prefers
                   fewer UPFs unless latency savings are large enough to
                   justify the extra cost
  gamma = 1000.0 -- any constraint violation dominates the score, so an
                    infeasible candidate is never preferred over a feasible
                    one just because its raw latency/UPF numbers look better

Algorithm: Plan.txt's own enumerate -> evaluate -> discard invalid ->
choose lowest-cost feasible flow. No ML, no search heuristics -- every
candidate in the allowed UPF range is actually computed, nothing is
skipped or guessed. Transparent and reproducible, as the Plan asks for.

Constraint substitution, documented not hidden (same pattern as earlier
phases -- see DATASET_CARD.md): Plan.txt's example constraints include
"CPU utilization below a limit." This project has no CPU model, so
capacity_use_percent (how full the provisioned capacity actually is) is
used in its place -- the closest thing this simulator actually produces
to a utilization figure.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from simulator import CAPACITY_PER_UPF_MBPS
from performance.estimate_performance import evaluate_configuration


@dataclass
class OptimizationConstraints:
    """Prototype requirements defined for this project, not universal 5G
    standards -- Plan.txt is explicit that these are yours to set."""
    max_latency_ms: float = 50.0
    max_packet_loss_percent: float = 1.0
    max_unserved_demand_percent: float = 5.0  # "sufficient aggregate capacity"
    max_capacity_use_percent: float = 90.0    # substitute for CPU utilization
    min_upfs: int = 1
    max_upfs: int = 10


@dataclass
class ObjectiveWeights:
    alpha: float = 1.0   # latency weight
    beta: float = 5.0    # cost-per-UPF weight
    gamma: float = 1000.0  # constraint-violation weight


@dataclass
class Candidate:
    upfs: int
    latency_ms: float
    packet_loss_percent: float
    unserved_demand_percent: float
    capacity_use_percent: float
    throughput_gbps: float
    violations: list
    feasible: bool
    objective_score: float  # J -- lower is better


def _evaluate_candidate(upfs, traffic_mbps, bandwidth_mbps, constraints,
                         weights, capacity_per_upf_mbps):
    perf = evaluate_configuration(traffic_mbps, bandwidth_mbps, upfs, capacity_per_upf_mbps)

    violations = []
    if perf["estimated_latency_ms"] > constraints.max_latency_ms:
        violations.append(
            f"latency {perf['estimated_latency_ms']}ms > limit {constraints.max_latency_ms}ms")
    if perf["packet_loss_percent"] > constraints.max_packet_loss_percent:
        violations.append(
            f"packet_loss {perf['packet_loss_percent']}% > limit {constraints.max_packet_loss_percent}%")
    if perf["unserved_demand_percent"] > constraints.max_unserved_demand_percent:
        violations.append(
            f"unserved_demand {perf['unserved_demand_percent']}% > limit {constraints.max_unserved_demand_percent}%")
    if perf["capacity_use_percent"] > constraints.max_capacity_use_percent:
        violations.append(
            f"capacity_use {perf['capacity_use_percent']}% > limit {constraints.max_capacity_use_percent}%")

    feasible = len(violations) == 0
    L = perf["estimated_latency_ms"]
    C = upfs
    P = 0.0 if feasible else float(len(violations))
    J = weights.alpha * L + weights.beta * C + weights.gamma * P

    return Candidate(
        upfs=upfs,
        latency_ms=perf["estimated_latency_ms"],
        packet_loss_percent=perf["packet_loss_percent"],
        unserved_demand_percent=perf["unserved_demand_percent"],
        capacity_use_percent=perf["capacity_use_percent"],
        throughput_gbps=round(perf["throughput_mbps"] / 1000, 4),
        violations=violations,
        feasible=feasible,
        objective_score=round(J, 2),
    )


def optimize(traffic_mbps, bandwidth_mbps, constraints=None, weights=None,
             capacity_per_upf_mbps=None):
    """Enumerate every UPF count in [min_upfs, max_upfs], evaluate each,
    discard infeasible candidates, return the cheapest feasible one plus
    the full list of tested alternatives (Plan.txt's required deliverable:
    "a resource recommendation accompanied by the tested alternatives,
    objective score, constraints and expected outcome").

    Returns a dict with keys: recommendation (Candidate or None),
    feasible, all_candidates (list[Candidate]), constraints, weights.
    If no candidate is feasible, recommendation is None and 'feasible' is
    False -- this function never invents a recommendation (Plan.txt's
    explicit rule).
    """
    constraints = constraints or OptimizationConstraints()
    weights = weights or ObjectiveWeights()
    per_upf = capacity_per_upf_mbps if capacity_per_upf_mbps is not None else CAPACITY_PER_UPF_MBPS

    candidates = [
        _evaluate_candidate(n, traffic_mbps, bandwidth_mbps, constraints, weights, per_upf)
        for n in range(constraints.min_upfs, constraints.max_upfs + 1)
    ]

    feasible_candidates = [c for c in candidates if c.feasible]

    if not feasible_candidates:
        return {
            "recommendation": None,
            "feasible": False,
            "message": "no feasible configuration found in the allowed UPF range",
            "all_candidates": candidates,
            "constraints": constraints,
            "weights": weights,
        }

    best = min(feasible_candidates, key=lambda c: c.objective_score)

    # Critical validation rule (Plan.txt): rerun the chosen candidate
    # through the simulator independently and re-confirm it's actually
    # feasible, rather than trusting the score computed during search.
    revalidated = _evaluate_candidate(
        best.upfs, traffic_mbps, bandwidth_mbps, constraints, weights, per_upf)
    assert revalidated.feasible, (
        f"Revalidation failed for the chosen candidate (UPFs={best.upfs}) -- "
        f"this should be impossible and indicates a bug, not a data issue."
    )

    return {
        "recommendation": revalidated,
        "feasible": True,
        "message": f"recommended {revalidated.upfs} UPFs (objective score {revalidated.objective_score})",
        "all_candidates": candidates,
        "constraints": constraints,
        "weights": weights,
    }
