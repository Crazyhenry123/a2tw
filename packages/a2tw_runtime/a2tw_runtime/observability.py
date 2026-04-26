"""Minimal structured logging for the SDK.

We emit JSON-per-line so CloudWatch Insights queries in the monitoring
service ( services/observability ) can parse fields without regex. The
observability service already assumes JSON log lines for tool calls.

No external deps — stdlib ``logging`` + json only. Importing this
module configures the root logger; that's a deliberate module-import
side effect because the SDK runs in a freshly-built container where
we want a consistent format from the first log line on.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from typing import Any


class JsonFormatter(logging.Formatter):
    """Format log records as one JSON object per line.

    We pull AgentCore correlation ids from env if present — the
    deployment runtime sets ``AGENTCORE_SESSION_ID`` on each invocation
    — so downstream dashboards can join log lines to sessions.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)

        sid = os.environ.get("AGENTCORE_SESSION_ID")
        if sid:
            payload["session_id"] = sid
        return json.dumps(payload, ensure_ascii=False)


def configure(level: str = "INFO") -> None:
    """Idempotent logger setup. Call once at cold start."""
    root = logging.getLogger()
    root.setLevel(level)
    # Reset handlers to avoid stacking on repeated imports/tests.
    for h in list(root.handlers):
        root.removeHandler(h)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
