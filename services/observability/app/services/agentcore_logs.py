"""AgentCore log tail — reads CloudWatch log events for a runtime.

Bedrock AgentCore writes runtime logs to log groups with a Bedrock-
assigned random suffix:

    /aws/bedrock-agentcore/runtimes/<runtime-name>-<SUFFIX>-DEFAULT
    /aws/bedrock-agentcore/runtimes/<runtime-name>-<SUFFIX>-<endpoint>

We don't store that suffix anywhere, so we discover the real group
name via describe-log-groups with the `<runtime-name>-` prefix and
pick the endpoint variant when available (that's where the logs from
real invocations land).

An earlier version assumed `/aws/bedrock-agentcore/runtime-logs/<id>`
which never existed — produced silent empty results. Fixed 2026-04-24
after listing actual log groups in dev.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

RETRY_CONFIG = Config(retries={"max_attempts": 2}, connect_timeout=5, read_timeout=10)
LOG_GROUP_PREFIX = "/aws/bedrock-agentcore/runtimes/"


class AgentCoreLogsClient:
    """Read-only CloudWatch Logs client scoped to AgentCore runtime logs."""

    def __init__(self, region: str = "us-east-1"):
        self._logs = boto3.client("logs", region_name=region, config=RETRY_CONFIG)
        self._region = region
        # Cache resolved runtime-name → log-group name so we don't
        # pay a describe-log-groups call per request. Groups don't
        # change over the lifetime of a runtime.
        self._group_cache: dict[tuple[str, str], str] = {}

    async def resolve_group(
        self, runtime_name: str, endpoint_name: str = "DEFAULT"
    ) -> str | None:
        """Resolve runtime name → actual CloudWatch log group name.

        Prefers the endpoint variant (that's where invocation logs go).
        Returns None if no group exists yet — the runtime was never
        invoked or logging isn't provisioned.
        """
        cache_key = (runtime_name, endpoint_name)
        if cache_key in self._group_cache:
            return self._group_cache[cache_key]

        loop = asyncio.get_running_loop()
        group = await loop.run_in_executor(
            None, lambda: self._discover_group(runtime_name, endpoint_name)
        )
        if group:
            self._group_cache[cache_key] = group
        return group

    def _discover_group(self, runtime_name: str, endpoint_name: str) -> str | None:
        prefix = f"{LOG_GROUP_PREFIX}{runtime_name}-"
        try:
            resp = self._logs.describe_log_groups(
                logGroupNamePrefix=prefix, limit=50
            )
        except ClientError as e:
            logger.warning("describe_log_groups failed for %s: %s", runtime_name, e)
            return None

        groups = [g["logGroupName"] for g in resp.get("logGroups", [])]
        if not groups:
            return None

        # Prefer an endpoint-specific group (where invocation logs land).
        endpoint_suffix = f"-{endpoint_name}" if endpoint_name != "DEFAULT" else None
        if endpoint_suffix:
            for g in groups:
                if g.endswith(endpoint_suffix):
                    return g

        # Fall back to the -DEFAULT variant, then the first match.
        for g in groups:
            if g.endswith("-DEFAULT"):
                return g
        return groups[0]

    async def tail_events(
        self,
        runtime_name: str,
        endpoint_name: str = "DEFAULT",
        since_minutes: int = 60,
        limit: int = 100,
        filter_pattern: str | None = None,
        next_token: str | None = None,
    ) -> dict[str, Any]:
        """Return recent log events for a runtime.

        Returns {events: [...], next_token, log_group}. log_group is
        echoed back so callers can surface which group was tailed.
        """
        group = await self.resolve_group(runtime_name, endpoint_name)
        if not group:
            return {"events": [], "next_token": None, "log_group": None}

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self._filter_events(
                group, since_minutes, limit, filter_pattern, next_token
            ),
        )

    def _filter_events(
        self,
        group: str,
        since_minutes: int,
        limit: int,
        filter_pattern: str | None,
        next_token: str | None,
    ) -> dict[str, Any]:
        end = datetime.now(timezone.utc)
        start = end - timedelta(minutes=since_minutes)

        kwargs: dict[str, Any] = {
            "logGroupName": group,
            "startTime": int(start.timestamp() * 1000),
            "endTime": int(end.timestamp() * 1000),
            "limit": max(1, min(limit, 1000)),
            "interleaved": True,
        }
        if filter_pattern:
            kwargs["filterPattern"] = filter_pattern
        if next_token:
            kwargs["nextToken"] = next_token

        try:
            resp = self._logs.filter_log_events(**kwargs)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code == "ResourceNotFoundException":
                # Log group never got any streams yet — valid empty state.
                return {"events": [], "next_token": None, "log_group": group}
            # AccessDenied, Throttling, and other transient errors: log the
            # detail server-side and return a structured "unavailable" result
            # so the whole /logs endpoint doesn't 500 on IAM drift. Users see
            # an empty list with an error code instead of a broken page.
            logger.warning(
                "filter_log_events failed for %s (%s): %s", group, code, e
            )
            return {
                "events": [],
                "next_token": None,
                "log_group": group,
                "error": code or "unknown",
            }

        events = [
            {
                "timestamp": datetime.fromtimestamp(
                    ev["timestamp"] / 1000, tz=timezone.utc
                ).isoformat(),
                "ingested_at": datetime.fromtimestamp(
                    ev.get("ingestionTime", ev["timestamp"]) / 1000,
                    tz=timezone.utc,
                ).isoformat(),
                "message": ev.get("message", ""),
                "stream": ev.get("logStreamName", ""),
                "event_id": ev.get("eventId"),
            }
            for ev in resp.get("events", [])
        ]
        return {
            "events": events,
            "next_token": resp.get("nextToken"),
            "log_group": group,
        }

    async def list_sessions(
        self,
        runtime_name: str,
        endpoint_name: str = "DEFAULT",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List recent log streams (session IDs) for a runtime."""
        group = await self.resolve_group(runtime_name, endpoint_name)
        if not group:
            return []

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self._describe_streams(group, limit)
        )

    def _describe_streams(self, group: str, limit: int) -> list[dict[str, Any]]:
        try:
            resp = self._logs.describe_log_streams(
                logGroupName=group,
                orderBy="LastEventTime",
                descending=True,
                limit=max(1, min(limit, 50)),
            )
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code == "ResourceNotFoundException":
                return []
            # Same rationale as _filter_events: don't 500 on IAM/throttle —
            # return an empty list so the Runtime-status tab still works.
            logger.warning(
                "describe_log_streams failed for %s (%s): %s", group, code, e
            )
            return []

        streams = []
        for s in resp.get("logStreams", []):
            last = s.get("lastEventTimestamp")
            first = s.get("firstEventTimestamp")
            streams.append(
                {
                    "session_id": s.get("logStreamName"),
                    "first_event_at": (
                        datetime.fromtimestamp(
                            first / 1000, tz=timezone.utc
                        ).isoformat()
                        if first
                        else None
                    ),
                    "last_event_at": (
                        datetime.fromtimestamp(
                            last / 1000, tz=timezone.utc
                        ).isoformat()
                        if last
                        else None
                    ),
                    "stored_bytes": s.get("storedBytes", 0),
                }
            )
        return streams
