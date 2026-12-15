"""
Generates the results chart used in the README: XGBoost forecast vs. the
last-value naive baseline, on the real held-out test split.

Run after train_models.py (needs models/xgb_current_metadata.json and the
same processed_v1.csv) via:
    python3 training/make_results_chart.py
Writes results_chart.png to the repo root.
"""
import json
from pathlib import Path

import joblib
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.use("Agg")

# dataviz skill palette (categorical slots 1 & 2), fixed assignment throughout
BLUE = "#257de0"     # slot 1 -- XGBoost
ORANGE = "#f47230"   # slot 2 -- baseline
INK = "#191919"
INK_SECONDARY = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"

ROOT = Path(__file__).resolve().parent.parent


def main():
    df = pd.read_csv(ROOT / "processed_v1.csv")
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

    metadata = json.loads((ROOT / "models" / "xgb_current_metadata.json").read_text())
    model = joblib.load(ROOT / "models" / "xgb_current.joblib")
    feature_names = json.loads((ROOT / "models" / "xgb_current_feature_names.json").read_text())

    test = df[df["split"] == "test"].copy()
    X = test[[c for c in feature_names if c in test.columns]].copy()
    dummies = pd.get_dummies(test[["scenario"]], prefix="scenario")
    X = pd.concat([X, dummies], axis=1).reindex(columns=feature_names, fill_value=0)

    test["xgb_pred"] = model.predict(X)
    test["baseline_pred"] = test["traffic_gbps"]  # "nothing changes" forecast
    y_true = test["target_traffic_gbps_t_plus_15m"]

    base_metrics = metadata["metrics"]["baseline_last_value"]["test"]
    xgb_metrics = metadata["metrics"]["xgboost"]["test"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), facecolor="white")
    fig.subplots_adjust(wspace=0.32, bottom=0.16, top=0.86, left=0.08, right=0.97)

    # --- Panel 1: MAE comparison (bar chart) ---
    prophet_path = ROOT / "training" / "prophet_results.csv"
    labels = ["Baseline\n(last value)", "XGBoost"]
    values = [base_metrics["mae"], xgb_metrics["mae"]]
    colors = [ORANGE, BLUE]
    if prophet_path.exists():
        prophet_mae = pd.read_csv(prophet_path)["test_mae"].iloc[0]
        labels.insert(1, "Prophet\n(seasonality only)")
        values.insert(1, prophet_mae)
        colors.insert(1, "#ee7fac")  # categorical slot 5, magenta -- a 3rd distinct identity
    bars = ax1.bar(labels, values, color=colors, width=0.55, zorder=3)
    for bar, v in zip(bars, values):
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.003, f"{v:.4f} Gbps",
                  ha="center", va="bottom", fontsize=10.5, color=INK, fontweight="bold")
    improvement = (1 - xgb_metrics["mae"] / base_metrics["mae"]) * 100
    ax1.set_ylabel("Test MAE (Gbps, lower is better)", fontsize=10, color=INK_SECONDARY)
    ax1.set_title(f"Forecast error -- XGBoost cuts MAE {improvement:.1f}%", fontsize=11.5, color=INK, pad=12)
    ax1.set_ylim(0, max(values) * 1.28)
    ax1.spines[["top", "right", "left"]].set_visible(False)
    ax1.spines["bottom"].set_color(AXIS)
    ax1.tick_params(axis="x", colors=INK, labelsize=10)
    ax1.tick_params(axis="y", colors=INK_SECONDARY, labelsize=9)
    ax1.yaxis.grid(True, color=GRID, zorder=0, linewidth=0.9)
    ax1.set_axisbelow(True)

    # --- Panel 2: actual vs. predicted, a sample window of the test set ---
    window = test.sort_values("timestamp").iloc[400:496]
    x = np.arange(len(window))
    ax2.plot(x, y_true.loc[window.index], color=INK, linewidth=1.6, label="Actual", zorder=4)
    ax2.plot(x, window["baseline_pred"], color=ORANGE, linewidth=1.4, linestyle="--",
             label="Baseline", alpha=0.9, zorder=3)
    ax2.plot(x, window["xgb_pred"], color=BLUE, linewidth=1.6, label="XGBoost", zorder=3)
    ax2.set_title("15-min-ahead traffic forecast, sample test window", fontsize=11.5, color=INK, pad=12)
    ax2.set_ylabel("Traffic (Gbps)", fontsize=10, color=INK_SECONDARY)
    ax2.set_xlabel("Time step (1-minute resolution)", fontsize=10, color=INK_SECONDARY)
    ax2.spines[["top", "right"]].set_visible(False)
    ax2.spines[["bottom", "left"]].set_color(AXIS)
    ax2.tick_params(colors=INK_SECONDARY, labelsize=9)
    ax2.yaxis.grid(True, color=GRID, zorder=0, linewidth=0.9)
    ax2.set_axisbelow(True)
    legend = ax2.legend(loc="upper left", frameon=False, fontsize=9.5, labelcolor=INK)

    out_path = ROOT / "results_chart.png"
    fig.savefig(out_path, dpi=160)
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
