// Thin wrapper around the FastAPI backend (api/main.py). Every function
// here corresponds to one tested endpoint (see tests/test_api.py) -- this
// file does not invent any response shape; it passes through exactly what
// the backend returns.

// NOTE: deliberately not `... || "http://127.0.0.1:8000"` -- an empty
// string is a valid, intentional value here (same-origin relative paths,
// used by the production Docker build so nginx's /api/ proxy handles
// routing), but `||` treats "" as falsy and would wrongly override it.
// Only fall back to the default when the env var is truly unset.
const BASE_URL =
  import.meta.env.VITE_API_BASE_URL !== undefined
    ? import.meta.env.VITE_API_BASE_URL
    : "http://127.0.0.1:8000";

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d) => d.msg).join("; ")
      : detail || `Request failed (${res.status})`;
    throw new Error(message);
  }
  return body;
}

export const api = {
  health: () => request("/api/v1/health"),

  getCurrentState: () => request("/api/v1/network/current"),

  observe: (users, bandwidthMbps, upfs) =>
    request("/api/v1/network/observe", {
      method: "POST",
      body: JSON.stringify({ users, bandwidth_mbps: bandwidthMbps, upfs }),
    }),

  getMetrics: (scenario, limit = 50) => {
    const params = new URLSearchParams({ limit });
    if (scenario) params.set("scenario", scenario);
    return request(`/api/v1/metrics?${params}`);
  },

  predict: (scenario) =>
    request("/api/v1/predictions", {
      method: "POST",
      body: JSON.stringify({ scenario }),
    }),

  runScenario: (params) =>
    request("/api/v1/scenarios", {
      method: "POST",
      body: JSON.stringify(params),
    }),

  getScenario: (id) => request(`/api/v1/scenarios/${id}`),

  runOptimization: (constraints) =>
    request("/api/v1/optimizations", {
      method: "POST",
      body: JSON.stringify(constraints),
    }),

  getRecommendations: () => request("/api/v1/recommendations"),

  getModels: () => request("/api/v1/models"),
};
