"""Department-scoped MCP / skill / tool management.

Dept admin uses these endpoints to:
  - pick MCPs and skills from the globally authorized catalog
  - author, submit, and publish department-owned Lambda-backed tools
  - preview removal impact and remove resources with a mitigation mode

Global admin's counterpart approval endpoints live in `admin_approvals.py`.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
import uuid

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.clients.aws.agentcore_gateway import AgentCoreGatewayClient
from a2tw_common.dependencies import check_dept_scope, require_dept_admin
from app.config import settings
from app.dependencies import get_session
from app.services.dept_gateway_manager import (
    DeptGatewayManager,
    MITIGATION_MODES,
    RESOURCE_KINDS,
)
from app.services.dept_tool_scanner import scan_dept_tool

router = APIRouter(prefix="/dept", tags=["dept-gateway"])
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Lambda ARN / S3 key validators (Security C1/C2): dept admins can author
# tools that reference AWS resources, so we must constrain which accounts and
# buckets are acceptable before the reference is accepted or published.
# ---------------------------------------------------------------------------

_LAMBDA_ARN_RE = re.compile(
    r"^arn:aws:lambda:(?P<region>[a-z0-9-]+):(?P<account>\d{12}):function:"
    r"(?P<name>[a-zA-Z0-9-_]+)(:(?P<qualifier>[a-zA-Z0-9$_-]+))?$"
)


def _parse_csv(val: str) -> list[str]:
    return [s.strip() for s in (val or "").split(",") if s.strip()]


def _assert_lambda_arn_allowed(arn: str) -> None:
    """Reject a Lambda ARN that doesn't match the ARN shape or whose account
    isn't in the configured allowlist. Empty allowlist = dev-only permissive.
    """
    m = _LAMBDA_ARN_RE.match(arn)
    if not m:
        raise HTTPException(
            status_code=400,
            detail="lambda_arn is not a valid AWS Lambda function ARN",
        )
    allowed = _parse_csv(settings.dept_tool_allowed_lambda_accounts)
    if allowed and m.group("account") not in allowed:
        raise HTTPException(
            status_code=400,
            detail=(
                "lambda_arn account "
                f"{m.group('account')} is not in the allowed accounts for dept tools"
            ),
        )


_FORBIDDEN_CREDENTIAL_CONFIG_KEYS = {
    # Don't let dept admins stuff secrets into server-side JSONB. Secrets
    # belong in AgentCore Identity (OAuth / secret provider) where they get
    # per-user scoping and KMS-backed encryption.
    "apikey", "api_key", "apisecret", "api_secret",
    "secret", "secrets", "password", "passwd",
    "token", "accesstoken", "access_token",
    "privatekey", "private_key",
    "clientsecret", "client_secret",
    "awssecretaccesskey", "aws_secret_access_key",
}


def _normalize_config_key(k: str) -> str:
    """Normalize a credential_config key for secret-shape matching.

    Uses NFKC to fold compatibility forms (full-width characters, ligatures),
    lowercases, and strips every Unicode whitespace/separator codepoint plus
    a handful of common obfuscation chars. An attacker sending
    "api key" or "api​key" therefore still normalizes to "apikey".
    """
    folded = unicodedata.normalize("NFKC", k).lower()
    return "".join(
        ch for ch in folded
        if not (ch.isspace() or unicodedata.category(ch).startswith("Z") or ch in {"-", "_", ".", "​", "‌", "‍", "﻿"})
    )


def _assert_credential_config_safe(cfg: dict | None) -> None:
    """Reject credential_config blobs that look like inline secrets.

    Raw secrets stored here would be plaintext in the DB (no KMS). This is a
    defense-in-depth guard while we wire the proper AgentCore Identity path
    — once that lands, the whole column can move to an identity-ref only.
    """
    if not cfg:
        return

    def _walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(k, str) and _normalize_config_key(k) in _FORBIDDEN_CREDENTIAL_CONFIG_KEYS:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"credential_config may not contain raw secret key {k!r}. "
                            "Register the secret in AgentCore Identity and reference it here instead."
                        ),
                    )
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(cfg)


def _assert_s3_key_allowed(s3_key: str) -> None:
    """Reject an S3 source key that doesn't point at an allowed bucket prefix.

    Accepts either a bare key (no s3:// scheme, bucket inferred later) or a
    full s3://bucket/key URI. If allowlist is empty, accept any value but
    still reject obviously invalid shapes.
    """
    if "://" in s3_key and not s3_key.startswith("s3://"):
        raise HTTPException(
            status_code=400,
            detail="lambda_source_s3_key must be an s3:// URI or bare key",
        )
    allowed_prefixes = _parse_csv(settings.dept_tool_allowed_s3_bucket_prefixes)
    if not allowed_prefixes:
        return
    if s3_key.startswith("s3://"):
        remainder = s3_key[len("s3://"):]
        bucket = remainder.split("/", 1)[0]
    else:
        # Without scheme we can't extract the bucket; reject for safety when
        # an allowlist is configured.
        raise HTTPException(
            status_code=400,
            detail="lambda_source_s3_key must include s3://<bucket>/<key> when a bucket allowlist is configured",
        )
    if not any(bucket.startswith(p) for p in allowed_prefixes):
        raise HTTPException(
            status_code=400,
            detail=(
                f"lambda_source_s3_key bucket {bucket!r} is not in the "
                "allowed bucket prefixes for dept tools"
            ),
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_department(user: dict, override: str | None) -> str:
    if override and user["role_level"] == 0:
        return override
    return user["department"]


def _assert_scope(user: dict, dept: str) -> None:
    if not check_dept_scope(user, dept):
        raise HTTPException(status_code=403, detail="Not in scope for this department")


def _assert_cross_dept_confirmed(
    user: dict,
    dept: str,
    confirm: bool,
    action: str,
) -> None:
    """M1: when a global admin (level 0) writes to a department that isn't
    their own, require an explicit ?confirm=true so a typo'd override
    can't silently break a different team.

    Reads (GET) should skip this — only mutating endpoints care.
    """
    if user.get("role_level") == 0 and dept and dept != user.get("department") and not confirm:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cross-department {action} on {dept!r} requires ?confirm=true "
                "(global admin override of non-home department)."
            ),
        )


def _manager(session: AsyncSession) -> DeptGatewayManager:
    client = AgentCoreGatewayClient(
        region=settings.aws_region,
        endpoint_url=settings.agentcore_endpoint_url or None,
    )
    return DeptGatewayManager(
        session=session,
        gateway_client=client,
        gateway_role_arn=settings.agentcore_gateway_role_arn,
    )


# ---------------------------------------------------------------------------
# Request/Response bodies
# ---------------------------------------------------------------------------

CredentialMode = Literal["shared_service", "per_user_oauth", "per_user_secret"]
ImplementationType = Literal["lambda_upload", "lambda_arn"]
MitigationMode = Literal[
    "deprecate_with_window", "remove_now", "replace_with", "notify_users_and_hold"
]


class MCPSelectionCreate(BaseModel):
    authorized_resource_id: str
    credential_mode: CredentialMode = "shared_service"
    credential_config: dict | None = None


class SkillSelectionCreate(BaseModel):
    skill_id: str


class DeptToolCreate(BaseModel):
    tool_name: str = Field(..., min_length=1, max_length=200, pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]*$")
    display_name: str = Field(..., min_length=1, max_length=256)
    description: str = ""
    category: str | None = None
    implementation_type: ImplementationType
    lambda_arn: str | None = None
    lambda_source_s3_key: str | None = None
    runtime_config: dict | None = None
    input_schema: dict | None = None
    output_schema: dict | None = None


class DeptToolUpdate(BaseModel):
    display_name: str | None = None
    description: str | None = None
    category: str | None = None
    lambda_arn: str | None = None
    lambda_source_s3_key: str | None = None
    runtime_config: dict | None = None
    input_schema: dict | None = None
    output_schema: dict | None = None


class SubmitApprovalBody(BaseModel):
    reason: str | None = None
    submission_notes: str | None = None


class RemoveBody(BaseModel):
    mitigation_mode: MitigationMode
    deprecate_window_days: int | None = Field(None, ge=1, le=365)


# ---------------------------------------------------------------------------
# Gateway (per-dept)
# ---------------------------------------------------------------------------

@router.get("/gateway")
async def get_gateway(
    department: str | None = Query(None),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    gw = await _manager(session).get_gateway(dept)
    if not gw:
        return {"department": dept, "gateway": None}
    gw["id"] = str(gw["id"])
    return {"department": dept, "gateway": gw}


@router.post("/gateway/ensure")
async def ensure_gateway(
    department: str | None = Query(None),
    confirm: bool = Query(False),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    _assert_cross_dept_confirmed(admin, dept, confirm, "gateway provisioning")
    gw = await _manager(session).ensure_gateway(dept, created_by=admin["id"])
    gw["id"] = str(gw["id"])
    return gw


@router.post("/gateway/sync")
async def sync_gateway(
    department: str | None = Query(None),
    confirm: bool = Query(False),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    _assert_cross_dept_confirmed(admin, dept, confirm, "gateway sync")
    return await _manager(session).sync_targets(dept)


# ---------------------------------------------------------------------------
# MCP selections
# ---------------------------------------------------------------------------

@router.get("/mcp-selections")
async def list_mcp_selections(
    department: str | None = Query(None),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    result = await session.execute(
        text(
            "SELECT dms.id, dms.authorized_resource_id, dms.credential_mode,"
            " dms.credential_config, dms.created_at,"
            " ar.resource_id, ar.resource_name, ar.description, ar.category"
            " FROM governance.department_mcp_selections dms"
            " JOIN governance.authorized_resources ar"
            "   ON ar.id = dms.authorized_resource_id"
            " WHERE dms.department = :dept"
            " ORDER BY dms.created_at DESC"
        ),
        {"dept": dept},
    )
    return [
        {
            "id": str(r["id"]),
            "authorized_resource_id": str(r["authorized_resource_id"]),
            "mcp_server_id": r["resource_id"],
            "mcp_server_name": r["resource_name"],
            "description": r["description"],
            "category": r["category"],
            "credential_mode": r["credential_mode"],
            "credential_config": r["credential_config"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in result.mappings()
    ]


@router.post("/mcp-selections", status_code=201)
async def create_mcp_selection(
    body: MCPSelectionCreate,
    department: str | None = Query(None),
    confirm: bool = Query(False),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    _assert_cross_dept_confirmed(admin, dept, confirm, "MCP selection create")

    check = await session.execute(
        text(
            "SELECT 1 FROM governance.authorized_resources"
            " WHERE id = :id AND resource_type = 'mcp_server' AND status = 'active'"
        ),
        {"id": body.authorized_resource_id},
    )
    if not check.first():
        raise HTTPException(
            status_code=404,
            detail="MCP server not in the globally authorized catalog",
        )

    # credential_mode is now constrained by the pydantic Literal above.

    # Security H1: reject raw secrets in credential_config — they belong in
    # AgentCore Identity, not in a plaintext JSONB column.
    _assert_credential_config_safe(body.credential_config)

    # Provision the dept gateway first so the INSERT never leaves us with a
    # selection row pointing at no gateway.
    mgr = _manager(session)
    try:
        await mgr.ensure_gateway(dept, created_by=admin["id"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gateway provisioning failed: {e}")

    sel_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.department_mcp_selections"
            " (id, department, authorized_resource_id, credential_mode,"
            "  credential_config, selected_by)"
            " VALUES (:id, :dept, :arid, :mode, CAST(:cfg AS jsonb), :by)"
            " ON CONFLICT (department, authorized_resource_id) DO UPDATE SET"
            "   credential_mode = EXCLUDED.credential_mode,"
            "   credential_config = EXCLUDED.credential_config,"
            "   status = 'live',"
            "   deprecate_until = NULL,"
            "   updated_at = NOW()"
            " RETURNING id"
        ),
        {
            "id": sel_id,
            "dept": dept,
            "arid": body.authorized_resource_id,
            "mode": body.credential_mode,
            "cfg": json.dumps(body.credential_config or {}),
            "by": admin["id"],
        },
    )
    await session.commit()

    try:
        await mgr.sync_targets(dept)
    except Exception:
        logger.exception("sync_targets failed after add; row is persisted, caller can retry sync")

    return {"selection_id": sel_id, "department": dept}


@router.get("/mcp-selections/{selection_id}/impact")
async def mcp_selection_impact(
    selection_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text("SELECT department FROM governance.department_mcp_selections WHERE id = :id"),
        {"id": selection_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="MCP selection not found")
    _assert_scope(admin, r["department"])
    return await _manager(session).tool_impact_report(
        department=r["department"],
        resource_kind="mcp_selection",
        resource_ref=selection_id,
    )


@router.delete("/mcp-selections/{selection_id}")
async def remove_mcp_selection(
    selection_id: str,
    body: RemoveBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text("SELECT department FROM governance.department_mcp_selections WHERE id = :id"),
        {"id": selection_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="MCP selection not found")
    _assert_scope(admin, r["department"])

    return await _manager(session).remove_resource(
        department=r["department"],
        resource_kind="mcp_selection",
        resource_ref=selection_id,
        mitigation_mode=body.mitigation_mode,
        removed_by=admin["id"],
        deprecate_window_days=body.deprecate_window_days,
    )


# ---------------------------------------------------------------------------
# Skill selections
# ---------------------------------------------------------------------------

@router.get("/skill-selections")
async def list_skill_selections(
    department: str | None = Query(None),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    result = await session.execute(
        text(
            "SELECT dss.id, dss.skill_id, dss.created_at,"
            " s.name, s.description, s.category"
            " FROM governance.department_skill_selections dss"
            " JOIN skills.skills s ON s.id = dss.skill_id"
            " WHERE dss.department = :dept"
            " ORDER BY dss.created_at DESC"
        ),
        {"dept": dept},
    )
    return [
        {
            "id": str(r["id"]),
            "skill_id": str(r["skill_id"]),
            "skill_name": r["name"],
            "description": r["description"],
            "category": r["category"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in result.mappings()
    ]


@router.post("/skill-selections", status_code=201)
async def create_skill_selection(
    body: SkillSelectionCreate,
    department: str | None = Query(None),
    confirm: bool = Query(False),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    _assert_cross_dept_confirmed(admin, dept, confirm, "skill selection create")

    check = await session.execute(
        text("SELECT 1 FROM skills.skills WHERE id = :id AND status = 'approved'"),
        {"id": body.skill_id},
    )
    if not check.first():
        raise HTTPException(status_code=404, detail="Skill not approved globally")

    mgr = _manager(session)
    try:
        await mgr.ensure_gateway(dept, created_by=admin["id"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gateway provisioning failed: {e}")

    sel_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.department_skill_selections"
            " (id, department, skill_id, selected_by, status, deprecate_until)"
            " VALUES (:id, :dept, :sid, :by, 'live', NULL)"
            " ON CONFLICT (department, skill_id) DO UPDATE SET"
            "   status = 'live', deprecate_until = NULL, updated_at = NOW()"
        ),
        {"id": sel_id, "dept": dept, "sid": body.skill_id, "by": admin["id"]},
    )
    await session.commit()

    try:
        await mgr.sync_targets(dept)
    except Exception:
        logger.exception("sync_targets failed after add; caller can retry")

    return {"selection_id": sel_id, "department": dept}


@router.get("/skill-selections/{selection_id}/impact")
async def skill_selection_impact(
    selection_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text("SELECT department FROM governance.department_skill_selections WHERE id = :id"),
        {"id": selection_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Skill selection not found")
    _assert_scope(admin, r["department"])
    return await _manager(session).tool_impact_report(
        department=r["department"],
        resource_kind="skill_selection",
        resource_ref=selection_id,
    )


@router.delete("/skill-selections/{selection_id}")
async def remove_skill_selection(
    selection_id: str,
    body: RemoveBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text("SELECT department FROM governance.department_skill_selections WHERE id = :id"),
        {"id": selection_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Skill selection not found")
    _assert_scope(admin, r["department"])

    return await _manager(session).remove_resource(
        department=r["department"],
        resource_kind="skill_selection",
        resource_ref=selection_id,
        mitigation_mode=body.mitigation_mode,
        removed_by=admin["id"],
        deprecate_window_days=body.deprecate_window_days,
    )


# ---------------------------------------------------------------------------
# Department tools (Lambda-backed)
# ---------------------------------------------------------------------------

@router.get("/tools")
async def list_dept_tools(
    department: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)

    params: dict = {"dept": dept}
    where = "department = :dept"
    if status_filter:
        where += " AND status = :status"
        params["status"] = status_filter

    result = await session.execute(
        text(
            "SELECT id, tool_name, display_name, description, category,"
            " implementation_type, lambda_arn, lambda_source_s3_key,"
            " runtime_config, input_schema, output_schema, status,"
            " deprecate_until, created_at, updated_at"
            f" FROM governance.department_tools WHERE {where}"
            " ORDER BY created_at DESC"
        ),
        params,
    )
    items = []
    for r in result.mappings():
        items.append({
            "id": str(r["id"]),
            "tool_name": r["tool_name"],
            "display_name": r["display_name"],
            "description": r["description"],
            "category": r["category"],
            "implementation_type": r["implementation_type"],
            "lambda_arn": r["lambda_arn"],
            "lambda_source_s3_key": r["lambda_source_s3_key"],
            "runtime_config": r["runtime_config"],
            "input_schema": r["input_schema"],
            "output_schema": r["output_schema"],
            "status": r["status"],
            "deprecate_until": r["deprecate_until"].isoformat() if r["deprecate_until"] else None,
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
        })
    return {"items": items, "total": len(items)}


@router.post("/tools", status_code=201)
async def create_dept_tool(
    body: DeptToolCreate,
    department: str | None = Query(None),
    confirm: bool = Query(False),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    dept = _resolve_department(admin, department)
    _assert_scope(admin, dept)
    _assert_cross_dept_confirmed(admin, dept, confirm, "dept tool create")

    if body.implementation_type == "lambda_arn" and not body.lambda_arn:
        raise HTTPException(status_code=400, detail="lambda_arn required for lambda_arn type")
    if body.implementation_type == "lambda_upload" and not body.lambda_source_s3_key:
        raise HTTPException(status_code=400, detail="lambda_source_s3_key required for lambda_upload type")

    # Security C1/C2: validate references against allowlists before accepting.
    if body.lambda_arn:
        _assert_lambda_arn_allowed(body.lambda_arn)
    if body.lambda_source_s3_key:
        _assert_s3_key_allowed(body.lambda_source_s3_key)

    tool_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.department_tools"
            " (id, department, tool_name, display_name, description, category,"
            "  implementation_type, lambda_arn, lambda_source_s3_key,"
            "  runtime_config, input_schema, output_schema, status, created_by)"
            " VALUES (:id, :dept, :name, :dname, :desc, :cat,"
            "  :itype, :larn, :ls3,"
            "  CAST(:rc AS jsonb), CAST(:is AS jsonb), CAST(:os AS jsonb),"
            "  'draft', :by)"
        ),
        {
            "id": tool_id,
            "dept": dept,
            "name": body.tool_name,
            "dname": body.display_name,
            "desc": body.description,
            "cat": body.category,
            "itype": body.implementation_type,
            "larn": body.lambda_arn,
            "ls3": body.lambda_source_s3_key,
            "rc": json.dumps(body.runtime_config or {}),
            "is": json.dumps(body.input_schema or {}),
            "os": json.dumps(body.output_schema or {}),
            "by": admin["id"],
        },
    )
    await session.commit()
    return {"id": tool_id, "status": "draft"}


@router.patch("/tools/{tool_id}")
async def update_dept_tool(
    tool_id: str,
    body: DeptToolUpdate,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text(
            "SELECT department, status FROM governance.department_tools WHERE id = :id"
        ),
        {"id": tool_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Tool not found")
    _assert_scope(admin, r["department"])
    if r["status"] not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail=f"Tool is {r['status']}; edit not allowed")

    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    # Security C1/C2: re-validate references on update.
    if "lambda_arn" in fields and fields["lambda_arn"]:
        _assert_lambda_arn_allowed(fields["lambda_arn"])
    if "lambda_source_s3_key" in fields and fields["lambda_source_s3_key"]:
        _assert_s3_key_allowed(fields["lambda_source_s3_key"])

    jsonb_fields = {"runtime_config", "input_schema", "output_schema"}
    set_parts = []
    params: dict = {"id": tool_id}
    for k, v in fields.items():
        if k in jsonb_fields:
            set_parts.append(f"{k} = CAST(:{k} AS jsonb)")
            params[k] = json.dumps(v)
        else:
            set_parts.append(f"{k} = :{k}")
            params[k] = v

    await session.execute(
        text(
            f"UPDATE governance.department_tools SET {', '.join(set_parts)},"
            " updated_at = NOW() WHERE id = :id"
        ),
        params,
    )
    await session.commit()
    return {"id": tool_id, "updated": list(fields.keys())}


@router.post("/tools/{tool_id}/submit")
async def submit_dept_tool_for_approval(
    tool_id: str,
    body: SubmitApprovalBody | None = None,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text(
            "SELECT department, status, implementation_type, lambda_arn,"
            " lambda_source_s3_key, input_schema, output_schema, runtime_config"
            " FROM governance.department_tools WHERE id = :id"
        ),
        {"id": tool_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Tool not found")
    _assert_scope(admin, r["department"])
    if r["status"] not in ("draft", "rejected"):
        raise HTTPException(status_code=409, detail=f"Cannot submit from {r['status']} state")

    # Guard against duplicate in-flight submissions even if the unique partial
    # index is absent on a stale DB.
    pending = await session.execute(
        text(
            "SELECT 1 FROM governance.dept_tool_approval_requests"
            " WHERE department_tool_id = :tid AND status = 'pending'"
            " LIMIT 1"
        ),
        {"tid": tool_id},
    )
    if pending.first():
        raise HTTPException(status_code=409, detail="A pending approval request already exists for this tool")

    # Security H3: run the pre-approval scan and attach the result. A
    # failing scan blocks submission — the dept admin must fix the
    # finding before asking for global review.
    scan_result = scan_dept_tool({
        "implementation_type": r["implementation_type"],
        "lambda_arn": r["lambda_arn"],
        "lambda_source_s3_key": r["lambda_source_s3_key"],
        "input_schema": r["input_schema"],
        "output_schema": r["output_schema"],
        "runtime_config": r["runtime_config"],
    })
    if scan_result["overall"] == "fail":
        raise HTTPException(
            status_code=400,
            detail={"message": "Pre-approval scan failed; fix findings before submitting", "scan_result": scan_result},
        )

    req_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.dept_tool_approval_requests"
            " (id, department_tool_id, requested_by, reason, submission_notes, scan_result)"
            " VALUES (:id, :tid, :by, :reason, :notes, CAST(:scan AS jsonb))"
        ),
        {
            "id": req_id,
            "tid": tool_id,
            "by": admin["id"],
            "reason": body.reason if body else None,
            "notes": body.submission_notes if body else None,
            "scan": json.dumps(scan_result),
        },
    )
    await session.execute(
        text(
            "UPDATE governance.department_tools"
            " SET status = 'pending_approval', updated_at = NOW()"
            " WHERE id = :id"
        ),
        {"id": tool_id},
    )
    await session.commit()
    return {
        "request_id": req_id,
        "tool_id": tool_id,
        "status": "pending_approval",
        "scan_result": scan_result,
    }


@router.post("/tools/{tool_id}/publish")
async def publish_dept_tool(
    tool_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Push an approved tool live — adds it as a gateway target."""
    row = await session.execute(
        text("SELECT department, status FROM governance.department_tools WHERE id = :id"),
        {"id": tool_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Tool not found")
    _assert_scope(admin, r["department"])
    if r["status"] != "approved":
        raise HTTPException(status_code=409, detail=f"Tool must be approved to publish (got {r['status']})")

    await session.execute(
        text(
            "UPDATE governance.department_tools"
            " SET status = 'live', updated_at = NOW()"
            " WHERE id = :id"
        ),
        {"id": tool_id},
    )
    await session.commit()

    mgr = _manager(session)
    await mgr.ensure_gateway(r["department"], created_by=admin["id"])
    try:
        sync_result = await mgr.sync_targets(r["department"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gateway sync failed: {e}")

    return {"id": tool_id, "status": "live", "sync": sync_result}


@router.get("/tools/{tool_id}/impact")
async def dept_tool_impact(
    tool_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text("SELECT department FROM governance.department_tools WHERE id = :id"),
        {"id": tool_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Tool not found")
    _assert_scope(admin, r["department"])
    return await _manager(session).tool_impact_report(
        department=r["department"],
        resource_kind="dept_tool",
        resource_ref=tool_id,
    )


@router.delete("/tools/{tool_id}")
async def remove_dept_tool(
    tool_id: str,
    body: RemoveBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    row = await session.execute(
        text("SELECT department FROM governance.department_tools WHERE id = :id"),
        {"id": tool_id},
    )
    r = row.mappings().first()
    if not r:
        raise HTTPException(status_code=404, detail="Tool not found")
    _assert_scope(admin, r["department"])

    # mitigation_mode is constrained by the pydantic Literal type.

    return await _manager(session).remove_resource(
        department=r["department"],
        resource_kind="dept_tool",
        resource_ref=tool_id,
        mitigation_mode=body.mitigation_mode,
        removed_by=admin["id"],
        deprecate_window_days=body.deprecate_window_days,
    )
