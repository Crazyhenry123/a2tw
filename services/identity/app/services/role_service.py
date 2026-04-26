"""Role CRUD operations."""

from __future__ import annotations

import json
import logging
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class RoleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_roles(self) -> list[dict]:
        result = await self.session.execute(
            text(
                "SELECT id, name, level, permissions, quota_template_id,"
                " is_system, created_at, updated_at"
                " FROM identity.roles ORDER BY level ASC"
            )
        )
        return [_role_row_to_dict(row) for row in result.mappings()]

    async def get_by_id(self, role_id: str) -> dict | None:
        result = await self.session.execute(
            text(
                "SELECT id, name, level, permissions, quota_template_id,"
                " is_system, created_at, updated_at"
                " FROM identity.roles WHERE id = :rid"
            ),
            {"rid": role_id},
        )
        row = result.mappings().first()
        return _role_row_to_dict(row) if row else None

    async def create_role(self, data: dict) -> dict:
        role_id = str(uuid.uuid4())
        permissions_json = json.dumps(data.get("permissions", []))

        await self.session.execute(
            text(
                "INSERT INTO identity.roles (id, name, level, permissions, quota_template_id, is_system)"
                " VALUES (:id, :name, :level, CAST(:permissions AS jsonb), :qt_id, false)"
            ),
            {
                "id": role_id,
                "name": data["name"],
                "level": data["level"],
                "permissions": permissions_json,
                "qt_id": data.get("quota_template_id"),
            },
        )
        await self.session.commit()
        return await self.get_by_id(role_id)

    async def update_role(self, role_id: str, data: dict) -> dict | None:
        existing = await self.get_by_id(role_id)
        if not existing:
            return None

        fields = {}
        if data.get("name") is not None:
            fields["name"] = data["name"]
        if data.get("level") is not None:
            fields["level"] = data["level"]
        if data.get("quota_template_id") is not None:
            fields["quota_template_id"] = data["quota_template_id"]

        set_parts = [f"{k} = :{k}" for k in fields]

        if data.get("permissions") is not None:
            set_parts.append("permissions = CAST(:permissions AS jsonb)")
            fields["permissions"] = json.dumps(data["permissions"])

        if not set_parts:
            return existing

        set_clause = ", ".join(set_parts)
        await self.session.execute(
            text(
                f"UPDATE identity.roles SET {set_clause}, updated_at = NOW()"
                " WHERE id = :rid"
            ),
            {**fields, "rid": role_id},
        )
        await self.session.commit()
        return await self.get_by_id(role_id)

    async def delete_role(self, role_id: str) -> bool:
        role = await self.get_by_id(role_id)
        if not role:
            return False
        if role["is_system"]:
            raise ValueError("Cannot delete system roles")

        await self.session.execute(
            text("DELETE FROM identity.roles WHERE id = :rid AND is_system = false"),
            {"rid": role_id},
        )
        await self.session.commit()
        return True


def _role_row_to_dict(row) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "level": row["level"],
        "permissions": row["permissions"] if isinstance(row["permissions"], list) else [],
        "quota_template_id": str(row["quota_template_id"]) if row["quota_template_id"] else None,
        "is_system": row["is_system"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
