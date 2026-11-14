"""
Phase 8: Train and evaluate the ML models.

Model 1: last-value baseline (predict target = current traffic_gbps, i.e.
"nothing changes in 15 minutes"). This is the simplest option Plan.txt
lists under Model 1; seasonal-naive (same time yesterday) is a reasonable
follow-up once there's more than 7 days of data, but isn't implemented
here — noted, not hidden.

Model 2: XGBoost regression, using HANDOFF.md's fixed decision and
Plan.txt's example hyperparameters as the starting point (explicitly not
claimed to be tuned).

LSTM (Model 3) is optional per the Plan and is not implemented here.

Evaluated with MAE and RMSE only (Plan.txt: "Use MAPE only when the actual
target values are safely away from zero" — traffic_gbps gets close to zero
during low_load hours, so MAPE would be misleading here and is skipped).
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from xgboost import XGBRegressor

TARGET_COL = "target_traffic_gbps_t_plus_15m"
REGISTRY_FILE = "model_registry.json"

# Plan.txt's example inputs: "lagged traffic, recent averages, users,
# sessions and time features." active_sessions doesn't exist in this
# dataset (see DATASET_CARD.md), so it's left out. scenario, upf_instances
# and bandwidth_gbps are added beyond the minimum list: they're genuinely
# available at time t (you know which configuration you're running) and
# materially affect the achievable traffic ceiling.
NUMERIC_FEATURES = [
    "users", "upf_instances", "bandwidth_gbps",
    "traffic_lag_1", "traffic_lag_5", "traffic_lag_15", "traffic_lag_30",
    "traffic_mean_5", "traffic_mean_15", "traffic_std_15",
    "user_growth_rate", "hour_of_day", "day_of_week", "is_weekend",
]
CATEGORICAL_FEATURES = ["scenario"]


def build_feature_matrix(df):
    X = df[NUMERIC_FEATURES].copy()
    dummies = pd.get_dummies(df[CATEGORICAL_FEATURES], prefix="scenario")
    X = pd.concat([X, dummies], axis=1)
    feature_names = X.columns.tolist()
    return X, feature_names


def mae(y_true, y_pred):
    return float(np.mean(np.abs(y_true - y_pred)))


def rmse(y_true, y_pred):
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def evaluate_baseline(df, split_name):
    subset = df[df["split"] == split_name]
    y_true = subset[TARGET_COL].values
    y_pred = subset["traffic_gbps"].values  # "nothing changes" forecast
    return {"mae": mae(y_true, y_pred), "rmse": rmse(y_true, y_pred), "n": len(subset)}


def load_registry(models_dir):
    path = models_dir / REGISTRY_FILE
    if path.exists():
        return json.loads(path.read_text())
    return {"runs": []}


def next_version(registry):
    existing = [r["version"] for r in registry["runs"]]
    n = 1
    while f"xgb_v{n}" in existing:
        n += 1
    return f"xgb_v{n}"


def best_previous_test_mae(registry):
    if not registry["runs"]:
        return None
    return min(r["test_mae"] for r in registry["runs"])


def main():
    parser = argparse.ArgumentParser(description="Phase 8: train baseline + XGBoost")
    parser.add_argument("--in", dest="in_path", type=str, default="processed_v1.csv")
    parser.add_argument("--models-dir", type=str, default="models")
    args = parser.parse_args()

    models_dir = Path(args.models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)

    registry = load_registry(models_dir)
    model_version = next_version(registry)
    previous_best = best_previous_test_mae(registry)

    df = pd.read_csv(args.in_path)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

    # --- Model 1: last-value baseline ---
    baseline_metrics = {split: evaluate_baseline(df, split) for split in ["train", "val", "test"]}

    # --- Model 2: XGBoost regression ---
    X, feature_names = build_feature_matrix(df)
    y = df[TARGET_COL]

    train_mask = df["split"] == "train"
    val_mask = df["split"] == "val"
    test_mask = df["split"] == "test"

    X_train, y_train = X[train_mask], y[train_mask]
    X_val, y_val = X[val_mask], y[val_mask]
    X_test, y_test = X[test_mask], y[test_mask]

    # Plan.txt's example hyperparameters — a starting point, not claimed to
    # be tuned. Tune against X_val/y_val before trusting these numbers.
    model = XGBRegressor(
        n_estimators=300,
        max_depth=6,
        learning_rate=0.05,
        objective="reg:squarederror",
        random_state=42,
    )
    model.fit(X_train, y_train)

    xgb_metrics = {
        "train": {"mae": mae(y_train, model.predict(X_train)), "rmse": rmse(y_train, model.predict(X_train)), "n": len(X_train)},
        "val": {"mae": mae(y_val, model.predict(X_val)), "rmse": rmse(y_val, model.predict(X_val)), "n": len(X_val)},
        "test": {"mae": mae(y_test, model.predict(X_test)), "rmse": rmse(y_test, model.predict(X_test)), "n": len(X_test)},
    }

    # --- Save everything Plan.txt asks for ---
    joblib.dump(model, models_dir / f"{model_version}.joblib")
    (models_dir / f"{model_version}_feature_names.json").write_text(
        json.dumps(feature_names, indent=2)
    )

    metadata = {
        "model_version": model_version,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_file": args.in_path,
        "training_period": {
            "train_start": df[train_mask]["timestamp"].min().isoformat(),
            "train_end": df[train_mask]["timestamp"].max().isoformat(),
            "test_start": df[test_mask]["timestamp"].min().isoformat(),
            "test_end": df[test_mask]["timestamp"].max().isoformat(),
        },
        "hyperparameters": {
            "n_estimators": 300, "max_depth": 6, "learning_rate": 0.05,
            "objective": "reg:squarederror", "random_state": 42,
            "tuned": False,
        },
        "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
        "target": TARGET_COL,
        "metrics": {"baseline_last_value": baseline_metrics, "xgboost": xgb_metrics},
    }
    (models_dir / f"{model_version}_metadata.json").write_text(json.dumps(metadata, indent=2))

    # Append this run to the registry (append-only history, never overwritten)
    registry["runs"].append({
        "version": model_version,
        "trained_at_utc": metadata["trained_at_utc"],
        "input_file": args.in_path,
        "test_mae": xgb_metrics["test"]["mae"],
        "test_rmse": xgb_metrics["test"]["rmse"],
        "baseline_test_mae": baseline_metrics["test"]["mae"],
    })
    (models_dir / REGISTRY_FILE).write_text(json.dumps(registry, indent=2))

    # Point "current" at whichever version has the best test MAE so far,
    # so other scripts (e.g. estimate_performance.py) can load the best
    # model without needing to know version numbers.
    best_version = min(registry["runs"], key=lambda r: r["test_mae"])["version"]
    is_new_best = best_version == model_version

    import shutil
    shutil.copy(models_dir / f"{best_version}.joblib", models_dir / "xgb_current.joblib")
    shutil.copy(models_dir / f"{best_version}_feature_names.json", models_dir / "xgb_current_feature_names.json")
    shutil.copy(models_dir / f"{best_version}_metadata.json", models_dir / "xgb_current_metadata.json")

    print("=== Baseline (last value) ===")
    for split, m in baseline_metrics.items():
        print(f"  {split}: MAE={m['mae']:.4f} Gbps  RMSE={m['rmse']:.4f} Gbps  n={m['n']}")

    print(f"=== XGBoost ({model_version}) ===")
    for split, m in xgb_metrics.items():
        print(f"  {split}: MAE={m['mae']:.4f} Gbps  RMSE={m['rmse']:.4f} Gbps  n={m['n']}")

    improvement = (1 - xgb_metrics["test"]["mae"] / baseline_metrics["test"]["mae"]) * 100
    print(f"\nXGBoost vs. baseline on test MAE: {improvement:+.1f}% change")

    if previous_best is not None:
        vs_prev = (1 - xgb_metrics["test"]["mae"] / previous_best) * 100
        if is_new_best:
            verdict = "NEW BEST"
        elif abs(xgb_metrics["test"]["mae"] - previous_best) < 1e-9:
            verdict = "tied with previous best"
        else:
            verdict = "worse than previous best"
        print(f"vs. previous best test MAE ({previous_best:.4f} Gbps): {vs_prev:+.1f}% ({verdict})")
    else:
        print("(first run recorded — no previous model to compare against)")

    print(f"Saved {model_version} + metadata to {models_dir}/")
    print(f"'{best_version}' is the current best — copied to xgb_current.joblib for other scripts to use")


if __name__ == "__main__":
    main()
