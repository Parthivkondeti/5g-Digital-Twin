import { useEffect, useState } from "react";
import { api } from "../api.js";
import StatusBanner from "../components/StatusBanner.jsx";

function MetricCell({ label, value, unit, tag }) {
  return (
    <div className="metric-cell">
      <div className="metric-label">
        {tag && <span className={`tag-dot ${tag}`} />}
        {label}
      </div>
      <div className="metric-value mono">
        {value}
        {unit && <span className="metric-unit">{unit}</span>}
      </div>
    </div>
  );
}

export default function Overview() {
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getCurrentState();
      setState(data);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <div>
      <div className="page-header">
        <h1>Network overview</h1>
        <p>Current observed state of the twin -- every value below is measured, not predicted.</p>
      </div>

      <StatusBanner loading={loading} error={error} loadingText="Loading current state…" />

      {!loading && !error && !state && (
        <div className="panel">
          No observed state yet. Use the API's <code>POST /api/v1/network/observe</code> endpoint,
          or run a prediction on the Forecast screen, to seed the twin.
        </div>
      )}

      {state && (
        <>
          <div className="grid grid-metrics">
            <MetricCell label="Active users" value={state.users?.toLocaleString()} tag="measured" />
            <MetricCell label="Offered traffic" value={state.traffic_gbps} unit="Gbps" tag="measured" />
            <MetricCell label="Throughput" value={state.throughput_gbps} unit="Gbps" tag="measured" />
            <MetricCell label="Latency" value={state.latency_ms} unit="ms" tag="measured" />
            <MetricCell label="Packet loss" value={state.packet_loss_percent} unit="%" tag="measured" />
            <MetricCell label="Active UPFs" value={state.upf_instances} tag="measured" />
            <MetricCell label="CPU utilization" value="Not modeled" />
            <MetricCell label="Memory utilization" value="Not modeled" />
          </div>

          <div className="legend">
            <span className="legend-item">
              <span className="tag-dot measured" /> Measured (from the simulator)
            </span>
            <span className="legend-item">
              <span className="tag-dot predicted" /> Predicted (see Forecast screen)
            </span>
          </div>

          <p className="field-hint" style={{ marginTop: 16 }}>
            CPU and memory utilization are not modeled by this project (see README.md's
            "Known limitations") -- capacity_use_percent (shown on the Optimization screen) is
            used as the closest available substitute where a utilization figure is needed.
          </p>
        </>
      )}
    </div>
  );
}
