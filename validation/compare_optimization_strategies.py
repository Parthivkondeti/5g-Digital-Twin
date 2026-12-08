"""
Phase 19: compares three resource-allocation strategies against the exact
same traffic trace and constraints, per Plan.txt's validation requirement
("compare the twin's recommendation against at least: fixed resource
allocation, a simple threshold-based scaling rule, your predictive
optimization method").

Strategy 1 -- Fixed allocation: always provisions a constant UPF count,
   regardless of demand. The number is chosen once (the average UPF
   count actually used across the trace's own scenarios), not tuned to
   look good.

Strategy 2 -- Threshold-reactive: adjusts UPF count based on the ACTUAL
   load observed one step ago (classic reactive autoscaling: "if load
   was high last time, add a UPF next time"). This is always one step
   behind reality -- it cannot react to a change until after it already
   happened.

Strategy 3 -- Predictive (this project's actual approach): uses the
   trained XGBoost model's forecast -- made from features available
   BEFORE time t -- to provision for time t's demand ahead of time, via
   digital_twin/optimizer.py's real search. This is the one genuine
   structural advantage a forecasting-based twin has over reactive
   scaling: it can provision before demand arrives, not after.

All three strategies' chosen configuration for each time step is then
evaluated against the REAL traffic that actually arrived at that time
step (ground truth, never the forecast) -- so the comparison measures
real outcomes, not each strategy's own self-assessment.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from performance.estimate_performance import build_feature_matrix, evaluate_configuration, load_model
from digital_twin.optimizer import OptimizationConstraints, optimize


def run_fixed_strategy(trace, bandwidth_mbps, fixed_upfs):
    rows = []
    for _, row in trace.iterrows():
        perf = evaluate_configuration(row["traffic_gbps"] * 1000, bandwidth_mbps, fixed_upfs)
        rows.append({**perf, "upfs_used": fixed_upfs})
    return rows


def run_threshold_strategy(trace, bandwidth_mbps, constraints, start_upfs):
    """Reacts to the PREVIOUS row's actual load -- one step behind by
    construction, which is the defining limitation of reactive scaling."""
    rows = []
    current_upfs = start_upfs
    prev_load_percent = None
    for _, row in trace.iterrows():
        if prev_load_percent is not None:
            if prev_load_percent > 80 and current_upfs < constraints.max_upfs:
                current_upfs += 1
            elif prev_load_percent < 30 and current_upfs > constraints.min_upfs:
                current_upfs -= 1
        perf = evaluate_configuration(row["traffic_gbps"] * 1000, bandwidth_mbps, current_upfs)
        rows.append({**perf, "upfs_used": current_upfs})
        prev_load_percent = perf["offered_load_percent"]
    return rows


def run_predictive_strategy(trace, feature_matrix, model, bandwidth_mbps, constraints):
    """Uses the model's forecast (computed from features available
    BEFORE time t) to provision ahead of time, via the real optimizer."""
    predictions = model.predict(feature_matrix)
    rows = []
    for i, (_, row) in enumerate(trace.iterrows()):
        predicted_traffic_mbps = float(predictions[i]) * 1000
        result = optimize(predicted_traffic_mbps, bandwidth_mbps, constraints)
        chosen_upfs = result["recommendation"].upfs if result["recommendation"] else constraints.max_upfs
        # Evaluate the CHOSEN config against the REAL traffic that arrives,
        # not the forecast -- outcomes are measured on ground truth.
        perf = evaluate_configuration(row["traffic_gbps"] * 1000, bandwidth_mbps, chosen_upfs)
        rows.append({**perf, "upfs_used": chosen_upfs})
    return rows


def summarize(name, rows):
    df = pd.DataFrame(rows)
    return {
        "strategy": name,
        "avg_upfs": round(df["upfs_used"].mean(), 2),
        "avg_latency_ms": round(df["estimated_latency_ms"].mean(), 2),
        "avg_packet_loss_pct": round(df["packet_loss_percent"].mean(), 2),
        "pct_timesteps_with_loss": round((df["packet_loss_percent"] > 0).mean() * 100, 1),
        "worst_packet_loss_pct": round(df["packet_loss_percent"].max(), 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Phase 19: compare 3 resource-allocation strategies")
    parser.add_argument("--in", dest="in_path", type=str, default="processed_v1.csv")
    parser.add_argument("--models-dir", type=str, default="models")
    parser.add_argument("--scenario", type=str, default="congestion")
    parser.add_argument("--bandwidth-mbps", type=float, default=5000)
    parser.add_argument("--out", type=str, default="validation/strategy_comparison.csv")
    args = parser.parse_args()

    df = pd.read_csv(args.in_path)
    trace = df[(df["scenario"] == args.scenario) & (df["split"] == "test")].sort_values("timestamp").reset_index(drop=True)
    if trace.empty:
        raise SystemExit(f"No test-split rows found for scenario '{args.scenario}'")

    model, feature_names = load_model(args.models_dir)
    feature_matrix = build_feature_matrix(trace, feature_names)

    constraints = OptimizationConstraints(
        max_latency_ms=50.0, max_packet_loss_percent=1.0,
        max_unserved_demand_percent=5.0, min_upfs=1, max_upfs=10,
    )
    fixed_upfs = int(round(trace["upf_instances"].mean()))

    results = {
        "fixed_allocation": summarize("fixed_allocation", run_fixed_strategy(trace, args.bandwidth_mbps, fixed_upfs)),
        "threshold_reactive": summarize("threshold_reactive", run_threshold_strategy(trace, args.bandwidth_mbps, constraints, fixed_upfs)),
        "predictive_optimizer": summarize("predictive_optimizer", run_predictive_strategy(trace, feature_matrix, model, args.bandwidth_mbps, constraints)),
    }

    out_df = pd.DataFrame(results.values())
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(args.out, index=False)

    print(f"Compared on {len(trace)} real test-split time steps, scenario='{args.scenario}'\n")
    print(out_df.to_string(index=False))
    print(f"\nSaved to {args.out}")


if __name__ == "__main__":
    main()
