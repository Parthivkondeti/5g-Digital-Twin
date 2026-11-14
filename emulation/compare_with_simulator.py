"""
Phase 4 deliverable: check whether the Python simulator's assumptions are
reasonable, using the real measurements from run_emulation.py.

simulator.py assumes throughput is capped exactly at the configured
bandwidth (bottleneck_capacity_mbps = min(bandwidth, upf_capacity)), with
no protocol overhead and no ramp-up cost. Real networks never hit 100% of
the nominal link rate -- TCP/iperf3 overhead, connection setup, and
measurement windowing all eat into it. This script quantifies exactly how
big that gap actually is, using real measurements, not a guess.

It does NOT try to force an exact numeric match between the two systems --
they use different traffic-generation assumptions (the emulator saturates
a link with real hosts; the simulator computes demand from a user count).
What it checks is the specific claim the simulator makes about capacity:
does real throughput approach the configured bandwidth, and by how much
does it fall short.
"""

import argparse
import csv
from pathlib import Path


def load_emulation_results(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def compare(emulation_rows):
    print(f"{'scenario':<20}{'configured_bw':>15}{'measured_tput':>15}{'efficiency':>12}{'measured_latency':>18}{'measured_loss':>15}")
    print("-" * 95)

    efficiencies = []
    for row in emulation_rows:
        configured_bw = float(row["configured_bandwidth_mbps"])
        measured_tput = float(row["measured_throughput_mbps"]) if row["measured_throughput_mbps"] else None
        if measured_tput is None:
            continue
        efficiency_pct = measured_tput / configured_bw * 100
        efficiencies.append(efficiency_pct)

        print(f"{row['scenario']:<20}{configured_bw:>13.1f}M{measured_tput:>13.2f}M"
              f"{efficiency_pct:>11.1f}%{row['measured_latency_ms']:>16}ms{row['measured_packet_loss_percent']:>13}%")

    if efficiencies:
        avg_eff = sum(efficiencies) / len(efficiencies)
        print(f"\nAverage real throughput achieved vs. configured bandwidth: {avg_eff:.1f}%")
        print(f"simulator.py currently assumes 100% -- i.e. it is "
              f"{100 - avg_eff:.1f} percentage points more optimistic than measured reality, "
              f"on this specific emulated topology.")
        print("This does not mean the simulator is 'wrong' -- it means its capacity figures "
              "are an upper bound, not an exact prediction. Worth stating explicitly in the report "
              "rather than implying the simulator's numbers are measured fact.")


def main():
    parser = argparse.ArgumentParser(description="Compare Mininet measurements against simulator.py's assumptions")
    parser.add_argument("--in", dest="in_path", type=str, default="emulation_results.csv")
    args = parser.parse_args()

    if not Path(args.in_path).exists():
        raise SystemExit(f"{args.in_path} not found -- run emulation/run_emulation.py first.")

    rows = load_emulation_results(args.in_path)
    compare(rows)


if __name__ == "__main__":
    main()
