import { useState } from "react";
import { api } from "../api.js";

function NumberField({ label, value, onChange, step = 0.1, hint, disabled }) {
  return (
    <div className="field-row">
      <label>{label}</label>
      <input
        type="number"
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint && <span className="field-hint">{hint}</span>}
    </div>
  );
}

export default function WhatIf() {
  const [usersMultiplier, setUsersMultiplier] = useState(1.0);
  const [trafficMultiplier, setTrafficMultiplier] = useState(1.0);
  const [bandwidthMultiplier, setBandwidthMultiplier] = useState(1.0);
  const [upfInstances, setUpfInstances] = useState("");

  const [status, setStatus] = useState("idle"); // idle | loading | error | result
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  async function seedState() {
    await api.observe(3000, 10000, 5);
  }

  async function run() {
    setStatus("loading");
    setError(null);
    setResult(null);
    try {
      const body = {
        users_multiplier: Number(usersMultiplier),
        traffic_multiplier: Number(trafficMultiplier),
        bandwidth_multiplier: Number(bandwidthMultiplier),
        forecast_horizon_minutes: 15,
      };
      if (upfInstances !== "") body.upf_instances = Number(upfInstances);

      const data = await api.runScenario(body);
      setResult(data);
      setStatus("result");
    } catch (e) {
      setError(e.message);
      setStatus("error");
    }
  }

  async function seedAndRun() {
    setStatus("loading");
    setError(null);
    try {
      await seedState();
      await run();
    } catch (e) {
      setError(e.message);
      setStatus("error");
    }
  }

  const needsSeed = error?.includes("No observed state yet");

  return (
    <div>
      <div className="page-header">
        <h1>What-if simulator</h1>
        <p>Test a hypothetical configuration without touching the twin's observed baseline.</p>
      </div>

      <div style={{ display: "flex", gap: 24 }}>
        <div className="panel" style={{ width: 280, flexShrink: 0 }}>
          <NumberField
            label="User multiplier"
            value={usersMultiplier}
            onChange={setUsersMultiplier}
            hint="e.g. 1.5 = +50% users"
          />
          <NumberField
            label="Traffic multiplier"
            value={trafficMultiplier}
            onChange={setTrafficMultiplier}
            hint="Independent of user count"
          />
          <NumberField
            label="Bandwidth multiplier"
            value={bandwidthMultiplier}
            onChange={setBandwidthMultiplier}
            hint="e.g. 0.8 = -20% bandwidth"
          />
          <NumberField
            label="UPF count (absolute)"
            value={upfInstances}
            onChange={setUpfInstances}
            step={1}
            hint="Leave blank to keep current count"
          />
          <NumberField
            label="Forecast horizon (minutes)"
            value={15}
            onChange={() => {}}
            disabled
            hint="Fixed -- the trained model only supports 15 minutes ahead"
          />

          <button className="run-btn" onClick={run} disabled={status === "loading"}>
            {status === "loading" ? "Running…" : "Run scenario"}
          </button>
        </div>

        <div style={{ flex: 1 }}>
          {status === "loading" && <div className="banner loading">Running scenario…</div>}

          {status === "error" && (
            <div className="banner error">
              {error}
              {needsSeed && (
                <div style={{ marginTop: 10 }}>
                  <button className="run-btn" onClick={seedAndRun}>
                    Seed a starting state and retry
                  </button>
                </div>
              )}
            </div>
          )}

          {status === "result" && result && (
            <div className="panel">
              <div className="metric-label" style={{ marginBottom: 12 }}>
                Result -- scenario <span className="mono">{result.id}</span>
              </div>
              <div className="grid grid-metrics" style={{ border: "none", background: "none" }}>
                <div className="metric-cell" style={{ border: "1px solid var(--border)" }}>
                  <div className="metric-label">Users</div>
                  <div className="metric-value mono">{result.users?.toLocaleString()}</div>
                </div>
                <div className="metric-cell" style={{ border: "1px solid var(--border)" }}>
                  <div className="metric-label">UPFs</div>
                  <div className="metric-value mono">{result.upf_instances}</div>
                </div>
                <div className="metric-cell" style={{ border: "1px solid var(--border)" }}>
                  <div className="metric-label">Traffic</div>
                  <div className="metric-value mono">{result.traffic_gbps}<span className="metric-unit">Gbps</span></div>
                </div>
                <div className="metric-cell" style={{ border: "1px solid var(--border)" }}>
                  <div className="metric-label">Throughput</div>
                  <div className="metric-value mono">{result.throughput_gbps}<span className="metric-unit">Gbps</span></div>
                </div>
                <div className="metric-cell" style={{ border: "1px solid var(--border)" }}>
                  <div className="metric-label">Latency</div>
                  <div className="metric-value mono">{result.latency_ms}<span className="metric-unit">ms</span></div>
                </div>
                <div className="metric-cell" style={{ border: "1px solid var(--border)" }}>
                  <div className="metric-label">Packet loss</div>
                  <div
                    className={
                      "metric-value mono " +
                      (result.packet_loss_percent > 10 ? "status-bad" : result.packet_loss_percent > 0 ? "status-warn" : "status-good")
                    }
                  >
                    {result.packet_loss_percent}<span className="metric-unit">%</span>
                  </div>
                </div>
              </div>
            </div>
          )}

          {status === "idle" && (
            <div className="panel" style={{ color: "var(--text-muted)" }}>
              Set your hypothetical parameters and click "Run scenario." The observed network
              state is never modified by this -- see Phase 11's isolation guarantee.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
