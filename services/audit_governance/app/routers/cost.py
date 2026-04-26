"""Cost and budget routes."""
from fastapi import APIRouter, Depends, Request
from app.dependencies import get_current_user
from app.schemas.cost import CostSummary, BudgetCreate, BudgetResponse
from app.services.cost_tracker import get_summary, create_budget, list_budgets

router = APIRouter(prefix="/cost", tags=["cost"])

@router.get("/summary", response_model=CostSummary)
async def cost_summary(
    user: dict = Depends(get_current_user),
):
    return get_summary()

@router.post("/budgets", status_code=201, response_model=BudgetResponse)
async def create_budget_route(
    body: BudgetCreate,
    request: Request,
    user: dict = Depends(get_current_user),
):
    return create_budget(request.app.state.budgets, body.scope, body.monthly_limit_usd)

@router.get("/budgets", response_model=list[BudgetResponse])
async def list_budgets_route(
    request: Request,
    user: dict = Depends(get_current_user),
):
    return list_budgets(request.app.state.budgets)
