"""Two-tier resource authorization checker.

Checks:
  1. governance.authorized_resources — is the resource in the global catalog?
  2. governance.department_resource_selections — is it enabled for the user's department?

Graceful fallback: if no rows exist in authorized_resources for the given
resource_type, all resources of that type are allowed (no restrictions configured).
"""

from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def check_resource_authorized(
    session: AsyncSession,
    resource_type: str,
    resource_id: str,
    department: str,
    role_level: int = 2,
) -> None:
    """Verify that *resource_id* is authorized for use by *department*.

    Raises HTTPException(403) if the resource is not authorized.
    Does nothing if no authorization rules are configured for this type
    (graceful fallback — empty catalog means no restrictions).
    Admins (role_level <= 1) bypass all checks.
    """
    if role_level <= 1:
        return  # admin bypass

    # Step 1: Check if any resources of this type exist in the global catalog
    # (count ALL entries, not just active — suspended entries still mean the
    # catalog is in use and restrictions apply)
    count_r = await session.execute(
        text(
            "SELECT COUNT(*) FROM governance.authorized_resources"
            " WHERE resource_type = :rtype"
        ),
        {"rtype": resource_type},
    )
    total_catalog = count_r.scalar() or 0

    if total_catalog == 0:
        # No catalog entries for this type → no restrictions
        return

    # Step 2: Is this specific resource in the catalog?
    exists_r = await session.execute(
        text(
            "SELECT 1 FROM governance.authorized_resources"
            " WHERE resource_type = :rtype AND resource_id = :rid AND status = 'active'"
        ),
        {"rtype": resource_type, "rid": resource_id},
    )
    if not exists_r.scalar():
        raise HTTPException(
            status_code=403,
            detail=f"Resource {resource_type}:{resource_id} is not in the platform catalog",
        )

    # Step 3: Is this specific resource selected for the department?
    # If no selection exists for this resource, block it (department must explicitly enable)
    dept_exists_r = await session.execute(
        text(
            "SELECT 1 FROM governance.department_resource_selections"
            " WHERE department = :dept AND resource_type = :rtype AND resource_id = :rid"
        ),
        {"dept": department, "rtype": resource_type, "rid": resource_id},
    )
    if not dept_exists_r.scalar():
        raise HTTPException(
            status_code=403,
            detail=f"Resource {resource_type}:{resource_id} is not enabled for department '{department}'",
        )
