"""
Phase 7: Data preprocessing and feature engineering.

Input: the Phase 6 dataset (dataset_v1.csv — one row per minute per
scenario, already carrying the 15-min-ahead target).

Output: a model-ready CSV with time features, lag/rolling features, a
'split' column (train/val/test), and a JSON file documenting exactly what
was done, per Plan.txt Phase 7's deliverable: "A repeatable preprocessing
script that creates model-ready features without data leakage."

All lag, rolling and growth-rate features are computed PER SCENARIO
(groupby('scenario')), never across scenarios — each scenario is its own
independent time series. The chronological train/val/test split is also
done per scenario, then concatenated, so every split contains all 8
scenarios rather than the test set being entirely one scenario's tail.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

SPLIT_RATIOS = {"train": 0.70, "val": 0.15, "test": 0.15}
LAG_MINUTES = [1, 5, 15, 30]
ROLLING_WINDOWS_MEAN = [5, 15]
ROLLING_WINDOWS_STD = [15]


def clean(df):
    """Step 1: clean. Report-and-flag rather than silently guess."""
    report = {}

    before = len(df)
    df = df.drop_duplicates(subset=["scenario", "timestamp"]).reset_index(drop=True)
    report["duplicates_removed"] = before - len(df)

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df.sort_values(["scenario", "timestamp"]).reset_index(drop=True)

    # Check for missing one-minute intervals within each scenario's series.
    gaps = {}
    for scenario, group in df.groupby("scenario"):
        diffs = group["timestamp"].diff().dropna()
        bad = (diffs != pd.Timedelta(minutes=1)).sum()
        if bad:
            gaps[scenario] = int(bad)
    report["missing_interval_gaps_by_scenario"] = gaps

    # Validate numeric ranges that must hold by construction.
    range_violations = {}
    checks = {
        "users": df["users"] >= 0,
        "traffic_gbps": df["traffic_gbps"] >= 0,
        "throughput_gbps": df["throughput_gbps"] >= 0,
        "packet_loss_pct": df["packet_loss_pct"].between(0, 100),
        "unserved_demand_pct": df["unserved_demand_pct"].between(0, 100),
        "throughput_not_exceeding_traffic": df["throughput_gbps"] <= df["traffic_gbps"] + 1e-6,
    }
    for name, ok in checks.items():
        n_bad = int((~ok).sum())
        if n_bad:
            range_violations[name] = n_bad
    report["range_violations"] = range_violations
    if range_violations:
        raise ValueError(f"Range validation failed, refusing to proceed silently: {range_violations}")

    # Flag outliers per scenario (z-score on traffic_gbps) instead of
    # deleting them — Plan.txt: "Investigate outliers rather than
    # automatically deleting them."
    df["traffic_outlier_flag"] = False
    for scenario, group in df.groupby("scenario"):
        mu, sigma = group["traffic_gbps"].mean(), group["traffic_gbps"].std()
        if sigma > 0:
            z = (group["traffic_gbps"] - mu).abs() / sigma
            df.loc[group.index[z > 4], "traffic_outlier_flag"] = True
    report["outliers_flagged"] = int(df["traffic_outlier_flag"].sum())

    return df, report


def add_time_features(df):
    """Step 2: time features."""
    df["hour_of_day"] = df["timestamp"].dt.hour
    df["day_of_week"] = df["timestamp"].dt.dayofweek  # 0=Mon
    df["is_weekend"] = df["day_of_week"].isin([5, 6]).astype(int)
    return df


def add_lag_features(df):
    """Step 3: lag features, computed per scenario so no scenario's history
    leaks into another's lag columns."""
    grouped = df.groupby("scenario")["traffic_gbps"]

    for lag in LAG_MINUTES:
        df[f"traffic_lag_{lag}"] = grouped.shift(lag)

    for window in ROLLING_WINDOWS_MEAN:
        df[f"traffic_mean_{window}"] = grouped.transform(
            lambda s, w=window: s.rolling(window=w, min_periods=w).mean()
        )
    for window in ROLLING_WINDOWS_STD:
        df[f"traffic_std_{window}"] = grouped.transform(
            lambda s, w=window: s.rolling(window=w, min_periods=w).std()
        )

    users_grouped = df.groupby("scenario")["users"]
    prev_users = users_grouped.shift(1)
    df["user_growth_rate"] = np.where(
        prev_users > 0, (df["users"] - prev_users) / prev_users, 0.0
    )

    # Rows at the start of each scenario don't have 30 minutes of history
    # yet (the longest lag/window) — drop them rather than impute, since
    # a filled-in fake lag would mislead the model about real history.
    feature_cols = [f"traffic_lag_{lag}" for lag in LAG_MINUTES] + \
        [f"traffic_mean_{w}" for w in ROLLING_WINDOWS_MEAN] + \
        [f"traffic_std_{w}" for w in ROLLING_WINDOWS_STD]
    before = len(df)
    df = df.dropna(subset=feature_cols).reset_index(drop=True)
    dropped_for_warmup = before - len(df)

    return df, dropped_for_warmup


def chronological_split(df):
    """Step 4: split chronologically, per scenario, 70/15/15 — never
    shuffled, so val/test always come strictly after train in time."""
    parts = []
    for scenario, group in df.groupby("scenario"):
        group = group.sort_values("timestamp").reset_index(drop=True)
        n = len(group)
        n_train = int(n * SPLIT_RATIOS["train"])
        n_val = int(n * SPLIT_RATIOS["val"])

        group["split"] = "test"
        group.loc[:n_train - 1, "split"] = "train"
        group.loc[n_train:n_train + n_val - 1, "split"] = "val"
        parts.append(group)

    return pd.concat(parts, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description="Phase 7: preprocess the Phase 6 dataset")
    parser.add_argument("--in", dest="in_path", type=str, default="dataset_v1.csv")
    parser.add_argument("--out", type=str, default="processed_v1.csv")
    parser.add_argument("--config-out", type=str, default="preprocessing_config.json")
    args = parser.parse_args()

    df = pd.read_csv(args.in_path)
    df, clean_report = clean(df)
    df = add_time_features(df)
    df, dropped_for_warmup = add_lag_features(df)
    df = chronological_split(df)

    df.to_csv(args.out, index=False)

    config = {
        "input_file": args.in_path,
        "output_file": args.out,
        "split_ratios": SPLIT_RATIOS,
        "lag_minutes": LAG_MINUTES,
        "rolling_mean_windows": ROLLING_WINDOWS_MEAN,
        "rolling_std_windows": ROLLING_WINDOWS_STD,
        "rows_dropped_for_warmup": dropped_for_warmup,
        "final_row_count": len(df),
        "split_counts": df["split"].value_counts().to_dict(),
        "clean_report": clean_report,
    }
    Path(args.config_out).write_text(json.dumps(config, indent=2))

    print(f"Clean report: {json.dumps(clean_report, indent=2)}")
    print(f"Dropped {dropped_for_warmup} warm-up rows (not enough history for 30-min lag yet)")
    print(f"Final rows: {len(df)}  Split counts: {df['split'].value_counts().to_dict()}")
    print(f"Saved {args.out} and {args.config_out}")


if __name__ == "__main__":
    main()
