import { useEffect, useState } from "react";
import { api } from "../api.js";
import StatusBanner from "../components/StatusBanner.jsx";
import LineChart from "../components/LineChart.jsx";

const SCENARIOS = [
  "low_load", "daily_peak", "burst", "congestion",
  "gradual_increase", "reduced_bandwidth",
];

export default function Forecast() {
  const [scenario, setScenario] = useState("congestion");
  const [historical, setHistorical] = useState([]);
  const [forecast, setForecast] = useState(null);
  const [loading, setLoading] = useState(true);
  const [predicting, setPredicting] = useState(false);
  const [error, setError] = useState(null);

  async function loadHistory() {
    setLoading(true);
    setError(null);
    setForecast(null);
    try {
      const rows = await api.getMetrics(scenario, 24);
      const sorted = [...rows].sort((a, b) => a.hour - b.hour);
      setHistorical(sorted.map((r) => ({ x: r.hour, y: r.throughput_mbps / 1000 })));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadHistory();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenario]);

  async function runForecast() {
    setPredicting(true);
    setError(null);
    try {
      const result = await api.predict(scenario);
      setForecast(result.forecast);
    } catch (e) {
      setError(e.message);
    } finally {
      setPredicting(false);
    }
  }

  const lastHour = historical.length ? historical[historical.length - 1].x : 0;
  const forecastPoint = forecast ? { x: lastHour + 1, y: forecast.traffic_gbps } : null;

  return (
    <div>
      <div className="page-header">
        <h1>Traffic forecast</h1>
        <p>Historical throughput (MySQL, hourly simulation) plus a live 15-minute-ahead forecast.</p>
      </div>

      <div className="panel" style={{ marginBottom: 16 }}>
        <div className="field-row" style={{ maxWidth: 240 }}>
          <label>Scenario</label>
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            style={{
              background: "var(--panel-raised)", border: "1px solid var(--border)",
              color: "var(--text)", padding: "8px 10px", fontFamily: "IBM Plex Mono, monospace",
            }}
          >
            {SCENARIOS.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>
        <button className="run-btn" onClick={runForecast} disabled={predicting || loading}>
          {predicting ? "Forecasting…" : "Generate forecast"}
        </button>
      </div>

      <StatusBanner loading={loading} error={error} loadingText="Loading historical data…" />

      {!loading && !error && (
        <div className="panel">
          <div className="chart-legend">
            <span><span className="swatch" style={{ background: "#35d0c0" }} /> Historical (measured)</span>
            <span><span className="swatch" style={{ background: "#f2a93b" }} /> Forecast (predicted, +15 min)</span>
          </div>
          <LineChart historical={historical} forecastPoint={forecastPoint} />
        </div>
      )}

      <p className="field-hint" style={{ marginTop: 14 }}>
        No prediction interval is shown: the trained model (training/train_models.py) produces a
        single point estimate, not a distribution, so a confidence band would have to be invented
        rather than computed. The historical line comes from Phase 5's hourly MySQL data; the
        forecast comes from Phase 8's model trained on Phase 6's separate per-minute dataset --
        they are two different datasets shown on one chart for comparison, not one continuous feed.
      </p>
    </div>
  );
}
