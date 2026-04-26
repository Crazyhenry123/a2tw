"""User request/response schemas."""

from typing import Literal

from pydantic import BaseModel


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str
    department: str
    job_title: str
    role_id: str
    role_name: str
    role_level: int
    status: str
    created_at: str
    updated_at: str


class UserUpdate(BaseModel):
    display_name: str | None = None
    department: str | None = None
    job_title: str | None = None


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    offset: int
    limit: int


class UserRoleAssignment(BaseModel):
    role_id: str


class UserStatusUpdate(BaseModel):
    status: Literal["active", "suspended", "deactivated"]
    duration_hours: float | None = None  # For suspension: max 48h for dept_admin
