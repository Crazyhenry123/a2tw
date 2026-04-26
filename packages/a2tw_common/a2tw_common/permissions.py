"""Permission checking utilities for RBAC enforcement.

Provides helpers to check a user's permissions array against a required
resource:action pair, with superadmin wildcard bypass.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException


def has_permission(user: dict, resource: str, action: str) -> bool:
    """Check if *user* has permission for *resource:action*.

    Superadmin (level 0) always returns True.
    Other roles check their permissions JSONB array for exact match,
    resource wildcard (resource:*), or global wildcard (*:*).
    """
    if user.get("role_level", 99) == 0:
        return True
    perms = user.get("permissions") or []
    return (
        f"{resource}:{action}" in perms
        or f"{resource}:*" in perms
        or "*:*" in perms
    )


def require_write_permission(user: dict, resource: str, action: str) -> None:
    """Raise 403 if user lacks the required permission.

    Call at the top of write endpoints (POST/PATCH/DELETE).
    """
    if not has_permission(user, resource, action):
        raise HTTPException(
            status_code=403,
            detail=f"Missing permission: {resource}:{action}",
        )
