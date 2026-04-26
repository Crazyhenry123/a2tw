"""Shared dev-mode authentication that reuses the request session.

This module provides a `get_current_user` dependency that:
- Reads X-Dev-User-Id or X-Dev-User-Email headers, OR the equivalent
  `x_dev_user_id` / `x_dev_user_email` query parameters (required for
  browser EventSource clients — EventSource cannot set custom headers).
- Queries identity.users using the SAME session as the request (no leak)
- Returns a user dict with profile + role info
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_AUTH_QUERY_BY_ID = text(
    "SELECT u.id, u.email, u.display_name, u.department, u.department_id,"
    " u.job_title, u.status,"
    " r.id as role_id, r.name as role_name, r.level as role_level, r.permissions"
    " FROM identity.users u"
    " JOIN identity.roles r ON u.role_id = r.id"
    " WHERE u.id = :uid"
)

_AUTH_QUERY_BY_EMAIL = text(
    "SELECT u.id, u.email, u.display_name, u.department, u.department_id,"
    " u.job_title, u.status,"
    " r.id as role_id, r.name as role_name, r.level as role_level, r.permissions"
    " FROM identity.users u"
    " JOIN identity.roles r ON u.role_id = r.id"
    " WHERE u.email = :email"
)


async def resolve_user_from_headers(session: AsyncSession, request: Request) -> dict:
    """Resolve user from dev-auth headers (or equivalent query params).

    Precedence: headers first, then query-string fallback.  The query-string
    path exists purely so browser EventSource clients can authenticate — they
    cannot set custom headers.  Anything that can set headers should do so.

    Uses fully-qualified table names (identity.users, identity.roles)
    so it works regardless of the session's current search_path.
    """
    user_id = request.headers.get("X-Dev-User-Id")
    user_email = request.headers.get("X-Dev-User-Email")

    # Query-string fallback (EventSource only). Keys match common dev tooling.
    if not user_id:
        user_id = request.query_params.get("x_dev_user_id")
    if not user_email:
        user_email = request.query_params.get("x_dev_user_email")

    if not user_id and not user_email:
        raise HTTPException(
            status_code=401,
            detail=(
                "Authentication required. Provide X-Dev-User-Id or "
                "X-Dev-User-Email header (or equivalent query param)."
            ),
        )

    if user_id:
        result = await session.execute(_AUTH_QUERY_BY_ID, {"uid": user_id})
    else:
        result = await session.execute(_AUTH_QUERY_BY_EMAIL, {"email": user_email})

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
        "department_id": str(row["department_id"]) if row["department_id"] else None,
        "job_title": row["job_title"],
        "status": row["status"],
        "role_id": str(row["role_id"]),
        "role_name": row["role_name"],
        "role_level": row["role_level"],
        "permissions": row["permissions"],
    }
