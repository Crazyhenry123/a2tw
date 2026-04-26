"""Tool execution playground routes.

Dept admins invoke a deployed Lambda with a test payload and view the
response + log tail. Each invoke writes a ``tools.tool_test_runs`` row for
audit/history. Dept scope gated via the deployment → tool → owner chain.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.dept_scope import assert_owner_dept_scope
from a2tw_common.dependencies import require_dept_admin
from app.dependencies import get_session
from app.services.tool_playground import (
    ToolPlaygroundError,
    ToolPlaygroundService,
    MAX_PAYLOAD_BYTES,
    INVOKE_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tool-playground", tags=["tool-playground"])


class InvokeBody(BaseModel):
    # Free-form JSON dict — Lambda handlers accept whatever the dept admin
    # sends. Size is validated here (before the service layer) so FastAPI
    # rejects oversize payloads with 422 instead of attempting to parse 10MB
    # of JSON into memory first.
    payload: dict = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _cap_payload_size(cls, v: dict) -> dict:
        # Cheap pre-check: reject pathologically deep nesting BEFORE json.dumps
        # recurses and blows the Python stack (default limit ~1000 frames).
        # Lambda's real sync handler almost never exceeds depth 10.
        if _dict_depth(v) > 50:
            raise ValueError("payload nesting too deep (max 50 levels)")
        try:
            size = len(json.dumps(v).encode("utf-8"))
        except (TypeError, ValueError):
            raise ValueError("payload is not JSON-serializable")
        if size > MAX_PAYLOAD_BYTES:
            raise ValueError(
                f"payload {size} bytes exceeds {MAX_PAYLOAD_BYTES} byte cap"
            )
        return v


def _dict_depth(value, _depth: int = 0) -> int:
    """Iterative-ish depth check; short-circuits above 60 to avoid its own DoS."""
    if _depth > 60:
        return _depth
    if isinstance(value, dict):
        return max((_dict_depth(v, _depth + 1) for v in value.values()), default=_depth)
    if isinstance(value, list):
        return max((_dict_depth(v, _depth + 1) for v in value), default=_depth)
    return _depth


async def _assert_deployment_scope(
    session: AsyncSession, admin: dict, deployment_id: str
) -> dict:
    return await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT d.id, d.tool_id, u.department"
            " FROM tools.tool_lambda_deployments d"
            " JOIN tools.tools t ON t.id = d.tool_id"
            " JOIN identity.users u ON u.id = t.owner_id"
            " WHERE d.id = :id"
        ),
        params={"id": deployment_id},
        not_found_detail="Deployment not found",
        forbidden_detail="Not permitted for this deployment",
    )


async def _assert_run_scope(
    session: AsyncSession, admin: dict, run_id: str
) -> dict:
    return await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT r.id, r.deployment_id, u.department"
            " FROM tools.tool_test_runs r"
            " JOIN tools.tools t ON t.id = r.tool_id"
            " JOIN identity.users u ON u.id = t.owner_id"
            " WHERE r.id = :id"
        ),
        params={"id": run_id},
        not_found_detail="Test run not found",
        forbidden_detail="Not permitted for this test run",
    )


@router.post("/deployments/{deployment_id}/invoke")
async def invoke_tool(
    deployment_id: str,
    body: InvokeBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Run the deployed Lambda against a test payload (synchronous)."""
    await _assert_deployment_scope(session, admin, deployment_id)
    svc = ToolPlaygroundService(session)
    try:
        result = await svc.invoke(
            deployment_id=deployment_id,
            payload=body.payload,
            invoked_by=admin["id"],
        )
    except ToolPlaygroundError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await AuditLogger(session).log(
        admin, f"tool.playground.invoke_{result['status']}",
        "tool_test_run", result["id"],
        {"deployment_id": deployment_id, "duration_ms": result.get("duration_ms")},
    )
    return result


@router.get("/deployments/{deployment_id}/runs")
async def list_test_runs(
    deployment_id: str,
    limit: int = Query(20, ge=1, le=100),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Recent test-run history for this deployment."""
    await _assert_deployment_scope(session, admin, deployment_id)
    svc = ToolPlaygroundService(session)
    return await svc.list_runs(deployment_id=deployment_id, limit=limit)


@router.get("/runs/{run_id}")
async def get_test_run(
    run_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Full detail of one test run (request + response + log tail)."""
    await _assert_run_scope(session, admin, run_id)
    svc = ToolPlaygroundService(session)
    result = await svc.get_run(run_id=run_id)
    if not result:
        raise HTTPException(status_code=404, detail="Test run not found")
    return result


@router.get("/limits")
async def playground_limits(
    admin: dict = Depends(require_dept_admin),
):
    """Expose caps for the UI (payload size, etc.) without hardcoding."""
    return {
        "max_payload_bytes": MAX_PAYLOAD_BYTES,
        "invoke_timeout_seconds": INVOKE_TIMEOUT_SECONDS,
    }
