-- Phase 5: MySQL data pipeline schema.
-- Adapted from Plan.txt's example `network_metrics` table to match what the
-- Phase 3 simulator actually produces. active_sessions/cpu_percent/
-- memory_percent from the Plan's example are left out on purpose: the
-- simulator doesn't model server resource usage or sessions distinct from
-- users, so those columns would just be fabricated placeholders. Add them
-- back once something in the pipeline actually generates that data.

CREATE DATABASE IF NOT EXISTS digital_twin
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE digital_twin;

CREATE TABLE IF NOT EXISTS simulation_runs (
    run_id          VARCHAR(64) PRIMARY KEY,
    created_at      DATETIME(3) NOT NULL,
    duration_hours  INT NOT NULL,
    random_seed     INT NOT NULL,
    jitter_pct      DOUBLE NOT NULL
);

CREATE TABLE IF NOT EXISTS network_metrics (
    id                        BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id                    VARCHAR(64) NOT NULL,
    timestamp                 DATETIME(3) NOT NULL,
    scenario                  VARCHAR(64) NOT NULL,
    hour                      INT NOT NULL,
    users                     INT NOT NULL,
    upf_instances             INT NOT NULL,
    bandwidth_mbps            DOUBLE NOT NULL,
    offered_traffic_mbps      DOUBLE NOT NULL,
    throughput_mbps           DOUBLE NOT NULL,
    bottleneck_capacity_mbps  DOUBLE NOT NULL,
    offered_load_percent      DOUBLE NOT NULL,
    capacity_use_percent      DOUBLE NOT NULL,
    estimated_latency_ms      DOUBLE NOT NULL,
    unserved_demand_percent   DOUBLE NOT NULL,
    packet_loss_percent       DOUBLE NOT NULL,
    CONSTRAINT fk_run FOREIGN KEY (run_id) REFERENCES simulation_runs(run_id)
);

CREATE INDEX idx_metrics_timestamp ON network_metrics (timestamp);
CREATE INDEX idx_metrics_run_id    ON network_metrics (run_id);
CREATE INDEX idx_metrics_scenario  ON network_metrics (scenario);

-- Dedicated low-privilege app user, per Plan.txt's "use parameterized SQL or
-- SQLAlchemy, not string concatenation" rule — least-privilege access too.
CREATE USER IF NOT EXISTS 'digital_twin_user'@'localhost' IDENTIFIED BY 'change_me';
GRANT SELECT, INSERT, UPDATE ON digital_twin.* TO 'digital_twin_user'@'localhost';
FLUSH PRIVILEGES;
