"""AgentCore metrics collector — pulls real metrics from CloudWatch.

Bedrock AgentCore publishes one namespace, `AWS/Bedrock-AgentCore`,
with two dimension shapes we care about:

  1. Runtime invocations — Operation=InvokeAgentRuntime, identified by
     `Name=<runtime-name>::<endpoint>` (endpoint is "DEFAULT" unless a
     named endpoint was created).
  2. Gateway invocations — Operation=InvokeGateway on the gateway ARN,
     broken out per Method/Protocol (we aggregate).

Metrics available: Invocations, Throttles, SystemErrors, UserErrors,
Errors, Latency, Duration, Sessions (+ CPUUsed-vCPUHours,
MemoryUsed-GBHours which we ignore for now).

An earlier version of this collector used
`AWS/BedrockAgentCore/Runtime` and `AgentRuntimeName` dimension —
those namespaces do not exist and produced silent zeros. Fixed
2026-04-24 after verifying live dimensions via
`aws cloudwatch list-metrics --namespace AWS/Bedrock-AgentCore`.
"""

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)

CW_NAMESPACE = "AWS/Bedrock-AgentCore"
RETRY_CONFIG = Config(retries={"max_attempts": 2}, connect_timeout=5, read_timeout=10)


class AgentCoreMetricsCollector:
    """Collect AgentCore metrics from CloudWatch."""

    def __init__(self, region: str = "us-east-1"):
        self._cw = boto3.client("cloudwatch", region_name=region, config=RETRY_CONFIG)
        self._region = region

    async def collect(
        self,
        runtime_name: str,
        period_minutes: int = 60,
        endpoint_name: str = "DEFAULT",
        gateway_arn: str | None = None,
    ) -> dict[str, Any]:
        """Collect metrics for an AgentCore runtime over the given period.

        runtime_name is the name we assigned in CreateAgentRuntime
        (e.g. "a2tw_rt_d0000000_e86ff085"), NOT the rt-xxx ID. Bedrock
        indexes metrics by name, not by the opaque runtime ID.
        """
        loop = asyncio.get_running_loop()

        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(minutes=period_minutes)
        period = max(60, period_minutes * 60 // 20)  # ~20 data points

        dim_value = f"{runtime_name}::{endpoint_name}"

        runtime_metrics = await loop.run_in_executor(
            None,
            lambda: self._get_runtime_metrics(dim_value, start_time, end_time, period),
        )

        gateway_metrics: dict[str, Any] = {}
        if gateway_arn:
            gateway_metrics = await loop.run_in_executor(
                None,
                lambda: self._get_gateway_metrics(gateway_arn, start_time, end_time, period),
            )

        # Distinguish three states so the UI can show the right message:
        #   collector_failed=True  → CloudWatch call errored (IAM, throttle,
        #                            network). Surface as red banner.
        #   ever_invoked=False     → Calls succeeded but no data points yet.
        #                            Surface as blue "never invoked" banner.
        #   ever_invoked=True      → Real metrics, normal rendering.
        rt_call_errors = runtime_metrics.pop("_call_errors", 0)
        rt_call_total = runtime_metrics.pop("_call_total", 0)
        gw_call_errors = gateway_metrics.pop("_call_errors", 0) if gateway_metrics else 0
        gw_call_total = gateway_metrics.pop("_call_total", 0) if gateway_metrics else 0
        collector_failed = (
            rt_call_total > 0 and rt_call_errors == rt_call_total
        ) or (gw_call_total > 0 and gw_call_errors == gw_call_total)

        ever_invoked = (
            not collector_failed
            and runtime_metrics.get("invocations", {}).get("total", 0) > 0
        )

        return {
            "runtime_name": runtime_name,
            "endpoint_name": endpoint_name,
            "period_minutes": period_minutes,
            "collected_at": end_time.isoformat(),
            "runtime": runtime_metrics,
            "gateway": gateway_metrics,
            "ever_invoked": ever_invoked,
            "collector_failed": collector_failed,
            "health_score": self._compute_health_score(
                runtime_metrics, ever_invoked, collector_failed
            ),
        }

    def _get_runtime_metrics(
        self, dim_name_value: str, start: datetime, end: datetime, period: int,
    ) -> dict[str, Any]:
        """Fetch runtime metrics from CloudWatch.

        dim_name_value is the `Name` dimension value: "<runtime>::<endpoint>".
        Paired with Operation=InvokeAgentRuntime to scope the series.
        """
        metrics: dict[str, dict[str, Any]] = {}
        dimensions = [
            {"Name": "Name", "Value": dim_name_value},
            {"Name": "Operation", "Value": "InvokeAgentRuntime"},
        ]

        metric_configs = [
            ("Invocations", "Sum"),
            ("Throttles", "Sum"),
            ("SystemErrors", "Sum"),
            ("UserErrors", "Sum"),
            ("Errors", "Sum"),
            ("Latency", "Average"),
            ("Duration", "Average"),
            ("Sessions", "Maximum"),
        ]
        # Track call-level errors separately from metric values, so the
        # caller can tell "collector succeeded but zero data" (never invoked)
        # apart from "every call failed" (e.g. IAM misconfig).
        call_errors = 0

        for metric_name, stat in metric_configs:
            key = metric_name.lower()
            try:
                resp = self._cw.get_metric_statistics(
                    Namespace=CW_NAMESPACE,
                    MetricName=metric_name,
                    Dimensions=dimensions,
                    StartTime=start,
                    EndTime=end,
                    Period=period,
                    Statistics=[stat],
                )
                datapoints = sorted(resp.get("Datapoints", []), key=lambda d: d["Timestamp"])
                values = [dp[stat] for dp in datapoints]
                timestamps = [dp["Timestamp"].isoformat() for dp in datapoints]

                if stat == "Sum":
                    total = sum(values)
                elif values:
                    total = sum(values) / len(values)
                else:
                    total = 0
                metrics[key] = {
                    "values": values,
                    "timestamps": timestamps,
                    "latest": values[-1] if values else 0,
                    "total": total,
                }
            except (ClientError, BotoCoreError) as e:
                logger.warning(
                    "CloudWatch %s/%s failed for %s: %s",
                    CW_NAMESPACE, metric_name, dim_name_value, e,
                )
                call_errors += 1
                metrics[key] = {"values": [], "timestamps": [], "latest": 0, "total": 0}

        metrics["_call_errors"] = call_errors
        metrics["_call_total"] = len(metric_configs)
        return metrics

    def _get_gateway_metrics(
        self, gateway_arn: str, start: datetime, end: datetime, period: int,
    ) -> dict[str, Any]:
        """Fetch gateway latency/duration from CloudWatch.

        The AWS/Bedrock-AgentCore namespace exposes percentiles via the
        ExtendedStatistics parameter, so the p50/p90/p99 cards on the UI
        still work once a gateway is wired up.
        """
        metrics: dict[str, dict[str, Any]] = {}
        dimensions = [
            {"Name": "Resource", "Value": gateway_arn},
            {"Name": "Operation", "Value": "InvokeGateway"},
        ]

        call_errors = 0

        for metric_name in ["Latency", "Duration"]:
            key = metric_name.lower()
            try:
                resp = self._cw.get_metric_statistics(
                    Namespace=CW_NAMESPACE,
                    MetricName=metric_name,
                    Dimensions=dimensions,
                    StartTime=start,
                    EndTime=end,
                    Period=period,
                    Statistics=["Average", "Maximum"],
                    ExtendedStatistics=["p50", "p90", "p99"],
                )
                datapoints = sorted(resp.get("Datapoints", []), key=lambda d: d["Timestamp"])
                last = datapoints[-1] if datapoints else {}
                ext = last.get("ExtendedStatistics", {}) if last else {}
                metrics[key] = {
                    "avg": last.get("Average", 0) if last else 0,
                    "max": last.get("Maximum", 0) if last else 0,
                    "p50": ext.get("p50", 0),
                    "p90": ext.get("p90", 0),
                    "p99": ext.get("p99", 0),
                }
            except (ClientError, BotoCoreError) as e:
                logger.warning(
                    "CloudWatch %s/%s failed for %s: %s",
                    CW_NAMESPACE, metric_name, gateway_arn, e,
                )
                call_errors += 1
                metrics[key] = {"avg": 0, "max": 0, "p50": 0, "p90": 0, "p99": 0}

        metrics["_call_errors"] = call_errors
        metrics["_call_total"] = 2
        return metrics

    def _compute_health_score(
        self,
        runtime_metrics: dict,
        ever_invoked: bool,
        collector_failed: bool = False,
    ) -> dict[str, Any]:
        """Compute a health score from runtime metrics.

        A runtime that has never been invoked is "unknown" — we can't
        call it healthy (no evidence it works) and we shouldn't call it
        critical (the user just hasn't tested it yet). Likewise if the
        collector itself couldn't reach CloudWatch, we don't know
        anything about the runtime's health.
        """
        invocations = runtime_metrics.get("invocations", {}).get("total", 0)
        errors = (
            runtime_metrics.get("systemerrors", {}).get("total", 0)
            + runtime_metrics.get("usererrors", {}).get("total", 0)
        )
        latency = runtime_metrics.get("latency", {}).get("latest", 0)

        if collector_failed or not ever_invoked:
            return {
                "score": 0,
                "status": "unknown",
                "components": {"latency": 0, "error_rate": 0, "availability": 0},
                "invocations": 0,
                "errors": 0,
                "avg_latency_ms": 0,
            }

        error_rate = errors / max(invocations, 1)
        latency_score = max(0, min(1, 1 - (latency - 200) / 5000))
        error_score = max(0, 1 - error_rate)
        availability = 1.0 if invocations > 0 else 0.0

        score = (
            latency_score * 0.25
            + error_score * 0.30
            + availability * 0.25
            + 0.20  # throughput baseline
        )

        if score >= 0.9:
            status = "healthy"
        elif score >= 0.7:
            status = "degraded"
        else:
            status = "critical"

        return {
            "score": round(score * 100),
            "status": status,
            "components": {
                "latency": round(latency_score, 3),
                "error_rate": round(error_score, 3),
                "availability": round(availability, 3),
            },
            "invocations": int(invocations),
            "errors": int(errors),
            "avg_latency_ms": round(latency, 1),
        }
