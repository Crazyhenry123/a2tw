"""Evaluation routes for content safety and prompt scanning."""

import json
import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.dependencies import get_session, get_current_user
from app.schemas.evaluation import (
    EvaluateRequest, EvaluateResponse,
    PromptScanRequest, PromptScanResponse,
)
from app.services.content_evaluator import ContentEvaluator
from app.services.guardrail_service import GuardrailService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/guardrails", tags=["evaluation"])

_evaluator = ContentEvaluator(
    bedrock_region=settings.bedrock_region,
    bedrock_endpoint_url=settings.bedrock_endpoint_url or None,
    bedrock_enabled=settings.bedrock_guardrail_enabled,
)


# Scope-filter map: which scope_types should a given attached guardrail
# be considered for? ``both`` means the guardrail applies to input and
# output checks. ``behavioral`` guardrails are tool/policy-gate concerns
# and don't participate in content scanning here.
_SCOPE_ENFORCES = {
    "input": {"input", "both"},
    "output": {"output", "both"},
    "both": {"input", "output", "both"},
}


async def _resolve_enabled_rules(
    session: AsyncSession, workspace_id: str, scope_type: str,
) -> tuple[set[str], set[str]]:
    """Walk the workspace's attached guardrails, coalesce their rule
    configs into explicit allowlists of local-rule subtypes.

    Returns ``(enabled_pii, enabled_injection)``. Either set may be
    empty — empty means "workspace hasn't opted into that family."
    """
    # Includes the workspace-owner's own guardrails + org-level +
    # mandatory ones (same visibility as ``list_workspace_guardrails``).
    rows = await session.execute(
        text(
            "SELECT gc.id, gc.scope_type::text AS scope, gc.rules"
            "  FROM guardrails.guardrail_configs gc"
            " WHERE gc.is_mandatory = TRUE"
            "    OR gc.owner_id = ("
            "        SELECT user_id FROM workspaces.workspaces WHERE id = :wid"
            "    )"
        ),
        {"wid": workspace_id},
    )
    enabled_pii: set[str] = set()
    enabled_injection: set[str] = set()
    applicable = _SCOPE_ENFORCES.get(scope_type, {"input", "both"})
    for r in rows.mappings():
        if r["scope"] not in applicable:
            continue
        rules = r["rules"]
        if isinstance(rules, str):
            try:
                rules = json.loads(rules)
            except Exception:
                continue
        if not isinstance(rules, dict):
            continue
        # PII detection: presence of ``block_pii`` + ``pii_types`` list.
        if rules.get("block_pii") and isinstance(rules.get("pii_types"), list):
            for t in rules["pii_types"]:
                if isinstance(t, str):
                    enabled_pii.add(t)
        # Prompt-injection guardrail enables all injection patterns.
        if rules.get("detect_injection"):
            enabled_injection.update(
                {"ignore_instructions", "role_play", "system_override", "data_exfil"}
            )
    return enabled_pii, enabled_injection


@router.post("/evaluate", response_model=EvaluateResponse)
async def evaluate_content(
    body: EvaluateRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    # Resolve which local rules apply. Three paths, in priority order:
    #   1. ``scan_all_rules=True`` — explicit opt-in to the full rule set.
    #      Used by deployment safety probes and manual audit tools.
    #   2. ``workspace_id`` — scope to rules the workspace attached.
    #   3. neither — should have failed schema validation. Defensive
    #      default is still-empty sets (no local rules fire).
    enabled_pii: set[str] | frozenset[str] = set()
    enabled_injection: set[str] | frozenset[str] = set()
    if body.scan_all_rules:
        from app.services.local_rule_engine import (
            ALL_PII_SUBTYPES, ALL_INJECTION_SUBTYPES,
        )
        enabled_pii = ALL_PII_SUBTYPES
        enabled_injection = ALL_INJECTION_SUBTYPES
    elif body.workspace_id:
        try:
            enabled_pii, enabled_injection = await _resolve_enabled_rules(
                session, body.workspace_id, body.scope_type,
            )
        except Exception:
            # On infrastructure errors (missing workspace row, DB hiccup),
            # fall back to the full baseline rule set rather than silently
            # going unprotected. Bedrock guardrails still apply when an
            # explicit ID was passed.
            logger.exception(
                "Failed to resolve enabled rules for workspace %s; "
                "falling back to full baseline",
                body.workspace_id,
            )
            from app.services.local_rule_engine import (
                ALL_PII_SUBTYPES, ALL_INJECTION_SUBTYPES,
            )
            enabled_pii = ALL_PII_SUBTYPES
            enabled_injection = ALL_INJECTION_SUBTYPES

    result = await _evaluator.evaluate(
        body.content,
        body.scope_type,
        bedrock_guardrail_id=body.bedrock_guardrail_id,
        bedrock_guardrail_version=body.bedrock_guardrail_version,
        enabled_pii=enabled_pii,
        enabled_injection=enabled_injection,
    )

    # Persist violations if any were found and a guardrail ID is provided
    if not result["safe"] and body.bedrock_guardrail_id:
        svc = GuardrailService(session)
        for v in result["violations"]:
            await svc.record_violation(
                guardrail_id=body.bedrock_guardrail_id,
                agent_id=body.agent_id,
                scope_type=body.scope_type,
                violation_detail=v,
            )

    return EvaluateResponse(**result)


@router.post("/scan-prompt", response_model=PromptScanResponse)
async def scan_prompt(
    body: PromptScanRequest,
    user: dict = Depends(get_current_user),
):
    result = await _evaluator.scan_prompt(body.prompt)
    return PromptScanResponse(**result)


@router.get("/bedrock")
async def list_bedrock_guardrails(
    user: dict = Depends(get_current_user),
):
    """List guardrails configured in AWS Bedrock."""
    return await _evaluator.list_bedrock_guardrails()
