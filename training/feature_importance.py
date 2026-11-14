"""
Quick check: which features did the trained XGBoost model actually lean on?

Uses the model's built-in 'gain' importance -- how much each feature
reduced prediction error when the model split on it, averaged across all
its decision trees. Higher = the model relied on it more.
"""

import argparse
import json
from pathlib import Path

import joblib


def main():
    parser = argparse.ArgumentParser(description="Show XGBoost feature importance")
    parser.add_argument("--models-dir", type=str, default="models")
    parser.add_argument("--top", type=int, default=15)
    args = parser.parse_args()

    models_dir = Path(args.models_dir)
    model = joblib.load(models_dir / "xgb_v1.joblib")
    feature_names = json.loads((models_dir / "xgb_v1_feature_names.json").read_text())

    importances = model.get_booster().get_score(importance_type="gain")
    # xgboost sometimes names features f0, f1, ... internally and sometimes
    # keeps the real column names (depends on how it was fit) -- handle both.
    if all(k.startswith("f") and k[1:].isdigit() for k in importances):
        named = {feature_names[int(k[1:])]: v for k, v in importances.items()}
    else:
        named = dict(importances)
    ranked = sorted(named.items(), key=lambda x: x[1], reverse=True)

    total = sum(v for _, v in ranked)
    print(f"{'feature':<28}{'gain':>12}{'share':>10}")
    print("-" * 50)
    for name, gain in ranked[: args.top]:
        print(f"{name:<28}{gain:>12.1f}{gain / total * 100:>9.1f}%")

    missing = set(feature_names) - set(named)
    if missing:
        print(f"\n(never used in any split: {sorted(missing)})")


if __name__ == "__main__":
    main()
