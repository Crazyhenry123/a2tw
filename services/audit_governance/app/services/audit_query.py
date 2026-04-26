"""Audit event query service — reads from governance.audit_events."""

from __future__ import annotations

import json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class AuditQueryService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_events(
        self,
        action: str | None = None,
        resource_type: str | None = None,
        department: str | None = None,
        actor_id: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        """Query audit events with optional filters."""
        where_parts: list[str] = []
        params: dict = {"offset": offset, "limit": limit}

        if action:
            where_parts.append("action = :action")
            params["action"] = action
        if resource_type:
            where_parts.append("resource_type = :rtype")
            params["rtype"] = resource_type
        if department:
            where_parts.append("department = :dept")
            params["dept"] = department
        if actor_id:
            where_parts.append("actor_id = :actor_id")
            params["actor_id"] = actor_id

        where = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""

        count_r = await self.session.execute(
            text(f"SELECT COUNT(*) FROM governance.audit_events{where}"),
            params,
        )
        total = count_r.scalar()

        result = await self.session.execute(
            text(
                f"SELECT id, actor_id, actor_email, actor_role, action,"
                f" resource_type, resource_id, department, details,"
                f" occurred_at, created_at"
                f" FROM governance.audit_events{where}"
                f" ORDER BY occurred_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )

        items = []
        for r in result.mappings():
            details = r["details"]
            if isinstance(details, str):
                details = json.loads(details)
            items.append({
                "id": str(r["id"]),
                "actor_id": str(r["actor_id"]),
                "actor_email": r["actor_email"] or "",
                "actor_role": r["actor_role"] or "",
                "action": r["action"],
                "resource_type": r["resource_type"],
                "resource_id": r["resource_id"] or "",
                "department": r["department"] or "",
                "details": details,
                "timestamp": r["occurred_at"].isoformat() if r["occurred_at"] else "",
            })

        return items, total
