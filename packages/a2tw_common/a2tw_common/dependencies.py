"""Shared FastAPI dependency functions."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session(request: Request, schema: str = "public") -> AsyncSession:
    """Yield an AsyncSession with the given schema search_path."""
    session = request.app.state.session_factory()
    try:
        await session.execute(text(f"SET search_path TO {schema}, public"))
        yield session
    finally:
        await session.close()


async def get_redis(request: Request):
    """Return the shared Redis client."""
    return request.app.state.redis


async def get_current_user(request: Request) -> dict:
    """Dev auth: reads X-Dev-User-Id or X-Dev-User-Email header.

    Looks up user in the identity schema and returns a dict with
    user profile + role information.
    """
    user_id = request.headers.get("X-Dev-User-Id")
    user_email = request.headers.get("X-Dev-User-Email")

    if not user_id and not user_email:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide X-Dev-User-Id or X-Dev-User-Email header.",
        )

    session = request.app.state.session_factory()
    try:
        await session.execute(text("SET search_path TO identity, public"))
        if user_id:
            result = await session.execute(
                text(
                    "SELECT u.id, u.email, u.display_name, u.department, u.department_id, u.job_title, u.status,"
                    " r.id as role_id, r.name as role_name, r.level as role_level, r.permissions"
                    " FROM identity.users u"
                    " JOIN identity.roles r ON u.role_id = r.id"
                    " WHERE u.id = :uid"
                ),
                {"uid": user_id},
            )
        else:
            result = await session.execute(
                text(
                    "SELECT u.id, u.email, u.display_name, u.department, u.department_id, u.job_title, u.status,"
                    " r.id as role_id, r.name as role_name, r.level as role_level, r.permissions"
                    " FROM identity.users u"
                    " JOIN identity.roles r ON u.role_id = r.id"
                    " WHERE u.email = :email"
                ),
                {"email": user_email},
            )

        row = result.mappings().first()
        if not row:
            raise HTTPException(status_code=401, detail="User not found")
        if row["status"] != "active":
            raise HTTPException(status_code=403, detail="User account is not active")

        return {
            "id": str(row["id"]),
            "email": row["email"],
            "display_name": row["display_name"],
            "department": row["department"],
            "department_id": str(row["department_id"]) if row.get("department_id") else None,
            "job_title": row["job_title"],
            "status": row["status"],
            "role_id": str(row["role_id"]),
            "role_name": row["role_name"],
            "role_level": row["role_level"],
            "permissions": row["permissions"],
        }
    finally:
        await session.close()


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    """Guard: requires role level <= 1 (superadmin or dept_admin)."""
    if user["role_level"] > 1:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def require_global_admin(user: dict = Depends(get_current_user)) -> dict:
    """Guard: requires role level 0 (superadmin only). For platform-wide operations."""
    if user["role_level"] > 0:
        raise HTTPException(status_code=403, detail="Global admin access required")
    return user


async def require_dept_admin(user: dict = Depends(get_current_user)) -> dict:
    """Guard: requires role level <= 1. Dept admins are scoped to their department."""
    if user["role_level"] > 1:
        raise HTTPException(status_code=403, detail="Department admin access required")
    return user


def check_dept_scope(user: dict, target_department: str) -> bool:
    """Check if a dept_admin can access resources in the target department.
    Global admins (level 0) bypass all scope checks.
    """
    if user["role_level"] == 0:
        return True  # global admin sees everything
    if user["role_level"] == 1:
        return user.get("department") == target_department
    return False
