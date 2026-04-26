"""Metric aggregator using in-memory store."""
from datetime import datetime, timezone


def ingest(
    metrics_store: dict,
    deployment_id: str,
    metric_name: str,
    value: float,
    user_id: str | None = None,
) -> dict:
    """Ingest a single metric data point."""
    if deployment_id not in metrics_store:
        metrics_store[deployment_id] = {"user_id": user_id, "entries": []}
    entry = {
        "deployment_id": deployment_id,
        "metric_name": metric_name,
        "value": value,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    metrics_store[deployment_id]["entries"].append(entry)
    return entry


def get_metrics(
    metrics_store: dict,
    deployment_id: str,
    user_id: str | None = None,
    role_level: int | None = None,
) -> list[dict]:
    """Get all metrics for a deployment. Non-admins can only see their own."""
    bucket = metrics_store.get(deployment_id)
    if not bucket:
        return []
    # Ownership check for non-admins
    if user_id is not None and role_level is not None and role_level > 1:
        if bucket.get("user_id") and bucket["user_id"] != user_id:
            return []  # hide metrics from other users
    return bucket.get("entries", [])


def get_health_score(
    metrics_store: dict,
    deployment_id: str,
    user_id: str | None = None,
    role_level: int | None = None,
) -> dict:
    """Compute weighted health score from available metrics."""
    bucket = metrics_store.get(deployment_id)
    if not bucket:
        entries = []
    else:
        # Ownership check for non-admins
        if user_id is not None and role_level is not None and role_level > 1:
            if bucket.get("user_id") and bucket["user_id"] != user_id:
                return {"score": 0.0, "components": {}, "status": "unknown"}
        entries = bucket.get("entries", [])

    # Default component scores
    components = {
        "latency": 1.0,
        "error_rate": 1.0,
        "throughput": 1.0,
        "availability": 1.0,
    }

    # Weights for each component
    weights = {
        "latency": 0.25,
        "error_rate": 0.30,
        "throughput": 0.20,
        "availability": 0.25,
    }

    # Compute scores from latest metrics
    latest = {}
    for entry in entries:
        latest[entry["metric_name"]] = entry["value"]

    if "latency_ms" in latest:
        # Lower latency is better; score degrades above 1000ms
        components["latency"] = max(0.0, min(1.0, 1.0 - (latest["latency_ms"] - 200) / 5000))
    if "error_rate" in latest:
        # Lower error rate is better
        components["error_rate"] = max(0.0, 1.0 - latest["error_rate"])
    if "throughput_rps" in latest:
        # Higher throughput is better; normalized to 100 rps
        components["throughput"] = max(0.0, min(1.0, latest["throughput_rps"] / 100))
    if "availability" in latest:
        components["availability"] = max(0.0, min(1.0, latest["availability"]))

    score = sum(components[k] * weights[k] for k in weights)
    score = round(score, 3)

    if score >= 0.9:
        status = "healthy"
    elif score >= 0.7:
        status = "degraded"
    else:
        status = "critical"

    return {"score": score, "components": components, "status": status}
