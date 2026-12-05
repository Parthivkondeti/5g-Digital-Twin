import { useEffect, useState } from "react";
import { api } from "../api.js";
import StatusBanner from "../components/StatusBanner.jsx";

// simulator.py's CAPACITY_PER_UPF_MBPS constant. Not fetched from the API
// (there's no endpoint for static simulator constants) -- hardcoded here
// and labeled as an assumption, not a live measurement.
const ASSUMED_CAPACITY_PER_UPF_MBPS = 1000;

export default function Topology() {
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedUpf, setSelectedUpf] = useState(null);

  useEffect(() => {
    api
      .getCurrentState()
      .then(setState)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  const upfCount = state?.upf_instances ?? 0;
  const loadPerUpfGbps = state ? (state.throughput_gbps / Math.max(upfCount, 1)).toFixed(3) : null;

  return (
    <div>
      <div className="page-header">
        <h1>Network topology</h1>
        <p>Simplified logical path from user equipment to the data network.</p>
      </div>

      <StatusBanner loading={loading} error={error} loadingText="Loading topology…" />

      {state && (
        <>
          <div className="panel">
            <div className="topology">
              <div className="topo-node">
                <div className="topo-label">Users / UE</div>
                <div className="topo-value mono">{state.users?.toLocaleString()}</div>
              </div>
              <span className="topo-arrow">→</span>
              <div className="topo-node">
                <div className="topo-label">RAN</div>
                <div className="topo-value">—</div>
              </div>
              <span className="topo-arrow">→</span>
              <div className="topo-node">
                <div className="topo-label">AMF</div>
                <div className="topo-value">—</div>
              </div>
              <span className="topo-arrow">→</span>
              <div className="topo-node">
                <div className="topo-label">SMF</div>
                <div className="topo-value">—</div>
              </div>
              <span className="topo-arrow">→</span>
              <div className="topo-node" style={{ minWidth: 220 }}>
                <div className="topo-label">UPF pool ({upfCount})</div>
                <div className="upf-pool">
                  {Array.from({ length: upfCount }).map((_, i) => (
                    <div
                      key={i}
                      className={"upf-box" + (selectedUpf === i ? " selected" : "")}
                      onClick={() => setSelectedUpf(i)}
                    >
                      {i + 1}
                    </div>
                  ))}
                </div>
              </div>
              <span className="topo-arrow">→</span>
              <div className="topo-node">
                <div className="topo-label">Data network</div>
                <div className="topo-value mono">{state.throughput_gbps} Gbps</div>
              </div>
            </div>
          </div>

          <p className="field-hint" style={{ marginTop: 10, marginBottom: 20 }}>
            RAN, AMF and SMF are shown as logical stages per the project's topology diagram --
            this project doesn't model per-stage metrics for them individually, only the
            UPF pool and the resulting throughput.
          </p>

          {selectedUpf !== null && (
            <div className="panel" style={{ maxWidth: 420 }}>
              <div className="metric-label">UPF #{selectedUpf + 1}</div>
              <div style={{ marginTop: 10 }}>
                <div className="field-hint">Assumed capacity</div>
                <div className="mono" style={{ fontSize: 16, marginBottom: 10 }}>
                  {ASSUMED_CAPACITY_PER_UPF_MBPS.toLocaleString()} Mbps
                </div>
                <div className="field-hint">Approximate share of current load</div>
                <div className="mono" style={{ fontSize: 16 }}>{loadPerUpfGbps} Gbps</div>
              </div>
              <p className="field-hint" style={{ marginTop: 12 }}>
                Individual UPFs aren't separately tracked -- this is the pool's total
                throughput divided evenly, not a per-unit measurement.
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
