"""Unit tests for a2tw_runtime.observability.

P3-3 coverage gap fix: the observability service (a separate
microservice) parses these log lines with JSON-schema-aware queries.
If the format regresses, dashboards break silently. Pin it.
"""

from __future__ import annotations

import io
import json
import logging
import sys
from pathlib import Path

import pytest

SDK_ROOT = Path(__file__).resolve().parents[1]
if str(SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(SDK_ROOT))

from a2tw_runtime.observability import JsonFormatter, configure  # noqa: E402


def _capture_log(configure_env: dict | None = None) -> tuple[logging.Logger, io.StringIO]:
    """Set up a logger with JsonFormatter writing to an in-memory stream."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger(f"test.observability.{id(buf)}")
    logger.handlers = [handler]
    logger.setLevel("DEBUG")
    logger.propagate = False
    return logger, buf


def test_format_is_valid_json_per_line():
    logger, buf = _capture_log()
    logger.info("hello world")
    line = buf.getvalue().strip()
    payload = json.loads(line)  # must round-trip as JSON
    assert payload["msg"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["logger"].startswith("test.observability.")
    assert "ts" in payload


def test_exception_field_included_when_exc_info_present():
    logger, buf = _capture_log()
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("caught")
    payload = json.loads(buf.getvalue().strip())
    assert "exc" in payload
    assert "ValueError" in payload["exc"]
    assert "boom" in payload["exc"]


def test_session_id_populated_from_env(monkeypatch):
    monkeypatch.setenv("AGENTCORE_SESSION_ID", "sess-abc-123")
    logger, buf = _capture_log()
    logger.info("msg")
    payload = json.loads(buf.getvalue().strip())
    assert payload["session_id"] == "sess-abc-123"


def test_session_id_absent_when_env_unset(monkeypatch):
    monkeypatch.delenv("AGENTCORE_SESSION_ID", raising=False)
    logger, buf = _capture_log()
    logger.info("msg")
    payload = json.loads(buf.getvalue().strip())
    assert "session_id" not in payload


def test_configure_is_idempotent():
    """configure() can be called multiple times (cold starts, tests)
    without stacking handlers."""
    configure("INFO")
    n1 = len(logging.getLogger().handlers)
    configure("DEBUG")
    n2 = len(logging.getLogger().handlers)
    assert n1 == n2 == 1, (
        f"configure stacked handlers: {n1} → {n2}"
    )


def test_non_ascii_message_safe():
    """JsonFormatter uses ensure_ascii=False implicitly; verify."""
    logger, buf = _capture_log()
    logger.info("日本語のメッセージ")
    payload = json.loads(buf.getvalue().strip())
    assert payload["msg"] == "日本語のメッセージ"
