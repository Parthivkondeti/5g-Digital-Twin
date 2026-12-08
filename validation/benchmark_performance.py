"""y
Phase 19, Part D: real runtime performance measurements. Run this
yourself to reproduce the numbers in validation/VALIDATION_REPORT.md --
they will vary slightly by machine, but the relative picture (everything
is sub-millisecond to a few milliseconds) should hold.
"""

import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from simulator import simulate_hour
from digital_twin.optimizer import optimize, OptimizationConstraints
from performance.estimate_performance import load_model, build_feature_matrix


def main():
    N = 10000
    t0 = time.perf_counter()
    for _ in range(N):
        simulate_hour(1000, 5000, 2)
    t1 = time.perf_counter()
    print(f"simulate_hour(): {(t1 - t0) / N * 1000:.4f} ms/call (avg over {N} calls)")

    constraints = OptimizationConstraints(min_upfs=1, max_upfs=10)
    N = 1000
    t0 = time.perf_counter()
    for _ in range(N):
        optimize(5000, 10000, constraints)
    t1 = time.perf_counter()
    print(f"optimize() full search (10 candidates): {(t1 - t0) / N * 1000:.4f} ms/call")

    model, feature_names = load_model("models")
    df = pd.read_csv("processed_v1.csv").head(100)
    X = build_feature_matrix(df, feature_names)

    N = 100
    t0 = time.perf_counter()
    for _ in range(N):
        model.predict(X.iloc[[0]])
    t1 = time.perf_counter()
    print(f"model.predict(), single row: {(t1 - t0) / N * 1000:.4f} ms/call")

    t0 = time.perf_counter()
    model.predict(X)
    t1 = time.perf_counter()
    print(f"model.predict(), {len(X)} rows batched: {(t1 - t0) * 1000:.4f} ms total")


if __name__ == "__main__":
    main()
