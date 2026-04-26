"""Dept-scope assertion helpers for router layers.

The scope-check pattern is identical across the dept-admin workstation
routers: given a resource id, join to ``identity.users`` via the owning
user's ``department`` and reject if the admin isn't scoped to it.

This module centralizes the join so a new route can't forget a field or
use the wrong column. Callers stay thin:

    await assert_owner_dept_scope(
        session, admin,
        sql="SELECT u.department FROM tools.tools t "
            "JOIN identity.users u ON u.id = t.owner_id WHERE t.id = :id",
        params={"id": tool_id},
        not_found_detail="Tool not found",
    )

For the indirect case where the resource owns a tool that owns a user,
callers supply the full SELECT chain. We deliberately don't generate the
SQL — each resource has its own join topology, and passing SQL keeps the
helper small and transparent.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import check_dept_scope


async def assert_owner_dept_scope(
    session: AsyncSession,
    admin: dict,
    *,
    sql: str,
    params: dict[str, Any],
    not_found_detail: str = "Resource not found",
    forbidden_detail: str = "Not permitted for this department",
) -> dict:
    """Run ``sql`` (must SELECT ``department``), enforce scope, return the row.

    Returns the row mapping so callers can pull additional joined columns
    without re-querying (e.g. the tool_id for a coding session).

    Raises 404 if the row is missing, 403 if the admin isn't in the target
    department. A NULL ``department`` column is treated as "no department"
    and always fails scope (never matches a dept-admin's dept) — that's the
    safe default for suspended / unassigned users.
    """
    row = (
        await session.execute(text(sql), params)
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail=not_found_detail)
    if "department" not in row:
        raise RuntimeError(
            "assert_owner_dept_scope SQL must SELECT a 'department' column"
        )
    if not check_dept_scope(admin, row["department"]):
        raise HTTPException(status_code=403, detail=forbidden_detail)
    return dict(row)
