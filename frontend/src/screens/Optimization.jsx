import { useState } from "react";
import { api } from "../api.js";

export default function Optimization() {
  const [maxLatency, setMaxLatency] = useState(50);
  const [maxPacketLoss, setMaxPacketLoss] = useState(1);
  const [minUpfs, setMinUpfs] = useState(1);
  const [maxUpfs, setMaxUpfs] = useState(10);

  const [status, setStatus] = useState("idle");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  async function run() {
    setStatus("loading");
    setError(null);
    setResult(null);
    try {
      const data = await api.runOptimization({
        max_latency_ms: Number(maxLatency),
        max_packet_loss_percent: Number(maxPacketLoss),
        min_upfs: Number(minUpfs),
        max_upfs: Number(maxUpfs),
      });
      setResult(data);
      setStatus("result");
    } catch (e) {
      setError(e.message);
      setStatus("error");
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1>Optimization results</h1>
        <p>Every candidate the optimizer actually evaluated -- not illustrative numbers.</p>
      </div>

      <div className="panel" style={{ marginBottom: 16, display: "flex", gap: 20, alignItems: "flex-end", flexWrap: "wrap" }}>
        <div className="field-row">
          <label>Max latency (ms)</label>
          <input type="number" value={maxLatency} onChange={(e) => setMaxLatency(e.target.value)} />
        </div>
        <div className="field-row">
          <label>Max packet loss (%)</label>
          <input type="number" value={maxPacketLoss} onChange={(e) => setMaxPacketLoss(e.target.value)} />
        </div>
        <div className="field-row">
          <label>Min UPFs</label>
          <input type="number" value={minUpfs} onChange={(e) => setMinUpfs(e.target.value)} />
        </div>
        <div className="field-row">
          <label>Max UPFs</label>
          <input type="number" value={maxUpfs} onChange={(e) => setMaxUpfs(e.target.value)} />
        </div>
        <button className="run-btn" onClick={run} disabled={status === "loading"} style={{ marginBottom: 14 }}>
          {status === "loading" ? "Optimizing…" : "Run optimizer"}
        </button>
      </div>

      {status === "loading" && <div className="banner loading">Evaluating candidates…</div>}
      {status === "error" && <div className="banner error">{error}</div>}

      {status === "result" && result && (
        <>
          <div
            className="banner"
            style={{
              borderLeftColor: result.feasible ? "var(--good)" : "var(--bad)",
              color: result.feasible ? "var(--good)" : "var(--bad)",
              background: result.feasible ? "rgba(62,207,142,0.06)" : "rgba(255,92,92,0.06)",
            }}
          >
            {result.message}
          </div>

          <div className="panel" style={{ padding: 0 }}>
            <table>
              <thead>
                <tr>
                  <th>Candidate (UPFs)</th>
                  <th>Latency (ms)</th>
                  <th>Capacity use % (CPU substitute)</th>
                  <th>Packet loss %</th>
                  <th>Objective score</th>
                  <th>Feasible?</th>
                </tr>
              </thead>
              <tbody>
                {result.all_candidates.map((c) => {
                  const isRecommended =
                    result.recommendation && c.upfs === result.recommendation.upfs && c.feasible;
                  return (
                    <tr key={c.upfs} className={isRecommended ? "recommended" : ""}>
                      <td className="mono">
                        {c.upfs} {isRecommended && "— recommended"}
                      </td>
                      <td className="mono">{c.latency_ms}</td>
                      <td className="mono">{c.capacity_use_percent}</td>
                      <td className="mono">{c.packet_loss_percent}</td>
                      <td className="mono">{c.objective_score}</td>
                      <td className={c.feasible ? "feasible-yes" : "feasible-no"}>
                        {c.feasible ? "Yes" : "No"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <p className="field-hint" style={{ marginTop: 14 }}>
            "Capacity use %" stands in for CPU utilization, which this project doesn't model
            (see digital_twin/optimizer.py). Every row above is a real evaluated candidate from
            the optimizer -- infeasible rows are shown, not hidden, so you can see how close they
            came.
          </p>
        </>
      )}

      {status === "idle" && (
        <div className="panel" style={{ color: "var(--text-muted)" }}>
          Set your constraints and click "Run optimizer." Traffic and bandwidth default to the
          twin's latest observed state.
        </div>
      )}
    </div>
  );
}
