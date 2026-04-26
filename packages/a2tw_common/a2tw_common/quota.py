"""Quota enforcement utilities.

Provides helpers for checking user quotas (via identity service) and
department throttles (via direct SQL on governance.department_throttles).
"""

from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# Maps resource type to the column in department_throttles and the count query
_DEPT_THROTTLE_MAP: dict[str, tuple[str, str]] = {
    "agents": (
        "max_agents",
        "SELECT COUNT(*) FROM agents.agents a"
        " JOIN identity.users u ON a.user_id = u.id"
        " WHERE u.department = :dept",
    ),
    "mobs": (
        "max_mobs",
        "SELECT COUNT(*) FROM mobs.mobs m"
        " JOIN identity.users u ON m.user_id = u.id"
        " WHERE u.department = :dept",
    ),
    "workspaces": (
        "max_workspaces",
        "SELECT COUNT(*) FROM workspaces.workspaces w"
        " JOIN identity.users u ON w.user_id = u.id"
        " WHERE u.department = :dept",
    ),
}


async def check_user_quota(
    identity_client,
    user_id: str,
    resource_type: str,
) -> None:
    """Check (without consuming) that the user has quota remaining.

    Raises HTTPException(429) if the quota is exhausted.
    On identity-service failures, allows the operation (fail-open).
    """
    try:
        result = await identity_client.check_quota(user_id, resource_type)
        if not result.get("allowed"):
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Quota exceeded for {resource_type}: "
                    f"{result.get('current_usage', '?')}/{result.get('limit', '?')}"
                ),
            )
    except HTTPException:
        raise
    except Exception:
        logger.warning(
            "Quota check failed (identity service unreachable?) — allowing operation",
            exc_info=True,
        )


async def consume_user_quota(
    identity_client,
    user_id: str,
    resource_type: str,
) -> None:
    """Consume one unit of quota. Call AFTER the resource is successfully created.

    Fire-and-forget: does not raise on failure.
    """
    try:
        await identity_client.consume_quota(user_id, resource_type)
    except Exception:
        logger.warning("Failed to consume quota for %s", resource_type, exc_info=True)


async def release_user_quota(
    identity_client,
    user_id: str,
    resource_type: str,
) -> None:
    """Release one unit of quota. Fire-and-forget."""
    try:
        await identity_client.release_quota(user_id, resource_type)
    except Exception:
        logger.warning("Failed to release quota for %s", resource_type, exc_info=True)


async def enforce_department_throttle(
    session: AsyncSession,
    department: str,
    resource_type: str,
) -> None:
    """Check that the department hasn't exceeded its throttle for *resource_type*.

    Raises HTTPException(429) if the department throttle is exceeded.
    If no throttle is configured for the department, allows the operation.
    """
    mapping = _DEPT_THROTTLE_MAP.get(resource_type)
    if not mapping:
        return  # no throttle for this resource type

    limit_col, count_query = mapping

    # Get department throttle
    r = await session.execute(
        text(f"SELECT {limit_col} FROM governance.department_throttles WHERE department = :dept"),
        {"dept": department},
    )
    row = r.scalar()
    if row is None:
        return  # no throttle configured

    limit_value = row

    # Count current usage
    cr = await session.execute(text(count_query), {"dept": department})
    current = cr.scalar() or 0

    if current >= limit_value:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Department throttle exceeded for {resource_type}: "
                f"{current}/{limit_value} (department: {department})"
            ),
        )


async def enforce_workspace_mob_limit(
    session: AsyncSession,
    identity_client,
    user_id: str,
    workspace_id: str,
) -> None:
    """Check per-workspace MOB count against user's max_mobs_per_workspace quota.

    Raises HTTPException(429) if the workspace already has the max allowed MOBs.
    """
    try:
        result = await identity_client.check_quota(user_id, "mobs_per_workspace")
        limit = result.get("limit", 999)
    except Exception:
        logger.warning("Could not check mobs_per_workspace quota — allowing", exc_info=True)
        return

    cr = await session.execute(
        text("SELECT COUNT(*) FROM workspaces.workspace_mobs WHERE workspace_id = :wid"),
        {"wid": workspace_id},
    )
    current = cr.scalar() or 0

    if current >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"MOB limit per workspace exceeded: {current}/{limit}",
        )
