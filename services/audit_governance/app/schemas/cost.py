"""Cost and budget schemas."""
from pydantic import BaseModel

class CostSummary(BaseModel):
    period: str
    total_cost_usd: float
    by_model: dict
    budget_status: str

class BudgetCreate(BaseModel):
    scope: str
    monthly_limit_usd: float

class BudgetResponse(BaseModel):
    id: str
    scope: str
    monthly_limit_usd: float
    current_spend: float
    status: str
