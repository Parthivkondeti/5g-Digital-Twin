#!/bin/bash
# Verifies every file built across this project is present AND has the
# expected content -- not just that a file with the right name exists.
# Run from the project root: bash verify_setup.sh

PASS="✅"
FAIL="❌"
missing=0

check() {
    local file="$1"
    local pattern="$2"
    if [ ! -f "$file" ]; then
        echo "$FAIL MISSING FILE: $file"
        missing=$((missing + 1))
    elif ! grep -q "$pattern" "$file" 2>/dev/null; then
        echo "$FAIL OLD/WRONG CONTENT: $file (expected to contain: $pattern)"
        missing=$((missing + 1))
    else
        echo "$PASS $file"
    fi
}

echo "=== Phase 3: simulator ==="
check "simulator.py" "BASELINE_SERVICE_TIME_MS"
check "tests/test_simulator.py" "test_congestion_scenario_is_distinct_from_burst"

echo ""
echo "=== Phase 4: emulation ==="
check "emulation/run_emulation.py" "ping -c 100 -i 0.2"
check "emulation/compare_with_simulator.py" "def compare"

echo ""
echo "=== Phase 5: MySQL pipeline ==="
check "db/schema.sql" "network_metrics"
check "db/models.py" "class NetworkMetric"
check "db/load_metrics.py" "def validate_row"

echo ""
echo "=== Phase 6: dataset ==="
check "dataset/build_dataset.py" "FORECAST_HORIZON_MINUTES"
check "dataset/DATASET_CARD.md" "digital_twin_dataset_v1"

echo ""
echo "=== Phase 7: preprocessing ==="
check "preprocessing/preprocess.py" "chronological_split"

echo ""
echo "=== Phase 8: training ==="
check "training/train_models.py" "next_version"
check "training/feature_importance.py" "importance_type"

echo ""
echo "=== Phase 9: performance ==="
check "performance/estimate_performance.py" "BASELINE_SERVICE_TIME_MS"

echo ""
echo "=== Phase 10-12: digital twin ==="
check "digital_twin/twin.py" "observe_real_traffic"
check "digital_twin/whatif_engine.py" "class ScenarioParams"
check "digital_twin/optimizer.py" "class OptimizationConstraints"
check "digital_twin/run_twin_cycle.py" "latest_row\[.timestamp.\]"
check "tests/test_digital_twin.py" "observe_real_traffic"
check "tests/test_whatif_engine.py" "test_no_hardcoded_result"
check "tests/test_optimizer.py" "test_min_upfs_bound_is_respected"

echo ""
echo "=== Phase 13: API ==="
check "api/main.py" "prometheus_client"
check "api/main.py" "CORSMiddleware"
check "api/main.py" "traffic_multiplier"
check "api/schemas.py" "traffic_multiplier"
check "api/auth.py" "API_AUTH_ENABLED"
check "tests/test_api.py" "test_scenario_traffic_multiplier_independent_of_users"

echo ""
echo "=== Phase 14: frontend ==="
check "frontend/package.json" "digital-twin-dashboard"
check "frontend/vite.config.js" "defineConfig"
check "frontend/index.html" "IBM+Plex"
check "frontend/src/main.jsx" "BrowserRouter"
check "frontend/src/App.jsx" "NAV_ITEMS"
check "frontend/src/api.js" "VITE_API_BASE_URL !== undefined"
check "frontend/src/styles.css" "accent-cyan\|--accent:"
check "frontend/src/components/StatusBanner.jsx" "export default"
check "frontend/src/components/LineChart.jsx" "forecastPoint"
check "frontend/src/screens/Overview.jsx" "CPU utilization"
check "frontend/src/screens/Topology.jsx" "ASSUMED_CAPACITY_PER_UPF_MBPS"
check "frontend/src/screens/Forecast.jsx" "No prediction interval"
check "frontend/src/screens/WhatIf.jsx" "Seed a starting state"
check "frontend/src/screens/Optimization.jsx" "CPU substitute"

echo ""
echo "=== Phase 15: Docker ==="
check "Dockerfile.backend" "HEALTHCHECK"
check "docker-compose.yml" "digital_twin_state"
check ".env.example" "DB_URL"
check "docker/prometheus/prometheus.yml" "digital-twin-backend"
check "frontend/Dockerfile" "127.0.0.1:80"
check "frontend/nginx.conf" "proxy_pass http://backend:8000"

echo ""
echo "=== Continuous ingestion ==="
check "live/ingest.py" "observe_real_traffic"

echo ""
echo "=== Project-level files ==="
check "requirements.txt" "prometheus-client"
check "README.md" "Mininet emulation"
check ".gitignore" "\.env$"

echo ""
echo "================================================"
if [ "$missing" -eq 0 ]; then
    echo "$PASS ALL FILES CORRECT -- nothing missing or outdated"
else
    echo "$FAIL $missing problem(s) found above -- re-save those specific files"
fi
