"""Phase 5: SQLAlchemy models for the MySQL data pipeline."""

from sqlalchemy import (
    BigInteger, Column, DateTime, Float, ForeignKey, Integer, String,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

Base = declarative_base()


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    run_id = Column(String(64), primary_key=True)
    created_at = Column(DateTime, nullable=False)
    duration_hours = Column(Integer, nullable=False)
    random_seed = Column(Integer, nullable=False)
    jitter_pct = Column(Float, nullable=False)

    metrics = relationship("NetworkMetric", back_populates="run")


class NetworkMetric(Base):
    __tablename__ = "network_metrics"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    run_id = Column(String(64), ForeignKey("simulation_runs.run_id"), nullable=False)
    timestamp = Column(DateTime, nullable=False)
    scenario = Column(String(64), nullable=False)
    hour = Column(Integer, nullable=False)
    users = Column(Integer, nullable=False)
    upf_instances = Column(Integer, nullable=False)
    bandwidth_mbps = Column(Float, nullable=False)
    offered_traffic_mbps = Column(Float, nullable=False)
    throughput_mbps = Column(Float, nullable=False)
    bottleneck_capacity_mbps = Column(Float, nullable=False)
    offered_load_percent = Column(Float, nullable=False)
    capacity_use_percent = Column(Float, nullable=False)
    estimated_latency_ms = Column(Float, nullable=False)
    unserved_demand_percent = Column(Float, nullable=False)
    packet_loss_percent = Column(Float, nullable=False)

    run = relationship("SimulationRun", back_populates="metrics")


def get_engine(url="mysql+pymysql://digital_twin_user:change_me@localhost/digital_twin"):
    return create_engine(url, echo=False, future=True)


def get_session(engine):
    return sessionmaker(bind=engine, future=True)()
