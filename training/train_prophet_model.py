"""
Phase 19b (model exploration): trains Facebook Prophet as a second
forecasting model, alongside the project's primary XGBoost model and the
naive last-value baseline -- so the README can show the project actually
compared more than one modeling approach, not just "ML vs. nothing."

Why per-scenario models, not one Prophet model over the whole file:
processed_v1.csv's 8 scenarios all share the SAME timestamp range (they are
8 parallel synthetic runs, not one sequential history -- confirmed: every
scenario spans 2026-10-11 16:03 -> 2026-10-18 15:17). A single ds->y Prophet
model can't tell those 8 overlapping values at the same timestamp apart.
XGBoost handles this via a one-hot `scenario` feature; the fair Prophet
equivalent is one model per scenario, fit only on that scenario's own
chronological train split, which is what this script does.

Run (after preprocessing, i.e. processed_v1.csv must exist):
    python3 training/train_prophet_model.py --in processed_v1.csv
Writes training/prophet_results.csv and prints a summary comparable to
train_models.py's baseline/XGBoost MAE numbers on the same test split.
"""
import argparse
import logging
from pathlib import Path

import pandas as pd
from prophet import Prophet
from sklearn.metrics import mean_absolute_error, mean_squared_error

logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
logging.getLogger("prophet").setLevel(logging.WARNING)

ROOT = Path(__file__).resolve().parent.parent
HORIZON = pd.Timedelta(minutes=15)


def run_scenario(df_scenario):
    df_scenario = df_scenario.sort_values("timestamp").reset_index(drop=True)
    train = df_scenario[df_scenario["split"] == "train"]
    test = df_scenario[df_scenario["split"].isin(["val", "test"])].copy()

    m = Prophet(daily_seasonality=True, weekly_seasonality=False, yearly_seasonality=False)
    m.fit(train[["timestamp", "traffic_gbps"]].rename(columns={"timestamp": "ds", "traffic_gbps": "y"}))

    future = pd.DataFrame({"ds": test["timestamp"] + HORIZON})
    forecast = m.predict(future)
    test["prophet_pred"] = forecast["yhat"].values
    return test


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="infile", default="processed_v1.csv")
    args = ap.parse_args()

    df = pd.read_csv(ROOT / args.infile)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_localize(None)

    all_test_rows = []
    for scenario in sorted(df["scenario"].unique()):
        print(f"Fitting Prophet for scenario: {scenario}")
        scenario_df = df[df["scenario"] == scenario]
        all_test_rows.append(run_scenario(scenario_df))

    combined = pd.concat(all_test_rows, ignore_index=True)
    test_only = combined[combined["split"] == "test"]

    y_true = test_only["target_traffic_gbps_t_plus_15m"]
    prophet_mae = mean_absolute_error(y_true, test_only["prophet_pred"])
    prophet_rmse = mean_squared_error(y_true, test_only["prophet_pred"]) ** 0.5
    baseline_mae = mean_absolute_error(y_true, test_only["traffic_gbps"])

    print()
    print("=== Prophet (per-scenario) vs. naive baseline, test split ===")
    print(f"  baseline (last value): MAE={baseline_mae:.4f} Gbps")
    print(f"  Prophet:               MAE={prophet_mae:.4f} Gbps  RMSE={prophet_rmse:.4f} Gbps")
    print(f"  Prophet vs. baseline:  {(1 - prophet_mae / baseline_mae) * 100:+.1f}% MAE change")

    out = pd.DataFrame([{
        "model": "prophet_per_scenario",
        "test_mae": round(prophet_mae, 4),
        "test_rmse": round(prophet_rmse, 4),
        "baseline_mae": round(baseline_mae, 4),
        "mae_improvement_pct_vs_baseline": round((1 - prophet_mae / baseline_mae) * 100, 2),
        "n_test_rows": len(test_only),
    }])
    out_path = ROOT / "training" / "prophet_results.csv"
    out.to_csv(out_path, index=False)
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
