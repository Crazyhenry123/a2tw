"""Guardrail enforcement for Expert Agent — checks input/output via guardrail service."""

import logging
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

GUARDRAIL_TIMEOUT = 5.0


async def check_guardrails(
    content: str,
    scope_type: str = "input",
    bedrock_guardrail_id: str | None = None,
    agent_id: str | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Check content against guardrails via the guardrail service.

    ``workspace_id`` is what scopes local-rule enforcement to whichever
    guardrails the workspace actually attached. Callers who don't pass
    it fall back to "no local rules fire" (Bedrock-only, if an ID is
    provided). This is intentional — enforcement should follow config.

    Returns:
        {"safe": bool, "violations": list, "processed_content": str}
    """
    # Use admin user for internal guardrail checks (system-to-system)
    auth_user = user_id or "00000000-0000-0000-0000-000000000100"
    try:
        async with httpx.AsyncClient(timeout=GUARDRAIL_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.guardrail_service_url}/api/v1/guardrails/evaluate",
                json={
                    "content": content,
                    "scope_type": scope_type,
                    "bedrock_guardrail_id": bedrock_guardrail_id,
                    "agent_id": agent_id,
                    "workspace_id": workspace_id,
                },
                headers={"X-Dev-User-Id": auth_user},
            )
            if resp.status_code == 200:
                return resp.json()
            logger.warning("Guardrail service returned %d: %s", resp.status_code, resp.text[:200])
    except Exception:
        logger.warning("Guardrail check failed (non-fatal), allowing content", exc_info=True)

    # Fail-open: if guardrail service is unreachable, allow content
    return {"safe": True, "violations": [], "processed_content": content}


async def check_tool_call(
    agent_id: str,
    session_id: str | None,
    mob_id: str | None,
    tool_name: str,
    tool_args: dict | None = None,
) -> dict:
    """Call the policy gate endpoint to evaluate a tool call.

    Fail-open: if guardrail service is unreachable, ALLOW (same pattern as check_guardrails).
    """
    try:
        async with httpx.AsyncClient(timeout=GUARDRAIL_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.guardrail_service_url}/api/v1/guardrails/policy-gate/evaluate",
                json={
                    "agent_id": agent_id,
                    "session_id": session_id,
                    "mob_id": mob_id,
                    "tool_name": tool_name,
                    "tool_args": tool_args,
                },
                headers={"X-Dev-User-Id": "00000000-0000-0000-0000-000000000100"},
            )
            if resp.status_code == 200:
                return resp.json()
            logger.warning("Policy gate returned %d: %s", resp.status_code, resp.text[:200])
    except Exception:
        logger.warning("Policy gate check failed (non-fatal), allowing tool call", exc_info=True)

    # Fail-open
    return {
        "decision": "ALLOW",
        "decision_id": "",
        "policy_ids": [],
        "reason": "policy gate unreachable (fail-open)",
    }


async def get_mandatory_guardrail_ids() -> list[str]:
    """Fetch mandatory org-level guardrail IDs from the guardrail service."""
    try:
        async with httpx.AsyncClient(timeout=GUARDRAIL_TIMEOUT) as client:
            resp = await client.get(
                f"{settings.guardrail_service_url}/api/v1/guardrails-meta/mandatory",
                headers={"X-Dev-User-Id": "system"},
            )
            if resp.status_code == 200:
                guardrails = resp.json()
                return [g["id"] for g in guardrails if g.get("is_mandatory")]
    except Exception:
        logger.warning("Failed to fetch mandatory guardrails", exc_info=True)
    return []
