"""
Phase 4: Add network emulation with Mininet.

Builds the topology Plan.txt specifies:
    Host A ---\
    Host B ----+-- Switch -- Server
    Host C ---/

Varies network conditions (bandwidth, delay, packet loss) using Linux tc
via Mininet's TCLink, generates real traffic with iperf3, measures real
latency with ping, and exports the results into a CSV comparable to
simulator.py's schema -- Plan.txt's deliverable: "an optional emulation
data source that can be used to check whether the assumptions of the
Python model are reasonable."

IMPORTANT, per Plan.txt's own warning: Mininet emulates network behavior;
it does not give you a complete 5G network. This is a sanity-check data
source alongside the simulator, not ground truth -- keep that distinction
in the report.

Schema mapping, documented not hidden (same pattern as every other phase):
this emulator has no UPF concept and no per-user demand model, so only
the columns that are genuinely comparable to simulator.py's output are
produced: throughput, latency, packet loss, under a configured bandwidth.
upf_instances / unserved_demand_percent are NOT produced here since
nothing in this topology corresponds to them.

Requires real root privileges and a standard Linux kernel with tc qdisc
support (netem/htb) -- present on any ordinary Ubuntu install. Run with:
    sudo python3 emulation/run_emulation.py
"""

import argparse
import csv
import json
import time
from pathlib import Path

from mininet.net import Mininet
from mininet.nodelib import LinuxBridge
from mininet.link import TCLink


SCENARIOS = [
    # name, bandwidth_mbps (per host link), delay_ms, loss_percent, n_hosts
    {"name": "low_load",          "bandwidth_mbps": 100, "delay_ms": 2,  "loss_percent": 0,   "n_hosts": 1},
    {"name": "daily_peak",        "bandwidth_mbps": 50,  "delay_ms": 5,  "loss_percent": 0,   "n_hosts": 3},
    {"name": "congestion",        "bandwidth_mbps": 10,  "delay_ms": 20, "loss_percent": 1,   "n_hosts": 3},
    {"name": "reduced_bandwidth", "bandwidth_mbps": 5,   "delay_ms": 10, "loss_percent": 0.5, "n_hosts": 3},
]


def build_topology(bandwidth_mbps, delay_ms, loss_percent, n_hosts):
    """Host A/B/C (n_hosts of them) -> Switch -> Server, per Plan.txt's
    diagram. LinuxBridge is used instead of the default OVS switch --
    both are valid Mininet switch backends; LinuxBridge needs less kernel
    support and is sufficient for this topology's purposes."""
    net = Mininet(switch=LinuxBridge, link=TCLink, controller=None)
    switch = net.addSwitch("s1")
    server = net.addHost("server")
    net.addLink(server, switch, bw=bandwidth_mbps, delay=f"{delay_ms}ms", loss=loss_percent)

    hosts = []
    for i in range(n_hosts):
        h = net.addHost(f"h{i + 1}")
        net.addLink(h, switch, bw=bandwidth_mbps, delay=f"{delay_ms}ms", loss=loss_percent)
        hosts.append(h)

    return net, hosts, server


def measure_scenario(scenario, iperf_seconds=5):
    """Builds the topology, runs real ping + iperf3 from every host
    against the server, tears the topology down, and returns the
    aggregated measurements. Nothing here is estimated -- every number
    comes from an actual measurement tool."""
    net, hosts, server = build_topology(
        scenario["bandwidth_mbps"], scenario["delay_ms"],
        scenario["loss_percent"], scenario["n_hosts"],
    )
    net.start()
    try:
        server.cmd("iperf3 -s -D")  # background iperf3 server
        time.sleep(1)

        throughputs, latencies, losses = [], [], []
        for h in hosts:
            ping_out = h.cmd(f"ping -c 100 -i 0.2 -q {server.IP()}")
            latency_ms, loss_pct = _parse_ping(ping_out)
            if latency_ms is not None:
                latencies.append(latency_ms)
            if loss_pct is not None:
                losses.append(loss_pct)

            iperf_json = h.cmd(f"iperf3 -c {server.IP()} -t {iperf_seconds} -J")
            throughput_mbps = _parse_iperf(iperf_json)
            if throughput_mbps is not None:
                throughputs.append(throughput_mbps)
    finally:
        net.stop()

    return {
        "scenario": scenario["name"],
        "n_hosts": scenario["n_hosts"],
        "configured_bandwidth_mbps": scenario["bandwidth_mbps"],
        "configured_delay_ms": scenario["delay_ms"],
        "configured_loss_percent": scenario["loss_percent"],
        "measured_throughput_mbps": round(sum(throughputs) / len(throughputs), 2) if throughputs else None,
        "measured_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "measured_packet_loss_percent": round(sum(losses) / len(losses), 2) if losses else None,
    }


def _parse_ping(ping_output):
    """Extract avg RTT and packet loss % from `ping -q` output."""
    latency_ms, loss_pct = None, None
    for line in ping_output.splitlines():
        if "packet loss" in line:
            try:
                loss_pct = float(line.split("%")[0].split()[-1])
            except (ValueError, IndexError):
                pass
        if "rtt min/avg/max" in line or "round-trip min/avg/max" in line:
            try:
                latency_ms = float(line.split("=")[1].split("/")[1])
            except (ValueError, IndexError):
                pass
    return latency_ms, loss_pct


def _parse_iperf(iperf_json_str):
    """Extract received throughput in Mbps from `iperf3 -J` output."""
    try:
        data = json.loads(iperf_json_str)
        bits_per_sec = data["end"]["sum_received"]["bits_per_second"]
        return bits_per_sec / 1_000_000
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def main():
    parser = argparse.ArgumentParser(description="Phase 4: Mininet emulation")
    parser.add_argument("--out", type=str, default="emulation_results.csv")
    parser.add_argument("--iperf-seconds", type=int, default=5)
    args = parser.parse_args()

    # Written incrementally, one scenario at a time -- each real iperf3 run
    # takes real wall-clock time, and a later scenario failing (or the run
    # being interrupted) should never cost you the results already measured.
    columns = ["scenario", "n_hosts", "configured_bandwidth_mbps", "configured_delay_ms",
               "configured_loss_percent", "measured_throughput_mbps", "measured_latency_ms",
               "measured_packet_loss_percent"]
    out_path = Path(args.out)
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()

        count = 0
        for scenario in SCENARIOS:
            print(f"Running scenario: {scenario['name']} "
                  f"(bw={scenario['bandwidth_mbps']}Mbps, delay={scenario['delay_ms']}ms, "
                  f"loss={scenario['loss_percent']}%, hosts={scenario['n_hosts']})")
            row = measure_scenario(scenario, args.iperf_seconds)
            print(f"  -> throughput={row['measured_throughput_mbps']}Mbps "
                  f"latency={row['measured_latency_ms']}ms loss={row['measured_packet_loss_percent']}%")
            writer.writerow(row)
            f.flush()  # so the row is actually on disk even if a later scenario crashes
            count += 1

    print(f"\nSaved {count} scenario measurements to {out_path}")


if __name__ == "__main__":
    main()
