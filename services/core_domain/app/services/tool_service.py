"""Tool CRUD, approval workflow, and marketplace using raw SQL against the tools schema."""

from __future__ import annotations

import json
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class ToolService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_tool(self, user_id: str, data: dict) -> dict:
        try:
            result = await self.session.execute(
                text(
                    "INSERT INTO tools.tools"
                    " (name, description, category, tool_type, source, owner_id,"
                    "  scope, security_level, status, compatible_role_types, endpoint_config)"
                    " VALUES (:name, :desc, :cat, CAST(:ttype AS tools.tool_type),"
                    "  'user'::tools.tool_source, :owner,"
                    "  '{}'::jsonb, 'internal'::tools.tool_security_level,"
                    "  'draft'::tools.tool_status, '{}',"
                    "  CAST(:endpoint_config AS jsonb))"
                    " RETURNING id"
                ),
                {
                    "name": data["name"],
                    "desc": data.get("description", ""),
                    "cat": data.get("category", "general"),
                    "ttype": data.get("tool_type", "api_call"),
                    "owner": user_id,
                    "endpoint_config": json.dumps(data.get("endpoint_config", {})),
                },
            )
            tool_id = str(result.mappings().first()["id"])

            # Create initial version with definition + schemas
            ver_result = await self.session.execute(
                text(
                    "INSERT INTO tools.tool_versions"
                    " (tool_id, version_number, definition, input_schema, output_schema)"
                    " VALUES (:tid, 1, CAST(:def AS jsonb), CAST(:inp AS jsonb), CAST(:out AS jsonb))"
                    " RETURNING id"
                ),
                {
                    "tid": tool_id,
                    "def": json.dumps(data.get("definition", {})),
                    "inp": json.dumps(data.get("input_schema", {})),
                    "out": json.dumps(data.get("output_schema", {})),
                },
            )
            ver_id = str(ver_result.mappings().first()["id"])

            # Link current_version_id
            await self.session.execute(
                text("UPDATE tools.tools SET current_version_id = :vid WHERE id = :tid"),
                {"vid": ver_id, "tid": tool_id},
            )

            await self.session.commit()
            return await self.get_tool(tool_id)
        except Exception:
            await self.session.rollback()
            raise

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_tool(self, tool_id: str) -> dict | None:
        result = await self.session.execute(
            text(
                "SELECT id, name, description, category, tool_type, source, owner_id,"
                " status, endpoint_config, current_version_id, created_at, updated_at"
                " FROM tools.tools WHERE id = :tid"
            ),
            {"tid": tool_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _tool_row_to_dict(row)

    async def list_tools(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        params: dict = {"uid": user_id, "offset": offset, "limit": limit}

        count_r = await self.session.execute(
            text("SELECT COUNT(*) FROM tools.tools WHERE owner_id = :uid"),
            params,
        )
        total = count_r.scalar()

        result = await self.session.execute(
            text(
                "SELECT id, name, description, category, tool_type, source, owner_id,"
                " status, endpoint_config, current_version_id, created_at, updated_at"
                " FROM tools.tools WHERE owner_id = :uid"
                " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )
        tools = [_tool_row_to_dict(r) for r in result.mappings()]
        return tools, total

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    # Allowlisted column names for dynamic UPDATE queries
    _UPDATABLE_TOOL_COLUMNS = frozenset({"name", "description", "category", "endpoint_config"})
    _UPDATABLE_VERSION_COLUMNS = frozenset({"definition", "input_schema", "output_schema"})

    async def update_tool(self, tool_id: str, user_id: str, data: dict) -> dict | None:
        fields = {k: v for k, v in data.items() if v is not None}
        if not fields:
            return await self.get_tool(tool_id)

        # Separate DB column updates from version-related fields
        column_fields = {}
        version_fields = {}
        for k, v in fields.items():
            if k in self._UPDATABLE_VERSION_COLUMNS:
                version_fields[k] = v
            elif k in self._UPDATABLE_TOOL_COLUMNS:
                column_fields[k] = v

        # Handle endpoint_config as jsonb column
        if "endpoint_config" in column_fields:
            column_fields["endpoint_config"] = json.dumps(column_fields["endpoint_config"])

        # Update tool columns
        if column_fields:
            set_parts = []
            params = {"tid": tool_id, "uid": user_id}
            for k, v in column_fields.items():
                if k == "endpoint_config":
                    set_parts.append(f"{k} = CAST(:{k} AS jsonb)")
                else:
                    set_parts.append(f"{k} = :{k}")
                params[k] = v
            set_clause = ", ".join(set_parts)
            await self.session.execute(
                text(
                    f"UPDATE tools.tools SET {set_clause}"
                    f" WHERE id = :tid AND owner_id = :uid"
                ),
                params,
            )

        # Update current version if definition/schema changed
        if version_fields:
            tool = await self.get_tool(tool_id)
            if tool and tool.get("current_version_id"):
                ver_set_parts = []
                ver_params = {"vid": tool["current_version_id"]}
                for k, v in version_fields.items():
                    ver_set_parts.append(f"{k} = CAST(:{k} AS jsonb)")
                    ver_params[k] = json.dumps(v)
                ver_set_clause = ", ".join(ver_set_parts)
                await self.session.execute(
                    text(
                        f"UPDATE tools.tool_versions SET {ver_set_clause}"
                        f" WHERE id = :vid"
                    ),
                    ver_params,
                )

        await self.session.commit()
        return await self.get_tool(tool_id)

    # ------------------------------------------------------------------
    # Approval workflow
    # ------------------------------------------------------------------

    async def submit_for_approval(self, tool_id: str, user_id: str) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE tools.tools"
                " SET status = 'pending_approval'::tools.tool_status"
                " WHERE id = :tid AND owner_id = :uid AND status = 'draft'::tools.tool_status"
            ),
            {"tid": tool_id, "uid": user_id},
        )

        # Get current version to create approval record
        tool = await self.get_tool(tool_id)
        if tool and tool.get("current_version_id"):
            await self.session.execute(
                text(
                    "INSERT INTO tools.tool_approvals"
                    " (tool_id, version_id, submitted_by, status)"
                    " VALUES (:tid, :vid, :uid, 'pending'::tools.approval_status)"
                ),
                {
                    "tid": tool_id,
                    "vid": tool["current_version_id"],
                    "uid": user_id,
                },
            )

        await self.session.commit()
        return await self.get_tool(tool_id)

    async def approve_tool(
        self,
        tool_id: str,
        reviewer_id: str,
        comment: str | None = None,
    ) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE tools.tools"
                " SET status = 'approved'::tools.tool_status"
                " WHERE id = :tid AND status = 'pending_approval'::tools.tool_status"
            ),
            {"tid": tool_id},
        )
        await self.session.execute(
            text(
                "UPDATE tools.tool_approvals"
                " SET status = 'approved'::tools.approval_status,"
                "  reviewer_id = :rid, review_comment = :comment, reviewed_at = NOW()"
                " WHERE tool_id = :tid AND status = 'pending'::tools.approval_status"
            ),
            {
                "tid": tool_id,
                "rid": reviewer_id,
                "comment": comment or "",
            },
        )
        await self.session.commit()
        return await self.get_tool(tool_id)

    async def reject_tool(
        self,
        tool_id: str,
        reviewer_id: str,
        comment: str | None = None,
    ) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE tools.tools"
                " SET status = 'draft'::tools.tool_status"
                " WHERE id = :tid AND status = 'pending_approval'::tools.tool_status"
            ),
            {"tid": tool_id},
        )
        await self.session.execute(
            text(
                "UPDATE tools.tool_approvals"
                " SET status = 'rejected'::tools.approval_status,"
                "  reviewer_id = :rid, review_comment = :comment, reviewed_at = NOW()"
                " WHERE tool_id = :tid AND status = 'pending'::tools.approval_status"
            ),
            {"tid": tool_id, "rid": reviewer_id, "comment": comment or ""},
        )
        await self.session.commit()
        return await self.get_tool(tool_id)

    # ------------------------------------------------------------------
    # Marketplace
    # ------------------------------------------------------------------

    async def search_marketplace(
        self,
        department: str | None = None,
        category: str | None = None,
        role_type: str | None = None,
        source: str | None = None,
        query: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        """Search the tool marketplace.

        Sources tools from TWO places:
        1. tools.tools table (user-created tools with approval workflow)
        2. governance.authorized_resources (catalog-imported tools from registries)

        When a department is provided, scopes to department-enabled selections.
        """
        params: dict = {"offset": offset, "limit": limit}

        # ── Source 1: tools.tools table (user-created) ──
        tt_where = ["t.status IN ('approved', 'published')"]
        tt_join = ""
        if department:
            # Check if department has curated tool selections
            dept_check = await self.session.execute(
                text(
                    "SELECT COUNT(*) FROM governance.department_resource_selections"
                    " WHERE resource_type = 'tool' AND department = :dept"
                ),
                {"dept": department},
            )
            if (dept_check.scalar() or 0) > 0:
                tt_join = (
                    " JOIN governance.department_resource_selections drs"
                    " ON drs.resource_type = 'tool'"
                    " AND drs.resource_id = t.id::text"
                    " AND drs.department = :dept"
                )
                params["dept"] = department

        if category:
            tt_where.append("t.category = :cat")
            params["cat"] = category
        if query:
            tt_where.append("(t.name ILIKE :query OR t.description ILIKE :query)")
            params["query"] = f"%{query}%"

        tt_where_str = " AND ".join(tt_where)

        # ── Source 2: governance.authorized_resources (catalog-imported) ──
        ar_where = ["ar.resource_type = 'tool'", "ar.status = 'active'"]
        ar_join = ""
        if department and "dept" in params:
            ar_join = (
                " JOIN governance.department_resource_selections drs2"
                " ON drs2.resource_type = 'tool'"
                " AND drs2.resource_id = ar.resource_id"
                " AND drs2.department = :dept"
            )
        if category:
            ar_where.append("ar.category = :cat")
        if query:
            ar_where.append("(ar.resource_name ILIKE :query OR ar.description ILIKE :query)")

        ar_where_str = " AND ".join(ar_where)

        # ── UNION query ──
        # Map governance.authorized_resources.status ('active'|'suspended')
        # to tools.tool_status vocabulary ('published'|'delisted') so clients
        # see a single consistent status field across both sources.
        union_sql = (
            f"SELECT t.id::text AS id, t.name, t.description, t.category,"
            f"       t.tool_type::text, t.source::text, t.owner_id::text,"
            f"       t.status::text, t.endpoint_config, t.created_at"
            f" FROM tools.tools t{tt_join}"
            f" WHERE {tt_where_str}"
            f" UNION ALL"
            f" SELECT ar.resource_id AS id, ar.resource_name AS name,"
            f"        COALESCE(ar.description, '') AS description,"
            f"        COALESCE(ar.category, 'general') AS category,"
            f"        'api_call' AS tool_type, 'organization' AS source,"
            f"        ar.authorized_by::text AS owner_id,"
            f"        CASE ar.status WHEN 'active' THEN 'published'"
            f"                       WHEN 'suspended' THEN 'delisted'"
            f"                       ELSE ar.status END AS status,"
            f"        COALESCE(ar.source_metadata -> 'endpoint_config', ar.source_metadata)"
            f"          AS endpoint_config,"
            f"        ar.created_at"
            f" FROM governance.authorized_resources ar{ar_join}"
            f" WHERE {ar_where_str}"
        )

        # Count
        count_r = await self.session.execute(
            text(f"SELECT COUNT(*) FROM ({union_sql}) AS combined"),
            params,
        )
        total = count_r.scalar() or 0

        # Fetch page
        result = await self.session.execute(
            text(
                f"SELECT * FROM ({union_sql}) AS combined"
                f" ORDER BY name OFFSET :offset LIMIT :limit"
            ),
            params,
        )

        tools = []
        for r in result.mappings():
            endpoint_cfg = r.get("endpoint_config")
            if isinstance(endpoint_cfg, str):
                try:
                    endpoint_cfg = json.loads(endpoint_cfg)
                except (json.JSONDecodeError, TypeError):
                    logger.warning("Failed to decode endpoint_config for tool %s", r["id"])
                    endpoint_cfg = None
            tools.append({
                "id": str(r["id"]),
                "name": r["name"],
                "description": r["description"] or "",
                "category": r["category"] or "",
                "tool_type": r.get("tool_type", "api_call"),
                "source": r.get("source", "organization"),
                "owner_id": str(r["owner_id"]) if r.get("owner_id") else None,
                "status": r.get("status", "active"),
                "endpoint_config": endpoint_cfg,
                "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
            })
        return tools, total


def _tool_row_to_dict(row) -> dict:
    endpoint_cfg = row.get("endpoint_config") if hasattr(row, "get") else row["endpoint_config"] if "endpoint_config" in row else None
    if isinstance(endpoint_cfg, str):
        try:
            endpoint_cfg = json.loads(endpoint_cfg)
        except (json.JSONDecodeError, TypeError):
            logger.warning("Failed to decode endpoint_config in row dict")
            endpoint_cfg = None
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "description": row["description"] or "",
        "category": row["category"] or "",
        "tool_type": str(row["tool_type"]) if row["tool_type"] else "api_call",
        "source": str(row["source"]) if row["source"] else "user",
        "owner_id": str(row["owner_id"]),
        "status": str(row["status"]) if row["status"] else "draft",
        "endpoint_config": endpoint_cfg,
        "current_version_id": str(row["current_version_id"]) if row["current_version_id"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
