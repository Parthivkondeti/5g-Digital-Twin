"""
How you actually use the twin, as opposed to demo.py's made-up numbers.

One "cycle" is:
  1. Pull the most recent real row from your processed dataset -> that's
     the observed state (what update_from_simulator() represents, but
     sourced from real data instead of hand-picked numbers).
  2. Run the trained XGBoost model on that row's features -> a real
     15-minute-ahead forecast, recorded on the twin via record_forecast().
  3. Run a couple of real what-if configurations through run_scenario(),
     using the FORECAST traffic (not the current traffic) -- because the
     whole point is deciding how to provision for what's coming, not for
     what's already happened.
  4. Print a comparison so you can see observed vs. forecast vs. each
     what-if side by side.

Run this any time you have a new processed dataset and/or a newly trained
model -- each run appends to digital_twin_state.json rather than replacing
it, so you build up a real history over time.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from digital_twin.twin import DigitalTwin
from performance.estimate_performance import build_feature_matrix, load_model


def main():
    parser = argparse.ArgumentParser(description="Run one real update cycle on the twin")
    parser.add_argument("--in", dest="in_path", type=str, default="processed_v1.csv")
    parser.add_argument("--models-dir", type=str, default="models")
    parser.add_argument("--scenario", type=str, default="congestion",
                         help="Which scenario's data to use as the observed state (default: congestion)")
    parser.add_argument("--row", type=str, default="latest", choices=["latest", "worst"],
                         help="'latest': most recent real minute (default). "
                              "'worst': the minute with the highest actual packet loss "
                              "in this scenario -- useful for seeing what-ifs matter.")
    parser.add_argument("--state-file", type=str, default="digital_twin_state.json")
    args = parser.parse_args()

    df = pd.read_csv(args.in_path)
    scenario_rows = df[df["scenario"] == args.scenario].sort_values("timestamp")
    if scenario_rows.empty:
        raise SystemExit(f"No rows found for scenario '{args.scenario}' in {args.in_path}")
    if args.row == "worst":
        latest_row = scenario_rows.loc[scenario_rows["packet_loss_pct"].idxmax()]
    else:
        latest_row = scenario_rows.iloc[-1]  # most recent real minute for this scenario

    twin = DigitalTwin(state_file=args.state_file)

    # Step 1: observe the real current state (not invented numbers).
    # timestamp comes from the dataset row itself, not "now" -- otherwise
    # the saved state would misleadingly look like it was observed live,
    # when it's actually a historical row pulled from the CSV.
    observed = twin.update_from_simulator(
        users=int(latest_row["users"]),
        bandwidth_mbps=latest_row["bandwidth_gbps"] * 1000,
        upfs=int(latest_row["upf_instances"]),
        timestamp=latest_row["timestamp"],
    )
    print(f"OBSERVED ({args.scenario}, real row from your dataset)")
    print(f"  users={observed.users}  traffic={observed.traffic_gbps} Gbps  "
          f"packet_loss={observed.packet_loss_percent}%  latency={observed.latency_ms}ms")

    # Step 2: real forecast from the trained model for this exact row
    model, feature_names = load_model(args.models_dir)
    X = build_feature_matrix(pd.DataFrame([latest_row]), feature_names)
    predicted_traffic_gbps = float(model.predict(X)[0])

    forecast = twin.record_forecast(
        predicted_traffic_gbps=predicted_traffic_gbps,
        model_version="xgb_current",
        horizon_minutes=15,
    )
    print(f"\nFORECAST (XGBoost, 15 min ahead, current config)")
    print(f"  predicted_traffic={forecast.traffic_gbps} Gbps  "
          f"packet_loss={forecast.packet_loss_percent}%  latency={forecast.latency_ms}ms")

    # Step 3: what-ifs against the FORECAST traffic, since that's what
    # you'd actually be provisioning for
    current_upfs = observed.upf_instances
    twin.run_scenario(
        f"plus_1_upf",
        upfs=current_upfs + 1,
        traffic_gbps_override=predicted_traffic_gbps,
    )
    twin.run_scenario(
        f"plus_2_upf",
        upfs=current_upfs + 2,
        traffic_gbps_override=predicted_traffic_gbps,
    )

    # Step 4: compare
    rows = twin.compare("observed", "forecast", "plus_1_upf", "plus_2_upf")
    print(f"\n{'state':<14}{'upfs':>6}{'traffic_gbps':>14}{'packet_loss_%':>15}{'latency_ms':>12}")
    for name, s in rows.items():
        print(f"{name:<14}{s.upf_instances:>6}{s.traffic_gbps:>14}{s.packet_loss_percent:>15}{s.latency_ms:>12}")

    print(f"\nSaved to {args.state_file} (version {forecast.version} and later)")


if __name__ == "__main__":
    main()
