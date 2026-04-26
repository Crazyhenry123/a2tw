"""Role request/response schemas."""

from pydantic import BaseModel


class RoleCreate(BaseModel):
    name: str
    level: int
    permissions: list[str]
    quota_template_id: str | None = None


class RoleUpdate(BaseModel):
    name: str | None = None
    level: int | None = None
    permissions: list[str] | None = None
    quota_template_id: str | None = None


class RoleResponse(BaseModel):
    id: str
    name: str
    level: int
    permissions: list
    quota_template_id: str | None
    is_system: bool
    created_at: str
    updated_at: str
