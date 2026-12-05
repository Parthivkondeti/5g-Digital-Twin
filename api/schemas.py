"""
Pydantic schemas for the Phase 13 API. Validating every request body here
is what Plan.txt's "Validate inputs with Pydantic" rule means in practice
-- a malformed request never reaches the twin/optimizer logic at all.
"""

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class ScenarioRequest(BaseModel):
    """Matches Plan.txt's own example request body, plus traffic_multiplier
    -- Phase 14's What-if screen spec explicitly calls for a traffic
    multiplier control distinct from the user multiplier, which the
    original example body didn't include."""
    users_multiplier: float = Field(1.0, gt=0, description="e.g. 1.5 = +50% users")
    traffic_multiplier: float = Field(1.0, gt=0, description="e.g. 1.2 = +20% traffic, independent of user count")
    bandwidth_multiplier: float = Field(1.0, gt=0, description="e.g. 0.8 = -20% bandwidth")
    upf_instances: Optional[int] = Field(None, ge=0, description="Absolute UPF count for this scenario")
    forecast_horizon_minutes: int = Field(15, description="Must be 15 -- the trained model's fixed horizon")

    @field_validator("forecast_horizon_minutes")
    @classmethod
    def horizon_must_match_trained_model(cls, v):
        if v != 15:
            raise ValueError(
                "forecast_horizon_minutes must be 15 -- the trained XGBoost model "
                "(see training/train_models.py) was built for a fixed 15-minute-ahead "
                "target. Requesting any other horizon would silently mismatch the "
                "model's training target rather than actually forecasting further out."
            )
        return v


class OptimizationRequest(BaseModel):
    max_latency_ms: float = Field(50.0, gt=0)
    max_packet_loss_percent: float = Field(1.0, ge=0, le=100)
    max_unserved_demand_percent: float = Field(5.0, ge=0, le=100)
    max_capacity_use_percent: float = Field(90.0, ge=0, le=100)
    min_upfs: int = Field(1, ge=0)
    max_upfs: int = Field(10, ge=1)
    traffic_mbps: Optional[float] = Field(None, gt=0, description="Defaults to the twin's latest observed traffic")
    bandwidth_mbps: Optional[float] = Field(None, gt=0, description="Defaults to the twin's latest observed bandwidth")

    @field_validator("max_upfs")
    @classmethod
    def max_must_exceed_min(cls, v, info):
        min_upfs = info.data.get("min_upfs")
        if min_upfs is not None and v < min_upfs:
            raise ValueError(f"max_upfs ({v}) must be >= min_upfs ({min_upfs})")
        return v


class PredictionRequest(BaseModel):
    scenario: str = Field(
        "congestion",
        description="Which scenario's latest row (from the processed dataset) to forecast from",
    )


class ObserveRequest(BaseModel):
    """Feed the twin a new observed state -- the HTTP equivalent of
    twin.update_from_simulator()."""
    users: int = Field(..., ge=0)
    bandwidth_mbps: float = Field(..., gt=0)
    upfs: int = Field(..., ge=0)
