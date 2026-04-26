"""Admin user management routes.

Global admins can view and manage all users.
Dept admins can only view and manage users within their own department.
Role assignment is restricted to global admins only.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import check_dept_scope, require_global_admin
from app.dependencies import get_session, require_admin
from app.schemas.user import UserListResponse, UserRoleAssignment, UserStatusUpdate
from app.services.user_service import UserService

router = APIRouter(prefix="/admin/users", tags=["admin-users"])


@router.get("", response_model=UserListResponse)
async def list_users(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    department: str | None = None,
    status: str | None = None,
    role: str | None = None,
    search: str | None = None,
    include_test: bool = Query(False, description="Include test users (@test.com)"),
    admin: dict = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    # Dept admins are always scoped to their own department
    if admin["role_level"] == 1:
        department = admin["department"]

    svc = UserService(session)
    users, total = await svc.list_users(
        offset=offset, limit=limit, department=department,
        status=status, role=role, search=search, include_test=include_test,
    )
    return UserListResponse(items=users, total=total, offset=offset, limit=limit)


@router.get("/{user_id}")
async def get_user(
    user_id: str,
    admin: dict = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = UserService(session)
    user = await svc.get_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Dept admins can only view users in their department
    if admin["role_level"] == 1:
        target_dept = user.get("department") if isinstance(user, dict) else getattr(user, "department", None)
        if not check_dept_scope(admin, target_dept):
            raise HTTPException(status_code=403, detail="User is not in your department")

    return user


@router.patch("/{user_id}/role")
async def assign_role(
    user_id: str,
    body: UserRoleAssignment,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = UserService(session)
    updated = await svc.assign_role(user_id, body.role_id)
    if not updated:
        raise HTTPException(status_code=404, detail="User not found")
    return updated


@router.patch("/{user_id}/status")
async def update_status(
    user_id: str,
    body: UserStatusUpdate,
    admin: dict = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    # Verify the target user belongs to the admin's department (if dept admin)
    if admin["role_level"] == 1:
        target = await session.execute(
            text("SELECT department FROM identity.users WHERE id = :uid"),
            {"uid": user_id},
        )
        target_row = target.mappings().first()
        if not target_row:
            raise HTTPException(status_code=404, detail="User not found")
        if not check_dept_scope(admin, target_row["department"]):
            raise HTTPException(status_code=403, detail="User is not in your department")

    # Dept admin (level 1): suspension limited to 48 hours
    if body.status == "suspended" and admin["role_level"] == 1:
        if body.duration_hours is None:
            raise HTTPException(400, "Department admins must specify duration_hours for suspension")
        if body.duration_hours > 48:
            raise HTTPException(400, "Department admins can suspend for at most 48 hours")

    svc = UserService(session)
    updated = await svc.update_status(
        user_id, body.status,
        suspended_by=admin["id"],
        duration_hours=body.duration_hours,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="User not found")
    return updated
