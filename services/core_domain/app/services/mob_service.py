"""MOB CRUD and member management using raw SQL against the mobs schema."""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class MOBService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_mob(self, user_id: str, data: dict) -> dict:
        result = await self.session.execute(
            text(
                "INSERT INTO mobs.mobs"
                " (user_id, name, description, target_task, topology_type, topology_config, status, instructions)"
                " VALUES (:uid, :name, :desc, :task,"
                "  CAST(:topo AS mobs.topology_type), '{}'::jsonb, 'draft'::mobs.mob_status, :instructions)"
                " RETURNING id"
            ),
            {
                "uid": user_id,
                "name": data["name"],
                "desc": data.get("description", ""),
                "task": data.get("target_task", ""),
                "topo": data.get("topology_type", "serial_pipeline"),
                "instructions": data.get("instructions", ""),
            },
        )
        mob_id = str(result.mappings().first()["id"])

        # Add initial members
        for i, agent_id in enumerate(data.get("agent_ids", [])):
            await self.session.execute(
                text(
                    "INSERT INTO mobs.mob_members (mob_id, agent_id, execution_order)"
                    " VALUES (:mid, :aid, :order)"
                ),
                {"mid": mob_id, "aid": agent_id, "order": i},
            )

        await self.session.commit()
        return await self.get_mob(mob_id)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_mob(
        self,
        mob_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict | None:
        q = (
            "SELECT id, user_id, name, description, target_task,"
            " topology_type, status, instructions, created_at, updated_at"
            " FROM mobs.mobs WHERE id = :mid"
        )
        params: dict = {"mid": mob_id}

        if user_id is not None and role_level is not None and role_level > 1:
            q += " AND user_id = :uid"
            params["uid"] = user_id

        result = await self.session.execute(text(q), params)
        row = result.mappings().first()
        if not row:
            return None

        members_r = await self.session.execute(
            text(
                "SELECT agent_id, role_in_mob, execution_order"
                " FROM mobs.mob_members WHERE mob_id = :mid"
                " ORDER BY execution_order NULLS LAST"
            ),
            {"mid": mob_id},
        )
        members = [
            {
                "agent_id": str(m["agent_id"]),
                "role_in_mob": m["role_in_mob"],
                "execution_order": m["execution_order"],
            }
            for m in members_r.mappings()
        ]

        mcp_r = await self.session.execute(
            text(
                "SELECT catalog_id, resource_name"
                " FROM mobs.mob_mcp_servers WHERE mob_id = :mid"
                " ORDER BY created_at"
            ),
            {"mid": mob_id},
        )
        mcp_servers = [
            {"catalog_id": str(m["catalog_id"]), "resource_name": m["resource_name"]}
            for m in mcp_r.mappings()
        ]

        return _mob_row_to_dict(row, members, mcp_servers)

    async def list_mobs(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        params: dict = {"uid": user_id, "offset": offset, "limit": limit}

        count_r = await self.session.execute(
            text("SELECT COUNT(*) FROM mobs.mobs WHERE user_id = :uid"),
            params,
        )
        total = count_r.scalar()

        result = await self.session.execute(
            text(
                "SELECT id, user_id, name, description, target_task,"
                " topology_type, status, instructions, created_at, updated_at"
                " FROM mobs.mobs WHERE user_id = :uid"
                " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )

        mobs = []
        for row in result.mappings():
            members_r = await self.session.execute(
                text(
                    "SELECT agent_id, role_in_mob, execution_order"
                    " FROM mobs.mob_members WHERE mob_id = :mid"
                    " ORDER BY execution_order NULLS LAST"
                ),
                {"mid": str(row["id"])},
            )
            members = [
                {
                    "agent_id": str(m["agent_id"]),
                    "role_in_mob": m["role_in_mob"],
                    "execution_order": m["execution_order"],
                }
                for m in members_r.mappings()
            ]
            mcp_r = await self.session.execute(
                text(
                    "SELECT catalog_id, resource_name"
                    " FROM mobs.mob_mcp_servers WHERE mob_id = :mid"
                    " ORDER BY created_at"
                ),
                {"mid": str(row["id"])},
            )
            mcp_servers = [
                {"catalog_id": str(m["catalog_id"]), "resource_name": m["resource_name"]}
                for m in mcp_r.mappings()
            ]
            mobs.append(_mob_row_to_dict(row, members, mcp_servers))
        return mobs, total

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def update_mob(self, mob_id: str, user_id: str, data: dict) -> dict | None:
        fields = {k: v for k, v in data.items() if v is not None}
        if not fields:
            return await self.get_mob(mob_id)

        set_parts = []
        params = {"mid": mob_id, "uid": user_id}
        for k, v in fields.items():
            if k == "topology_type":
                set_parts.append(f"topology_type = CAST(:{k} AS mobs.topology_type)")
            elif k == "status":
                set_parts.append(f"status = CAST(:{k} AS mobs.mob_status)")
            else:
                set_parts.append(f"{k} = :{k}")
            params[k] = v

        set_clause = ", ".join(set_parts)
        await self.session.execute(
            text(
                f"UPDATE mobs.mobs SET {set_clause}, updated_at = NOW()"
                f" WHERE id = :mid AND user_id = :uid"
            ),
            params,
        )
        await self.session.commit()
        return await self.get_mob(mob_id)

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    async def delete_mob(self, mob_id: str, user_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM mobs.mobs WHERE id = :mid AND user_id = :uid"
                " RETURNING id"
            ),
            {"mid": mob_id, "uid": user_id},
        )
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # Members
    # ------------------------------------------------------------------

    async def add_member(
        self,
        mob_id: str,
        agent_id: str,
        role_in_mob: str | None = None,
        execution_order: int | None = None,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        # Verify MOB ownership before modifying members
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="mobs.mobs",
                id_column="id",
                resource_id=mob_id,
                user_id=user_id,
                role_level=role_level,
            )
        if execution_order is None:
            r = await self.session.execute(
                text(
                    "SELECT COALESCE(MAX(execution_order), -1) + 1 AS next_order"
                    " FROM mobs.mob_members WHERE mob_id = :mid"
                ),
                {"mid": mob_id},
            )
            execution_order = r.scalar()

        await self.session.execute(
            text(
                "INSERT INTO mobs.mob_members (mob_id, agent_id, role_in_mob, execution_order)"
                " VALUES (:mid, :aid, :role, :order)"
                " ON CONFLICT (mob_id, agent_id) DO UPDATE SET"
                "  role_in_mob = EXCLUDED.role_in_mob, execution_order = EXCLUDED.execution_order"
            ),
            {
                "mid": mob_id,
                "aid": agent_id,
                "role": role_in_mob,
                "order": execution_order,
            },
        )
        await self.session.commit()
        return await self.get_mob(mob_id)

    async def remove_member(
        self,
        mob_id: str,
        agent_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        # Verify MOB ownership before removing members
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="mobs.mobs",
                id_column="id",
                resource_id=mob_id,
                user_id=user_id,
                role_level=role_level,
            )
        await self.session.execute(
            text(
                "DELETE FROM mobs.mob_members"
                " WHERE mob_id = :mid AND agent_id = :aid"
            ),
            {"mid": mob_id, "aid": agent_id},
        )
        await self.session.commit()
        return await self.get_mob(mob_id)

    # ------------------------------------------------------------------
    # MCP Servers
    # ------------------------------------------------------------------

    async def add_mcp_server(
        self,
        mob_id: str,
        catalog_id: str,
        resource_name: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership
            await verify_ownership(self.session, table="mobs.mobs", id_column="id", resource_id=mob_id, user_id=user_id, role_level=role_level)

        await self.session.execute(
            text(
                "INSERT INTO mobs.mob_mcp_servers (mob_id, catalog_id, resource_name)"
                " VALUES (:mid, :cid, :name) ON CONFLICT DO NOTHING"
            ),
            {"mid": mob_id, "cid": catalog_id, "name": resource_name},
        )
        await self.session.commit()
        return await self.get_mob(mob_id)

    async def remove_mcp_server(
        self,
        mob_id: str,
        catalog_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership
            await verify_ownership(self.session, table="mobs.mobs", id_column="id", resource_id=mob_id, user_id=user_id, role_level=role_level)

        await self.session.execute(
            text(
                "DELETE FROM mobs.mob_mcp_servers"
                " WHERE mob_id = :mid AND catalog_id = :cid"
            ),
            {"mid": mob_id, "cid": catalog_id},
        )
        await self.session.commit()
        return await self.get_mob(mob_id)


def _mob_row_to_dict(row, members: list[dict] | None = None, mcp_servers: list[dict] | None = None) -> dict:
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "name": row["name"],
        "description": row["description"] or "",
        "target_task": row["target_task"] or "",
        "topology_type": str(row["topology_type"]) if row["topology_type"] else "serial_pipeline",
        "status": str(row["status"]) if row["status"] else "draft",
        "instructions": row["instructions"] or "",
        "members": members or [],
        "mcp_servers": mcp_servers or [],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
