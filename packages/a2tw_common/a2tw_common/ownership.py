"""Ownership verification utility for resource access control.

Provides a reusable helper that checks whether the requesting user owns a
resource, with automatic admin bypass (role level 0 or 1).
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def verify_ownership(
    session: AsyncSession,
    *,
    table: str,
    id_column: str,
    resource_id: str,
    user_id: str,
    role_level: int,
    owner_column: str = "user_id",
) -> dict:
    """Check that *user_id* owns the row, or the caller is an admin.

    Returns the row as a dict so the caller can use it directly.

    Raises:
        HTTPException 404 – resource does not exist.
        HTTPException 403 – resource exists but caller is not the owner and
                            is not an admin (role_level > 1).
    """
    result = await session.execute(
        text(f"SELECT {id_column}, {owner_column} FROM {table} WHERE {id_column} = :rid"),
        {"rid": resource_id},
    )
    row = result.mappings().first()

    if not row:
        raise HTTPException(status_code=404, detail="Resource not found")

    # Admins (superadmin=0, dept_admin=1) bypass ownership check
    if role_level <= 1:
        return dict(row)

    if str(row[owner_column]) != user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    return dict(row)
