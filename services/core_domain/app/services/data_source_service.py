"""Data Source CRUD and MOB/Workspace binding using raw SQL."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class DataSourceService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_data_source(self, user_id: str, data: dict) -> dict:
        result = await self.session.execute(
            text(
                "INSERT INTO data_sources.data_sources"
                " (user_id, name, description, source_type, source_config,"
                "  discovered_resource_arn, region, status, instructions)"
                " VALUES (:uid, :name, :desc, :stype, CAST(:config AS jsonb),"
                "  :arn, :region, 'active', :instructions)"
                " RETURNING id"
            ),
            {
                "uid": user_id,
                "name": data["name"],
                "desc": data.get("description", ""),
                "stype": data["source_type"],
                "config": json.dumps(data.get("source_config", {})),
                "arn": data.get("discovered_resource_arn"),
                "region": data.get("region", "us-east-1"),
                "instructions": data.get("instructions", ""),
            },
        )
        ds_id = str(result.mappings().first()["id"])
        await self.session.commit()
        return await self.get_data_source(ds_id)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_data_source(
        self,
        ds_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict | None:
        q = (
            "SELECT id, user_id, name, description, source_type, source_config,"
            " discovered_resource_arn, region, status, instructions, created_at, updated_at"
            " FROM data_sources.data_sources WHERE id = :did"
        )
        params: dict = {"did": ds_id}

        if user_id is not None and role_level is not None and role_level > 1:
            q += " AND user_id = :uid"
            params["uid"] = user_id

        result = await self.session.execute(text(q), params)
        row = result.mappings().first()
        if not row:
            return None

        mob_ids = await self._get_mob_ids(ds_id)
        workspace_ids = await self._get_workspace_ids(ds_id)
        return _row_to_dict(row, mob_ids, workspace_ids)

    async def list_data_sources(
        self,
        user_id: str,
        role_level: int = 2,
        offset: int = 0,
        limit: int = 50,
        source_type: str | None = None,
    ) -> dict:
        conditions = []
        params: dict[str, Any] = {"offset": offset, "limit": limit}

        if role_level > 1:
            conditions.append("user_id = :uid")
            params["uid"] = user_id
        if source_type:
            conditions.append("source_type = :stype")
            params["stype"] = source_type

        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""

        count_r = await self.session.execute(
            text(f"SELECT COUNT(*) FROM data_sources.data_sources{where}"), params,
        )
        total = count_r.scalar() or 0

        result = await self.session.execute(
            text(
                f"SELECT id, user_id, name, description, source_type, source_config,"
                f" discovered_resource_arn, region, status, instructions, created_at, updated_at"
                f" FROM data_sources.data_sources{where}"
                f" ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )

        items = []
        for row in result.mappings():
            ds_id = str(row["id"])
            mob_ids = await self._get_mob_ids(ds_id)
            workspace_ids = await self._get_workspace_ids(ds_id)
            items.append(_row_to_dict(row, mob_ids, workspace_ids))

        return {"items": items, "total": total, "offset": offset, "limit": limit}

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def update_data_source(
        self,
        ds_id: str,
        user_id: str,
        role_level: int,
        data: dict,
    ) -> dict | None:
        existing = await self.get_data_source(ds_id, user_id, role_level)
        if not existing:
            return None

        updates = {k: v for k, v in data.items() if v is not None}
        if not updates:
            return existing

        set_parts = []
        params: dict[str, Any] = {"did": ds_id}
        for key, value in updates.items():
            if key == "source_config":
                params[key] = json.dumps(value)
                set_parts.append(f"{key} = CAST(:{key} AS jsonb)")
            else:
                params[key] = value
                set_parts.append(f"{key} = :{key}")

        set_parts.append("updated_at = NOW()")
        await self.session.execute(
            text(f"UPDATE data_sources.data_sources SET {', '.join(set_parts)} WHERE id = :did"),
            params,
        )
        await self.session.commit()
        return await self.get_data_source(ds_id)

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    async def delete_data_source(
        self, ds_id: str, user_id: str, role_level: int,
    ) -> bool:
        q = "DELETE FROM data_sources.data_sources WHERE id = :did"
        params: dict = {"did": ds_id}
        if role_level > 1:
            q += " AND user_id = :uid"
            params["uid"] = user_id
        result = await self.session.execute(text(q), params)
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # MOB Binding
    # ------------------------------------------------------------------

    async def bind_to_mob(self, ds_id: str, mob_id: str) -> None:
        await self.session.execute(
            text(
                "INSERT INTO data_sources.mob_data_sources (mob_id, data_source_id)"
                " VALUES (:mid, :did) ON CONFLICT DO NOTHING"
            ),
            {"mid": mob_id, "did": ds_id},
        )
        await self.session.commit()

    async def unbind_from_mob(self, ds_id: str, mob_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM data_sources.mob_data_sources"
                " WHERE mob_id = :mid AND data_source_id = :did"
            ),
            {"mid": mob_id, "did": ds_id},
        )
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # Workspace Binding
    # ------------------------------------------------------------------

    async def bind_to_workspace(self, ds_id: str, ws_id: str) -> None:
        await self.session.execute(
            text(
                "INSERT INTO data_sources.workspace_data_sources (workspace_id, data_source_id)"
                " VALUES (:wid, :did) ON CONFLICT DO NOTHING"
            ),
            {"wid": ws_id, "did": ds_id},
        )
        await self.session.commit()

    async def unbind_from_workspace(self, ds_id: str, ws_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM data_sources.workspace_data_sources"
                " WHERE workspace_id = :wid AND data_source_id = :did"
            ),
            {"wid": ws_id, "did": ds_id},
        )
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _get_mob_ids(self, ds_id: str) -> list[str]:
        r = await self.session.execute(
            text("SELECT mob_id FROM data_sources.mob_data_sources WHERE data_source_id = :did"),
            {"did": ds_id},
        )
        return [str(row["mob_id"]) for row in r.mappings()]

    async def _get_workspace_ids(self, ds_id: str) -> list[str]:
        r = await self.session.execute(
            text("SELECT workspace_id FROM data_sources.workspace_data_sources WHERE data_source_id = :did"),
            {"did": ds_id},
        )
        return [str(row["workspace_id"]) for row in r.mappings()]


def _row_to_dict(row, mob_ids: list[str], workspace_ids: list[str]) -> dict:
    config = row["source_config"]
    if isinstance(config, str):
        config = json.loads(config)
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "name": row["name"],
        "description": row["description"],
        "source_type": row["source_type"],
        "source_config": config,
        "discovered_resource_arn": row["discovered_resource_arn"],
        "region": row["region"],
        "status": row["status"],
        "instructions": row["instructions"] or "",
        "mob_ids": mob_ids,
        "workspace_ids": workspace_ids,
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
