// A small, dependency-free SVG line chart. Takes a historical series and
// an optional single forecast point, and draws a dashed connector plus a
// distinct marker for the forecast -- Phase 14's "marker at the forecast
// start" requirement.

const WIDTH = 720;
const HEIGHT = 240;
const PAD = 36;

export default function LineChart({ historical, forecastPoint }) {
  const allPoints = forecastPoint ? [...historical, forecastPoint] : historical;
  if (allPoints.length === 0) {
    return <div className="field-hint">No data to plot.</div>;
  }

  const xs = allPoints.map((p) => p.x);
  const ys = allPoints.map((p) => p.y);
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const yMin = 0; // traffic/throughput never negative -- anchor the axis at 0
  const yMax = Math.max(...ys) * 1.15 || 1;

  const scaleX = (x) =>
    PAD + ((x - xMin) / (xMax - xMin || 1)) * (WIDTH - 2 * PAD);
  const scaleY = (y) =>
    HEIGHT - PAD - ((y - yMin) / (yMax - yMin || 1)) * (HEIGHT - 2 * PAD);

  const historicalPath = historical
    .map((p, i) => `${i === 0 ? "M" : "L"} ${scaleX(p.x)} ${scaleY(p.y)}`)
    .join(" ");

  const lastHistorical = historical[historical.length - 1];

  return (
    <svg width="100%" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label="Traffic chart">
      {/* axis lines */}
      <line x1={PAD} y1={HEIGHT - PAD} x2={WIDTH - PAD} y2={HEIGHT - PAD} stroke="#232d3a" />
      <line x1={PAD} y1={PAD} x2={PAD} y2={HEIGHT - PAD} stroke="#232d3a" />

      {/* historical line */}
      {historical.length > 1 && (
        <path d={historicalPath} fill="none" stroke="#35d0c0" strokeWidth="2" />
      )}
      {historical.map((p, i) => (
        <circle key={i} cx={scaleX(p.x)} cy={scaleY(p.y)} r="2.5" fill="#35d0c0" />
      ))}

      {/* dashed connector + forecast marker */}
      {forecastPoint && lastHistorical && (
        <>
          <line
            x1={scaleX(lastHistorical.x)}
            y1={scaleY(lastHistorical.y)}
            x2={scaleX(forecastPoint.x)}
            y2={scaleY(forecastPoint.y)}
            stroke="#f2a93b"
            strokeDasharray="4 3"
            strokeWidth="2"
          />
          <circle cx={scaleX(forecastPoint.x)} cy={scaleY(forecastPoint.y)} r="5" fill="#f2a93b" />
          <line
            x1={scaleX(forecastPoint.x)}
            y1={PAD}
            x2={scaleX(forecastPoint.x)}
            y2={HEIGHT - PAD}
            stroke="#f2a93b"
            strokeDasharray="2 4"
            strokeOpacity="0.4"
          />
        </>
      )}

      {/* y-axis max label */}
      <text x={PAD} y={PAD - 8} fill="#6b7785" fontSize="10">
        {yMax.toFixed(1)} Gbps
      </text>
    </svg>
  );
}
