"""Usage analytics service returning mock data."""


def get_usage_by_department() -> dict:
    """Return mock usage data grouped by department."""
    return {
        "period": "2026-04",
        "departments": {
            "engineering": {
                "total_requests": 12450,
                "total_tokens": 3_240_000,
                "active_deployments": 5,
                "avg_latency_ms": 2800,
                "top_models": {
                    "claude-3-sonnet": 8200,
                    "claude-3-haiku": 4250,
                },
            },
            "marketing": {
                "total_requests": 5200,
                "total_tokens": 1_560_000,
                "active_deployments": 2,
                "avg_latency_ms": 3100,
                "top_models": {
                    "claude-3-sonnet": 3800,
                    "claude-3-haiku": 1400,
                },
            },
            "support": {
                "total_requests": 8700,
                "total_tokens": 2_180_000,
                "active_deployments": 3,
                "avg_latency_ms": 2500,
                "top_models": {
                    "claude-3-haiku": 6500,
                    "claude-3-sonnet": 2200,
                },
            },
        },
        "total_requests": 26350,
        "total_tokens": 6_980_000,
    }
