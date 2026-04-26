"""Metric schemas."""
from pydantic import BaseModel

class MetricIngest(BaseModel):
    deployment_id: str
    metric_name: str
    value: float

class HealthScoreResponse(BaseModel):
    score: float
    components: dict
    status: str
