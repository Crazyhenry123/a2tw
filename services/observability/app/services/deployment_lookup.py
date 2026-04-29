"""Resolve a deployment_id to the fields observability needs.

The observability service reads deployments.deployments directly (same
Aurora cluster, search_path extended in dependencies.get_session) rather
than calling the deployment service over HTTP — keeps the monitoring
request path single-digit ms and avoids one more hop when rendering
dashboards.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class DeploymentRef:
    id: str
    user_id: str
    workspace_id: str
    status: str
    agentcore_resources: dict[str, Any]
    # Human-readable labels pulled from joined workspace + proposal
    # tables. Optional because single-row lookups (``get_deployment``)
    # don't always join; the list endpoint populates them.
    workspace_name: str | None = None
    proposal_id: str | None = None
    system_type: str | None = None
    started_at: str | None = None

    @property
    def runtime_id(self) -> str | None:
        return self.agentcore_resources.get("runtime_id") or None

    @property
    def runtime_arn(self) -> str | None:
        return self.agentcore_resources.get("runtime_arn") or None

    @property
    def endpoint_arn(self) -> str | None:
        return self.agentcore_resources.get("endpoint_arn") or None

    @property
    def runtime_name(self) -> str | None:
        """CloudWatch dimension value. The build_orchestrator writes
        runtime_id as the bedrock-agentcore runtime ID (e.g. 'rt-abc123'),
        and AgentCore publishes metrics under that same ID as the
        AgentRuntimeName dimension."""
        return self.runtime_id


async def get_deployment(
    session: AsyncSession, deployment_id: str
) -> DeploymentRef | None:
    """Fetch a deployment row. Returns None if not found."""
    row = (
        await session.execute(
            text(
                "SELECT id::text, user_id::text, workspace_id::text, "
                "status, COALESCE(agentcore_resources, '{}'::jsonb) AS resources "
                "FROM deployments.deployments WHERE id = :id"
            ),
            {"id": deployment_id},
        )
    ).mappings().first()
    if not row:
        return None
    return DeploymentRef(
        id=row["id"],
        user_id=row["user_id"],
        workspace_id=row["workspace_id"],
        status=row["status"],
        agentcore_resources=row["resources"] or {},
    )


async def list_user_deployments(
    session: AsyncSession,
    user_id: str,
    role_level: int,
    limit: int = 100,
) -> list[DeploymentRef]:
    """List deployments the user can monitor. Admins (level <= 1) see all.

    Joins workspace + proposal so the caller can render a human-readable
    label (``WorkspaceName · Proposal type · started ...``) instead of a
    UUID + runtime_id slug in the dropdown. Left joins so a deployment
    whose proposal was deleted still appears with graceful fallbacks.
    """
    base_select = (
        "SELECT d.id::text AS id, d.user_id::text AS user_id, "
        "       d.workspace_id::text AS workspace_id, d.status, "
        "       COALESCE(d.agentcore_resources, '{}'::jsonb) AS resources, "
        "       d.started_at, d.proposal_id::text AS proposal_id, "
        "       w.name AS workspace_name, "
        "       p.system_type AS system_type "
        "  FROM deployments.deployments d "
        "  LEFT JOIN workspaces.workspaces w ON w.id = d.workspace_id "
        "  LEFT JOIN generator.system_proposals p ON p.id = d.proposal_id "
    )
    if role_level <= 1:
        q = base_select + " ORDER BY d.started_at DESC LIMIT :limit"
        params = {"limit": limit}
    else:
        q = base_select + " WHERE d.user_id = :uid ORDER BY d.started_at DESC LIMIT :limit"
        params = {"uid": user_id, "limit": limit}

    rows = (await session.execute(text(q), params)).mappings().all()
    return [
        DeploymentRef(
            id=r["id"],
            user_id=r["user_id"],
            workspace_id=r["workspace_id"],
            status=r["status"],
            agentcore_resources=r["resources"] or {},
            workspace_name=r.get("workspace_name"),
            proposal_id=r.get("proposal_id"),
            system_type=r.get("system_type"),
            started_at=(
                r["started_at"].isoformat() if r.get("started_at") else None
            ),
        )
        for r in rows
    ]


def assert_can_view(deployment: DeploymentRef, user_id: str, role_level: int) -> None:
    """Ownership check. Admins pass; owners pass; everyone else 403."""
    from fastapi import HTTPException

    if role_level <= 1:
        return
    if deployment.user_id == user_id:
        return
    raise HTTPException(status_code=403, detail="not your deployment")
