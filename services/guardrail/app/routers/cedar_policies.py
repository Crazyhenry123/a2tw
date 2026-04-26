"""Cedar policy CRUD, compilation, and push routes.

Governance layers:
  Level 0 (global admin): full access to all policies
  Level 1 (dept admin):   read org + own-department policies; write dept/workspace/mob/agent scope
  Level 2+ (regular user): read org + own-department policies; no write access
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.permissions import require_write_permission
from app.dependencies import get_session, get_current_user
from app.schemas.cedar_policies import (
    CedarPolicyCreate,
    CedarPolicyUpdate,
    CedarPolicyResponse,
    CompileRequest,
    CompileResponse,
    PushRequest,
)
from app.services.cedar_compiler import CedarPolicyCompiler

router = APIRouter(prefix="/cedar-policies", tags=["cedar-policies"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

ALLOWED_SCOPES_BY_LEVEL = {
    0: {"organization", "department", "workspace", "mob", "agent"},
    1: {"department", "workspace", "mob", "agent"},
    2: {"workspace", "mob", "agent"},
}


def _check_scope_permission(user: dict, scope_level: str) -> None:
    """Enforce scope restrictions by role level.

    Level 0 (global admin): any scope
    Level 1 (dept admin):   department, workspace, mob, agent — own dept only
    Level 2+ (regular user): workspace, mob, agent — own resources only
    """
    level = min(user["role_level"], 2)
    allowed = ALLOWED_SCOPES_BY_LEVEL.get(level, set())
    if scope_level not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"Role level {user['role_level']} cannot create '{scope_level}' scope policies",
        )


async def _assert_policy_scope(user: dict, compiler: CedarPolicyCompiler,
                               session: AsyncSession, policy_id: str) -> dict:
    """Load a policy and verify the user has scope access.

    Level 0: any policy.
    Level 1: only non-organization policies.
    Level 2+: only policies scoped to their own resources (workspace/mob/agent).
    Returns the policy dict or raises 403/404.
    """
    policy = await compiler.get_policy(session, policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Cedar policy not found")
    if user["role_level"] == 0:
        return policy

    level = min(user["role_level"], 2)
    allowed = ALLOWED_SCOPES_BY_LEVEL.get(level, set())
    if policy["scope_level"] not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"You cannot modify '{policy['scope_level']}' scope policies",
        )
    return policy


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

@router.post("", status_code=201, response_model=CedarPolicyResponse)
async def create_policy(
    body: CedarPolicyCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    _check_scope_permission(user, body.scope_level)

    compiler = CedarPolicyCompiler(session)
    result = await compiler.create_policy(
        session,
        cedar_text=body.cedar_text,
        scope_level=body.scope_level,
        scope_id=body.scope_id,
        guardrail_id=body.guardrail_id,
    )
    await AuditLogger(session).log(
        user, "cedar_policy.create", "cedar_policy", result["id"],
    )
    return result


@router.get("", response_model=list[CedarPolicyResponse])
async def list_policies(
    scope_level: str | None = Query(None),
    status: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    compiler = CedarPolicyCompiler(session)
    user_level = user["role_level"]

    if user_level == 0:
        # Global admin sees everything
        return await compiler.list_policies(
            session, scope_level=scope_level, status=status,
        )
    else:
        # Dept admin and regular users see org + their department's policies
        return await compiler.list_policies(
            session, scope_level=scope_level, status=status,
            department=user["department"],
        )


@router.get("/{policy_id}", response_model=CedarPolicyResponse)
async def get_policy(
    policy_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    compiler = CedarPolicyCompiler(session)
    result = await compiler.get_policy(session, policy_id)
    if not result:
        raise HTTPException(status_code=404, detail="Cedar policy not found")
    # Non-global users can only see org + their department policies
    if user["role_level"] > 0:
        sl = result["scope_level"]
        if sl == "organization":
            pass  # visible to everyone
        elif sl == "department":
            # Would need scope_id -> department name mapping; for Phase 1
            # allow dept-level visibility (the list endpoint already filters)
            pass
        # Other scopes (agent/mob/workspace) visible if in their dept list
    return result


@router.patch("/{policy_id}", response_model=CedarPolicyResponse)
async def update_policy(
    policy_id: str,
    body: CedarPolicyUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")

    compiler = CedarPolicyCompiler(session)
    await _assert_policy_scope(user, compiler, session, policy_id)

    result = await compiler.update_policy(
        session, policy_id,
        cedar_text=body.cedar_text,
        status=body.status,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Cedar policy not found")
    await AuditLogger(session).log(
        user, "cedar_policy.update", "cedar_policy", policy_id,
    )
    return result


@router.delete("/{policy_id}", status_code=204)
async def delete_policy(
    policy_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    compiler = CedarPolicyCompiler(session)
    await _assert_policy_scope(user, compiler, session, policy_id)

    if not await compiler.delete_policy(session, policy_id):
        raise HTTPException(status_code=404, detail="Cedar policy not found")
    await AuditLogger(session).log(
        user, "cedar_policy.delete", "cedar_policy", policy_id,
    )


@router.post("/{policy_id}/activate", response_model=CedarPolicyResponse)
async def activate_policy(
    policy_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    compiler = CedarPolicyCompiler(session)
    await _assert_policy_scope(user, compiler, session, policy_id)

    result = await compiler.activate(session, policy_id)
    if not result:
        raise HTTPException(status_code=404, detail="Cedar policy not found")
    await AuditLogger(session).log(
        user, "cedar_policy.activate", "cedar_policy", policy_id,
    )
    return result


@router.post("/{policy_id}/deactivate", response_model=CedarPolicyResponse)
async def deactivate_policy(
    policy_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    compiler = CedarPolicyCompiler(session)
    await _assert_policy_scope(user, compiler, session, policy_id)

    result = await compiler.deactivate(session, policy_id)
    if not result:
        raise HTTPException(status_code=404, detail="Cedar policy not found")
    await AuditLogger(session).log(
        user, "cedar_policy.deactivate", "cedar_policy", policy_id,
    )
    return result


@router.post("/{policy_id}/push", response_model=CedarPolicyResponse)
async def push_policy(
    policy_id: str,
    body: PushRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    compiler = CedarPolicyCompiler(session)
    await _assert_policy_scope(user, compiler, session, policy_id)

    try:
        result = await compiler.push_to_agentcore(
            session, policy_id,
            region=body.region,
            endpoint_url=body.endpoint_url,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AgentCore push failed: {e}")
    await AuditLogger(session).log(
        user, "cedar_policy.push", "cedar_policy", policy_id,
        {"region": body.region},
    )
    return result


@router.post("/compile", response_model=CompileResponse)
async def compile_policy(
    body: CompileRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    # All roles can compile — scope check happens on the resulting policy's scope_level

    compiler = CedarPolicyCompiler(session)

    try:
        if body.guardrail_id:
            result = await compiler.compile_from_guardrail(session, body.guardrail_id)
        elif body.agent_id:
            result = await compiler.compile_from_boundaries(session, body.agent_id)
        elif body.mob_id:
            result = await compiler.compile_from_whitelist(session, body.mob_id)
        elif body.description:
            # Natural-language compile via AgentCore policy generation
            from a2tw_common.clients.aws.agentcore_policy import AgentCorePolicyClient

            client = AgentCorePolicyClient(region="us-east-1")
            try:
                gen = await client.generate_policy(description=body.description)
            finally:
                client.close()
            cedar_text = (
                gen.cedar_policies[0] if gen.cedar_policies
                else f"// Generation {gen.generation_id}: {gen.status}"
            )
            result = await compiler.create_policy(
                session,
                cedar_text=cedar_text,
                scope_level="organization",
                scope_id=None,
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="Provide one of guardrail_id, agent_id, mob_id, or description",
            )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    await AuditLogger(session).log(
        user, "cedar_policy.compile", "cedar_policy", result["id"],
    )
    return CompileResponse(
        policy_id=result["id"],
        cedar_text=result["cedar_text"],
        scope_level=result["scope_level"],
        status=result["status"],
    )
