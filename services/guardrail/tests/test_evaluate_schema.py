"""Tests for EvaluateRequest schema validation.

The schema refuses any request that would silently bypass enforcement:
without one of workspace_id / bedrock_guardrail_id / scan_all_rules,
local rules would fire on nothing, which is an unsafe default for a
live-traffic /evaluate endpoint.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.schemas.evaluation import EvaluateRequest


def test_rejects_request_without_any_enforcement_scope():
    with pytest.raises(ValidationError) as exc:
        EvaluateRequest(content="hello", scope_type="input")
    # The message mentions the three acceptable options so a caller
    # reading the 422 knows how to fix it.
    msg = str(exc.value)
    assert "workspace_id" in msg
    assert "bedrock_guardrail_id" in msg
    assert "scan_all_rules" in msg


def test_accepts_workspace_id_only():
    req = EvaluateRequest(content="hi", workspace_id="ws-1")
    assert req.workspace_id == "ws-1"
    assert req.scan_all_rules is False


def test_accepts_bedrock_id_only():
    req = EvaluateRequest(content="hi", bedrock_guardrail_id="bg-1")
    assert req.bedrock_guardrail_id == "bg-1"


def test_accepts_scan_all_rules_opt_in():
    req = EvaluateRequest(content="hi", scan_all_rules=True)
    assert req.scan_all_rules is True


def test_accepts_combinations():
    # All three together is valid; the router resolves priority.
    req = EvaluateRequest(
        content="hi",
        workspace_id="ws-1",
        bedrock_guardrail_id="bg-1",
        scan_all_rules=True,
    )
    assert req.workspace_id == "ws-1"
