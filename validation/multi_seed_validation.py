"""
Phase 19 (closing the stated gap): everything in
`compare_optimization_strategies.py` reflects a single dataset seed/run --
VALIDATION_REPORT.md said so explicitly ("No statistical significance
testing across multiple random seeds"). This script closes that gap: it
reruns the ENTIRE pipeline (Phase 6 dataset build -> Phase 7 preprocessing
-> Phase 8 XGBoost training -> Phase 19 strategy comparison) across
several random seeds, in isolated scratch directories, and reports the
mean +/- standard deviation of every metric across seeds instead of one
run's numbers.

This is slower than the single-seed script (each seed reruns dataset
generation and model training, not just the comparison), but still fast in
absolute terms -- see the printed per-seed timing.

Usage:
    python3 validation/multi_seed_validation.py --seeds 42 7 123 2024 99
"""

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def run_pipeline_for_seed(seed: int, scratch_dir: Path) -> Path:
    """Runs Phases 6-8 for one seed into an isolated directory, then Phase
    19's own comparison script against that seed's model. Returns the path
    to that seed's strategy_comparison.csv."""
    scratch_dir.mkdir(parents=True, exist_ok=True)
    dataset_csv = scratch_dir / "dataset.csv"
    processed_csv = scratch_dir / "processed.csv"
    models_dir = scratch_dir / "models"
    comparison_csv = scratch_dir / "strategy_comparison.csv"

    steps = [
        [sys.executable, "dataset/build_dataset.py", "--days", "7", "--seed", str(seed), "--out", str(dataset_csv)],
        [sys.executable, "preprocessing/preprocess.py", "--in", str(dataset_csv), "--out", str(processed_csv)],
        [sys.executable, "training/train_models.py", "--in", str(processed_csv), "--models-dir", str(models_dir)],
        [sys.executable, "validation/compare_optimization_strategies.py",
         "--in", str(processed_csv), "--models-dir", str(models_dir), "--out", str(comparison_csv)],
    ]
    for step in steps:
        result = subprocess.run(step, cwd=ROOT, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stdout)
            print(result.stderr, file=sys.stderr)
            raise SystemExit(f"Step failed for seed {seed}: {' '.join(step)}")
    return comparison_csv


def main():
    parser = argparse.ArgumentParser(description="Phase 19: multi-seed statistical validation")
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 7, 123, 2024, 99])
    parser.add_argument("--scratch-root", type=str, default="/tmp/multi_seed_validation")
    parser.add_argument("--out", type=str, default="validation/multi_seed_results.csv")
    parser.add_argument("--keep-scratch", action="store_true", help="Don't delete per-seed scratch dirs when done")
    args = parser.parse_args()

    scratch_root = Path(args.scratch_root)
    all_rows = []
    timings = []

    for seed in args.seeds:
        t0 = time.time()
        comparison_csv = run_pipeline_for_seed(seed, scratch_root / f"seed_{seed}")
        elapsed = time.time() - t0
        timings.append((seed, elapsed))
        df = pd.read_csv(comparison_csv)
        df["seed"] = seed
        all_rows.append(df)
        print(f"seed={seed} done in {elapsed:.1f}s")

    combined = pd.concat(all_rows, ignore_index=True)

    agg = combined.groupby("strategy").agg(
        avg_upfs_mean=("avg_upfs", "mean"), avg_upfs_std=("avg_upfs", "std"),
        avg_latency_ms_mean=("avg_latency_ms", "mean"), avg_latency_ms_std=("avg_latency_ms", "std"),
        avg_packet_loss_pct_mean=("avg_packet_loss_pct", "mean"), avg_packet_loss_pct_std=("avg_packet_loss_pct", "std"),
        worst_packet_loss_pct_mean=("worst_packet_loss_pct", "mean"), worst_packet_loss_pct_std=("worst_packet_loss_pct", "std"),
    ).round(3).reset_index()

    # Keep strategy ordering meaningful (fixed -> threshold -> predictive) rather than alphabetical
    order = {"fixed_allocation": 0, "threshold_reactive": 1, "predictive_optimizer": 2}
    agg = agg.sort_values("strategy", key=lambda s: s.map(order)).reset_index(drop=True)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    agg.to_csv(args.out, index=False)
    combined.to_csv(Path(args.out).with_name("multi_seed_raw_per_run.csv"), index=False)

    print(f"\n=== Aggregated across {len(args.seeds)} seeds {args.seeds} ===\n")
    print(agg.to_string(index=False))
    print(f"\nSaved aggregated results to {args.out}")
    print(f"Saved raw per-seed rows to {Path(args.out).with_name('multi_seed_raw_per_run.csv')}")
    print(f"\nTotal wall time: {sum(t for _, t in timings):.1f}s across {len(timings)} seeds "
          f"(avg {sum(t for _, t in timings)/len(timings):.1f}s/seed)")

    if not args.keep_scratch:
        shutil.rmtree(scratch_root, ignore_errors=True)


if __name__ == "__main__":
    main()
