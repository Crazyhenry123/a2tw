"""Workspace CRUD and MOB assignment using raw SQL against the workspaces schema."""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class WorkspaceService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_workspace(self, user_id: str, data: dict) -> dict:
        # Pin workspace.department to the owner's current department so later
        # user transfers don't change the workspace's tool surface.
        try:
            result = await self.session.execute(
                text(
                    "INSERT INTO workspaces.workspaces"
                    " (user_id, name, description, business_scenario, status, department)"
                    " VALUES (:uid, :name, :desc, :scenario,"
                    "  'active'::workspaces.workspace_status,"
                    "  (SELECT department FROM identity.users WHERE id = :uid))"
                    " RETURNING id"
                ),
                {
                    "uid": user_id,
                    "name": data["name"],
                    "desc": data.get("description", ""),
                    "scenario": data.get("business_scenario", ""),
                },
            )
            ws_id = str(result.mappings().first()["id"])
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
        return await self.get_workspace(ws_id)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_workspace(
        self,
        ws_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict | None:
        q = (
            "SELECT id, user_id, name, description, business_scenario,"
            " status, created_at, updated_at"
            " FROM workspaces.workspaces WHERE id = :wid"
        )
        params: dict = {"wid": ws_id}

        if user_id is not None and role_level is not None and role_level > 1:
            q += " AND user_id = :uid"
            params["uid"] = user_id

        result = await self.session.execute(text(q), params)
        row = result.mappings().first()
        if not row:
            return None

        mobs_r = await self.session.execute(
            text(
                "SELECT mob_id FROM workspaces.workspace_mobs"
                " WHERE workspace_id = :wid ORDER BY added_at"
            ),
            {"wid": ws_id},
        )
        mob_ids = [str(m["mob_id"]) for m in mobs_r.mappings()]

        creds_r = await self.session.execute(
            text(
                "SELECT resource_name, resource_type FROM workspaces.workspace_credentials"
                " WHERE workspace_id = :wid ORDER BY added_at"
            ),
            {"wid": ws_id},
        )
        credential_names = [r["resource_name"] for r in creds_r.mappings()]

        kb_r = await self.session.execute(
            text(
                "SELECT knowledge_base_id FROM workspaces.workspace_knowledge_bases"
                " WHERE workspace_id = :wid ORDER BY created_at"
            ),
            {"wid": ws_id},
        )
        knowledge_base_ids = [str(r["knowledge_base_id"]) for r in kb_r.mappings()]

        ds_r = await self.session.execute(
            text(
                "SELECT data_source_id FROM data_sources.workspace_data_sources"
                " WHERE workspace_id = :wid ORDER BY created_at"
            ),
            {"wid": ws_id},
        )
        data_source_ids = [str(r["data_source_id"]) for r in ds_r.mappings()]

        return _ws_row_to_dict(row, mob_ids, credential_names, knowledge_base_ids, data_source_ids)

    async def list_workspaces(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        params: dict = {"uid": user_id, "offset": offset, "limit": limit}

        count_r = await self.session.execute(
            text("SELECT COUNT(*) FROM workspaces.workspaces WHERE user_id = :uid"),
            params,
        )
        total = count_r.scalar()

        result = await self.session.execute(
            text(
                "SELECT id, user_id, name, description, business_scenario,"
                " status, created_at, updated_at"
                " FROM workspaces.workspaces WHERE user_id = :uid"
                " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )

        items = []
        for row in result.mappings():
            wid = str(row["id"])
            mobs_r = await self.session.execute(
                text(
                    "SELECT mob_id FROM workspaces.workspace_mobs"
                    " WHERE workspace_id = :wid ORDER BY added_at"
                ),
                {"wid": wid},
            )
            mob_ids = [str(m["mob_id"]) for m in mobs_r.mappings()]
            creds_r = await self.session.execute(
                text(
                    "SELECT resource_name FROM workspaces.workspace_credentials"
                    " WHERE workspace_id = :wid ORDER BY added_at"
                ),
                {"wid": wid},
            )
            credential_names = [r["resource_name"] for r in creds_r.mappings()]
            kb_r = await self.session.execute(
                text("SELECT knowledge_base_id FROM workspaces.workspace_knowledge_bases WHERE workspace_id = :wid"),
                {"wid": wid},
            )
            knowledge_base_ids = [str(r["knowledge_base_id"]) for r in kb_r.mappings()]
            ds_r = await self.session.execute(
                text("SELECT data_source_id FROM data_sources.workspace_data_sources WHERE workspace_id = :wid"),
                {"wid": wid},
            )
            data_source_ids = [str(r["data_source_id"]) for r in ds_r.mappings()]
            items.append(_ws_row_to_dict(row, mob_ids, credential_names, knowledge_base_ids, data_source_ids))
        return items, total

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def update_workspace(self, ws_id: str, user_id: str, data: dict) -> dict | None:
        fields = {k: v for k, v in data.items() if v is not None}
        if not fields:
            return await self.get_workspace(ws_id)

        set_parts = []
        params = {"wid": ws_id, "uid": user_id}
        for k, v in fields.items():
            if k == "status":
                set_parts.append(f"status = CAST(:{k} AS workspaces.workspace_status)")
            else:
                set_parts.append(f"{k} = :{k}")
            params[k] = v

        set_clause = ", ".join(set_parts)
        await self.session.execute(
            text(
                f"UPDATE workspaces.workspaces SET {set_clause}, updated_at = NOW()"
                f" WHERE id = :wid AND user_id = :uid"
            ),
            params,
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    async def delete_workspace(self, ws_id: str, user_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM workspaces.workspaces WHERE id = :wid AND user_id = :uid"
                " RETURNING id"
            ),
            {"wid": ws_id, "uid": user_id},
        )
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # MOB assignment
    # ------------------------------------------------------------------

    async def assign_mob(
        self,
        ws_id: str,
        mob_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        # Verify workspace ownership before assigning MOB
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="workspaces.workspaces",
                id_column="id",
                resource_id=ws_id,
                user_id=user_id,
                role_level=role_level,
            )

        await self.session.execute(
            text(
                "INSERT INTO workspaces.workspace_mobs (workspace_id, mob_id)"
                " VALUES (:wid, :mid) ON CONFLICT DO NOTHING"
            ),
            {"wid": ws_id, "mid": mob_id},
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)

    # ------------------------------------------------------------------
    # Credential/resource assignment
    # ------------------------------------------------------------------

    async def assign_credential(
        self,
        ws_id: str,
        resource_name: str,
        resource_type: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="workspaces.workspaces",
                id_column="id",
                resource_id=ws_id,
                user_id=user_id,
                role_level=role_level,
            )

        await self.session.execute(
            text(
                "INSERT INTO workspaces.workspace_credentials (workspace_id, resource_name, resource_type)"
                " VALUES (:wid, :rname, :rtype) ON CONFLICT DO NOTHING"
            ),
            {"wid": ws_id, "rname": resource_name, "rtype": resource_type},
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)

    async def remove_credential(
        self,
        ws_id: str,
        resource_name: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="workspaces.workspaces",
                id_column="id",
                resource_id=ws_id,
                user_id=user_id,
                role_level=role_level,
            )

        await self.session.execute(
            text(
                "DELETE FROM workspaces.workspace_credentials"
                " WHERE workspace_id = :wid AND resource_name = :rname"
            ),
            {"wid": ws_id, "rname": resource_name},
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)

    async def remove_mob(
        self,
        ws_id: str,
        mob_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        # Verify workspace ownership before removing MOB
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="workspaces.workspaces",
                id_column="id",
                resource_id=ws_id,
                user_id=user_id,
                role_level=role_level,
            )

        await self.session.execute(
            text(
                "DELETE FROM workspaces.workspace_mobs"
                " WHERE workspace_id = :wid AND mob_id = :mid"
            ),
            {"wid": ws_id, "mid": mob_id},
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)

    # ------------------------------------------------------------------
    # Knowledge Bases
    # ------------------------------------------------------------------

    async def assign_knowledge_base(
        self,
        ws_id: str,
        kb_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership
            await verify_ownership(self.session, table="workspaces.workspaces", id_column="id", resource_id=ws_id, user_id=user_id, role_level=role_level)

        await self.session.execute(
            text(
                "INSERT INTO workspaces.workspace_knowledge_bases (workspace_id, knowledge_base_id)"
                " VALUES (:wid, :kid) ON CONFLICT DO NOTHING"
            ),
            {"wid": ws_id, "kid": kb_id},
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)

    async def remove_knowledge_base(
        self,
        ws_id: str,
        kb_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict:
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership
            await verify_ownership(self.session, table="workspaces.workspaces", id_column="id", resource_id=ws_id, user_id=user_id, role_level=role_level)

        await self.session.execute(
            text(
                "DELETE FROM workspaces.workspace_knowledge_bases"
                " WHERE workspace_id = :wid AND knowledge_base_id = :kid"
            ),
            {"wid": ws_id, "kid": kb_id},
        )
        await self.session.commit()
        return await self.get_workspace(ws_id)


def _ws_row_to_dict(
    row,
    mob_ids: list[str] | None = None,
    credential_names: list[str] | None = None,
    knowledge_base_ids: list[str] | None = None,
    data_source_ids: list[str] | None = None,
) -> dict:
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "name": row["name"],
        "description": row["description"] or "",
        "business_scenario": row["business_scenario"] or "",
        "status": str(row["status"]) if row["status"] else "active",
        "mob_ids": mob_ids or [],
        "credential_names": credential_names or [],
        "knowledge_base_ids": knowledge_base_ids or [],
        "data_source_ids": data_source_ids or [],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
