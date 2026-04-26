"""Cost tracking and budget management using in-memory store."""
import uuid


def get_summary() -> dict:
    """Return mock cost summary for the current period."""
    return {
        "period": "2026-04",
        "total_cost_usd": 142.50,
        "by_model": {
            "claude-3-sonnet": 98.30,
            "claude-3-haiku": 32.70,
            "claude-3-opus": 11.50,
        },
        "budget_status": "within_budget",
    }


def create_budget(budgets_store: dict, scope: str, monthly_limit_usd: float) -> dict:
    """Create a new budget."""
    budget_id = str(uuid.uuid4())
    budget = {
        "id": budget_id,
        "scope": scope,
        "monthly_limit_usd": monthly_limit_usd,
        "current_spend": 0.0,
        "status": "active",
    }
    budgets_store[budget_id] = budget
    return budget


def list_budgets(budgets_store: dict) -> list[dict]:
    """List all budgets."""
    return list(budgets_store.values())
