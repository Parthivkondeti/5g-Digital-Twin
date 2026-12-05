"""
Continuous ingestion of real traffic data into the Digital Twin.

Honest framing, stated once here rather than scattered in comments:
there is no live 5G network anywhere in this project. This script makes
a HISTORICAL real dataset behave as if it were arriving continuously, by
replaying its rows on a timer -- the standard, honest way to simulate
"live" ingestion when no real-time infrastructure exists. Each row is a
genuinely real measurement; only the timing (arriving now, on a loop) is
simulated.

Expected input CSV schema (minimal, works for any real traffic dataset
once resampled to this shape -- see live/README.md for how to adapt the
Telecom Italia dataset specifically):
    timestamp, traffic_mbps

bandwidth_mbps and upfs are not part of the real dataset (it has no
concept of your hypothetical network's provisioning) -- they're supplied
as CLI arguments representing "what capacity would we provision to serve
this real demand," matching how every other phase in this project
separates "demand" from "the configuration serving it."

Usage:
    python3 live/ingest.py --in real_traffic.csv --bandwidth-mbps 10000 \
        --upfs 5 --source-label telecom_italia_grid42 --speed 60
    (--speed 60 compresses 60 real seconds into 1 wall-clock second --
    use --speed 1 for genuine real-time pacing, which is slow to watch
    but the honest default)
"""

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from digital_twin.twin import DigitalTwin


def main():
    parser = argparse.ArgumentParser(description="Continuously ingest a real traffic dataset into the twin")
    parser.add_argument("--in", dest="in_path", type=str, required=True,
                         help="CSV with columns: timestamp, traffic_mbps")
    parser.add_argument("--bandwidth-mbps", type=float, required=True,
                         help="Provisioned bandwidth to evaluate this real demand against")
    parser.add_argument("--upfs", type=int, required=True,
                         help="Provisioned UPF count to evaluate this real demand against")
    parser.add_argument("--source-label", type=str, default="real_data",
                         help="Tag for where this data came from, e.g. 'telecom_italia_milan'")
    parser.add_argument("--state-file", type=str, default="digital_twin_state.json")
    parser.add_argument("--speed", type=float, default=60.0,
                         help="Playback speed multiplier. 1.0 = real-time (honest but slow). "
                              "60.0 = compress 60 real seconds into 1 wall-clock second.")
    parser.add_argument("--interval-seconds", type=float, default=None,
                         help="Override: fixed seconds between rows, ignoring --speed and timestamps.")
    parser.add_argument("--limit", type=int, default=None, help="Stop after this many rows (for testing).")
    args = parser.parse_args()

    df = pd.read_csv(args.in_path, parse_dates=["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)
    if args.limit:
        df = df.head(args.limit)

    twin = DigitalTwin(state_file=args.state_file)

    print(f"Ingesting {len(df)} rows from {args.in_path} as source '{args.source_label}'")
    prev_timestamp = None
    for i, row in df.iterrows():
        if args.interval_seconds is not None:
            wait = args.interval_seconds
        elif prev_timestamp is not None:
            real_gap_seconds = (row["timestamp"] - prev_timestamp).total_seconds()
            wait = max(0, real_gap_seconds / args.speed)
        else:
            wait = 0
        time.sleep(wait)
        prev_timestamp = row["timestamp"]

        state = twin.observe_real_traffic(
            traffic_mbps=float(row["traffic_mbps"]),
            bandwidth_mbps=args.bandwidth_mbps,
            upfs=args.upfs,
            timestamp=row["timestamp"].isoformat(),
            source_label=args.source_label,
        )
        print(f"  [{i + 1}/{len(df)}] {state.timestamp}  traffic={state.traffic_gbps}Gbps  "
              f"packet_loss={state.packet_loss_percent}%  latency={state.latency_ms}ms")

    print(f"Done. {len(df)} real observations added to {args.state_file}")


if __name__ == "__main__":
    main()
