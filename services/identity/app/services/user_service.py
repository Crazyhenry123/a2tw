"""User CRUD operations."""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: str) -> dict | None:
        result = await self.session.execute(
            text(
                "SELECT u.id, u.email, u.display_name, u.department, u.job_title,"
                " u.status, u.created_at, u.updated_at,"
                " r.id as role_id, r.name as role_name, r.level as role_level"
                " FROM identity.users u JOIN identity.roles r ON u.role_id = r.id"
                " WHERE u.id = :uid"
            ),
            {"uid": user_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _user_row_to_dict(row)

    async def list_users(
        self,
        offset: int = 0,
        limit: int = 50,
        department: str | None = None,
        status: str | None = None,
        role: str | None = None,
        search: str | None = None,
        include_test: bool = False,
    ) -> tuple[list[dict], int]:
        where_clauses = []
        params: dict = {"offset": offset, "limit": limit}

        # Exclude test users by default (emails ending in @test.com)
        if not include_test:
            where_clauses.append("u.email NOT LIKE '%@test.com'")

        if department:
            where_clauses.append("u.department = :dept")
            params["dept"] = department
        if status:
            where_clauses.append("u.status = :status")
            params["status"] = status
        if role:
            where_clauses.append("r.name = :role")
            params["role"] = role
        if search:
            where_clauses.append(
                "(u.email ILIKE :search OR u.display_name ILIKE :search)"
            )
            params["search"] = f"%{search}%"

        where = " AND ".join(where_clauses) if where_clauses else "TRUE"

        # Count
        count_result = await self.session.execute(
            text(
                f"SELECT COUNT(*) FROM identity.users u"
                f" JOIN identity.roles r ON u.role_id = r.id"
                f" WHERE {where}"
            ),
            params,
        )
        total = count_result.scalar()

        # Fetch
        result = await self.session.execute(
            text(
                f"SELECT u.id, u.email, u.display_name, u.department, u.job_title,"
                f" u.status, u.created_at, u.updated_at,"
                f" r.id as role_id, r.name as role_name, r.level as role_level"
                f" FROM identity.users u JOIN identity.roles r ON u.role_id = r.id"
                f" WHERE {where}"
                f" ORDER BY u.created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )
        users = [_user_row_to_dict(row) for row in result.mappings()]
        return users, total

    async def update_user(self, user_id: str, data: dict) -> dict | None:
        fields = {k: v for k, v in data.items() if v is not None}
        if not fields:
            return await self.get_by_id(user_id)

        set_clause = ", ".join(f"{k} = :{k}" for k in fields)
        await self.session.execute(
            text(
                f"UPDATE identity.users SET {set_clause}, updated_at = NOW()"
                " WHERE id = :uid"
            ),
            {**fields, "uid": user_id},
        )
        await self.session.commit()
        return await self.get_by_id(user_id)

    async def assign_role(self, user_id: str, role_id: str) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE identity.users SET role_id = :rid, updated_at = NOW()"
                " WHERE id = :uid"
            ),
            {"uid": user_id, "rid": role_id},
        )
        await self.session.commit()
        return await self.get_by_id(user_id)

    async def update_status(
        self,
        user_id: str,
        status: str,
        suspended_by: str | None = None,
        duration_hours: float | None = None,
    ) -> dict | None:
        if status == "suspended":
            from datetime import datetime, timedelta, timezone
            now = datetime.now(timezone.utc)
            expires = now + timedelta(hours=duration_hours) if duration_hours else None
            await self.session.execute(
                text(
                    "UPDATE identity.users SET status = 'suspended',"
                    " suspended_by = :sby, suspended_at = :sat,"
                    " suspension_expires_at = :exp, updated_at = NOW()"
                    " WHERE id = :uid"
                ),
                {
                    "uid": user_id,
                    "sby": suspended_by,
                    "sat": now,
                    "exp": expires,
                },
            )
        elif status == "active":
            await self.session.execute(
                text(
                    "UPDATE identity.users SET status = 'active',"
                    " suspended_by = NULL, suspended_at = NULL,"
                    " suspension_expires_at = NULL, updated_at = NOW()"
                    " WHERE id = :uid"
                ),
                {"uid": user_id},
            )
        else:
            await self.session.execute(
                text(
                    "UPDATE identity.users SET status = :status, updated_at = NOW()"
                    " WHERE id = :uid"
                ),
                {"uid": user_id, "status": status},
            )
        await self.session.commit()
        return await self.get_by_id(user_id)


def _user_row_to_dict(row) -> dict:
    return {
        "id": str(row["id"]),
        "email": row["email"],
        "display_name": row["display_name"],
        "department": row["department"],
        "job_title": row["job_title"],
        "role_id": str(row["role_id"]),
        "role_name": row["role_name"],
        "role_level": row["role_level"],
        "status": row["status"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
