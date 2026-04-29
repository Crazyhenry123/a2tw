"""Skill CRUD, approval workflow, and marketplace using raw SQL against the skills schema."""

from __future__ import annotations

import json
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class SkillService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_skill(self, user_id: str, data: dict) -> dict:
        try:
            result = await self.session.execute(
                text(
                    "INSERT INTO skills.skills"
                    " (name, description, category, skill_type, source, owner_id,"
                    "  scope, security_level, status, compatible_role_types)"
                    " VALUES (:name, :desc, :cat, CAST(:stype AS skills.skill_type),"
                    "  'user'::skills.skill_source, :owner,"
                    "  '{}'::jsonb, 'internal'::skills.skill_security_level,"
                    "  'draft'::skills.skill_status, '{}')"
                    " RETURNING id"
                ),
                {
                    "name": data["name"],
                    "desc": data.get("description", ""),
                    "cat": data.get("category", "general"),
                    "stype": data.get("skill_type", "tool_invocation"),
                    "owner": user_id,
                },
            )
            skill_id = str(result.mappings().first()["id"])

            # Create initial version with definition + schemas
            ver_result = await self.session.execute(
                text(
                    "INSERT INTO skills.skill_versions"
                    " (skill_id, version_number, definition, input_schema, output_schema)"
                    " VALUES (:sid, 1, CAST(:def AS jsonb), CAST(:inp AS jsonb), CAST(:out AS jsonb))"
                    " RETURNING id"
                ),
                {
                    "sid": skill_id,
                    "def": json.dumps(data.get("definition", {})),
                    "inp": json.dumps(data.get("input_schema", {})),
                    "out": json.dumps(data.get("output_schema", {})),
                },
            )
            ver_id = str(ver_result.mappings().first()["id"])

            # Link current_version_id
            await self.session.execute(
                text("UPDATE skills.skills SET current_version_id = :vid WHERE id = :sid"),
                {"vid": ver_id, "sid": skill_id},
            )

            await self.session.commit()
            return await self.get_skill(skill_id)
        except Exception:
            await self.session.rollback()
            raise

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_skill(self, skill_id: str) -> dict | None:
        result = await self.session.execute(
            text(
                "SELECT id, name, description, category, skill_type, source, owner_id,"
                " status, current_version_id, created_at, updated_at"
                " FROM skills.skills WHERE id = :sid"
            ),
            {"sid": skill_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _skill_row_to_dict(row)

    async def get_current_definition(self, skill_id: str) -> dict | None:
        """Return the current version's ``definition`` JSONB, parsed.

        Used by the approval gate (Phase 6) to re-validate SKILL.md
        frontmatter before the skill goes ``approved``. Returns None
        when the skill has no current version.
        """
        result = await self.session.execute(
            text(
                "SELECT sv.definition"
                " FROM skills.skills s"
                " JOIN skills.skill_versions sv ON sv.id = s.current_version_id"
                " WHERE s.id = :sid"
            ),
            {"sid": skill_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        defn = row["definition"]
        if isinstance(defn, str):
            try:
                defn = json.loads(defn)
            except (json.JSONDecodeError, TypeError):
                return None
        return defn if isinstance(defn, dict) else None

    async def list_skills(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        params: dict = {"uid": user_id, "offset": offset, "limit": limit}

        count_r = await self.session.execute(
            text("SELECT COUNT(*) FROM skills.skills WHERE owner_id = :uid"),
            params,
        )
        total = count_r.scalar()

        result = await self.session.execute(
            text(
                "SELECT id, name, description, category, skill_type, source, owner_id,"
                " status, current_version_id, created_at, updated_at"
                " FROM skills.skills WHERE owner_id = :uid"
                " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )
        skills = [_skill_row_to_dict(r) for r in result.mappings()]
        return skills, total

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    # Allowlisted column names for dynamic UPDATE queries
    _UPDATABLE_SKILL_COLUMNS = frozenset({"name", "description", "category"})
    _UPDATABLE_VERSION_COLUMNS = frozenset({"definition", "input_schema", "output_schema"})

    async def update_skill(self, skill_id: str, user_id: str, data: dict) -> dict | None:
        fields = {k: v for k, v in data.items() if v is not None}
        if not fields:
            return await self.get_skill(skill_id)

        # Separate DB column updates from version-related fields
        column_fields = {}
        version_fields = {}
        for k, v in fields.items():
            if k in self._UPDATABLE_VERSION_COLUMNS:
                version_fields[k] = v
            elif k in self._UPDATABLE_SKILL_COLUMNS:
                column_fields[k] = v

        # Update skill columns
        if column_fields:
            set_parts = []
            params = {"sid": skill_id, "uid": user_id}
            for k, v in column_fields.items():
                set_parts.append(f"{k} = :{k}")
                params[k] = v
            set_clause = ", ".join(set_parts)
            await self.session.execute(
                text(
                    f"UPDATE skills.skills SET {set_clause}"
                    f" WHERE id = :sid AND owner_id = :uid"
                ),
                params,
            )

        # Update current version if definition/schema changed
        if version_fields:
            skill = await self.get_skill(skill_id)
            if skill and skill.get("current_version_id"):
                ver_set_parts = []
                ver_params = {"vid": skill["current_version_id"]}
                for k, v in version_fields.items():
                    ver_set_parts.append(f"{k} = CAST(:{k} AS jsonb)")
                    ver_params[k] = json.dumps(v)
                ver_set_clause = ", ".join(ver_set_parts)
                await self.session.execute(
                    text(
                        f"UPDATE skills.skill_versions SET {ver_set_clause}"
                        f" WHERE id = :vid"
                    ),
                    ver_params,
                )

        await self.session.commit()
        return await self.get_skill(skill_id)

    # ------------------------------------------------------------------
    # Approval workflow
    # ------------------------------------------------------------------

    async def submit_for_approval(self, skill_id: str, user_id: str) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE skills.skills"
                " SET status = 'pending_approval'::skills.skill_status"
                " WHERE id = :sid AND owner_id = :uid AND status = 'draft'::skills.skill_status"
            ),
            {"sid": skill_id, "uid": user_id},
        )

        # Get current version to create approval record
        skill = await self.get_skill(skill_id)
        if skill and skill.get("current_version_id"):
            await self.session.execute(
                text(
                    "INSERT INTO skills.skill_approvals"
                    " (skill_id, version_id, submitted_by, status)"
                    " VALUES (:sid, :vid, :uid, 'pending'::skills.approval_status)"
                ),
                {
                    "sid": skill_id,
                    "vid": skill["current_version_id"],
                    "uid": user_id,
                },
            )

        await self.session.commit()
        return await self.get_skill(skill_id)

    async def approve_skill(
        self,
        skill_id: str,
        reviewer_id: str,
        comment: str | None = None,
    ) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE skills.skills"
                " SET status = 'approved'::skills.skill_status"
                " WHERE id = :sid AND status = 'pending_approval'::skills.skill_status"
            ),
            {"sid": skill_id},
        )
        await self.session.execute(
            text(
                "UPDATE skills.skill_approvals"
                " SET status = 'approved'::skills.approval_status,"
                "  reviewer_id = :rid, review_comment = :comment, reviewed_at = NOW()"
                " WHERE skill_id = :sid AND status = 'pending'::skills.approval_status"
            ),
            {
                "sid": skill_id,
                "rid": reviewer_id,
                "comment": comment or "",
            },
        )
        await self.session.commit()
        return await self.get_skill(skill_id)

    async def reject_skill(
        self,
        skill_id: str,
        reviewer_id: str,
        comment: str | None = None,
    ) -> dict | None:
        await self.session.execute(
            text(
                "UPDATE skills.skills"
                " SET status = 'draft'::skills.skill_status"
                " WHERE id = :sid AND status = 'pending_approval'::skills.skill_status"
            ),
            {"sid": skill_id},
        )
        await self.session.execute(
            text(
                "UPDATE skills.skill_approvals"
                " SET status = 'rejected'::skills.approval_status,"
                "  reviewer_id = :rid, review_comment = :comment, reviewed_at = NOW()"
                " WHERE skill_id = :sid AND status = 'pending'::skills.approval_status"
            ),
            {"sid": skill_id, "rid": reviewer_id, "comment": comment or ""},
        )
        await self.session.commit()
        return await self.get_skill(skill_id)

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
        """Search the skill marketplace.

        Sources skills from TWO places:
        1. skills.skills table (user-created skills with approval workflow)
        2. governance.authorized_resources (catalog-imported skills from registries)

        When a department is provided, scopes to department-enabled selections.
        """
        params: dict = {"offset": offset, "limit": limit}

        # ── Source 1: skills.skills table (user-created) ──
        ss_where = ["s.status IN ('approved', 'published')"]
        ss_join = ""
        if department:
            # Check if department has curated skill selections
            dept_check = await self.session.execute(
                text(
                    "SELECT COUNT(*) FROM governance.department_resource_selections"
                    " WHERE resource_type = 'skill' AND department = :dept"
                ),
                {"dept": department},
            )
            if (dept_check.scalar() or 0) > 0:
                ss_join = (
                    " JOIN governance.department_resource_selections drs"
                    " ON drs.resource_type = 'skill'"
                    " AND drs.resource_id = s.id::text"
                    " AND drs.department = :dept"
                )
                params["dept"] = department

        if category:
            ss_where.append("s.category = :cat")
            params["cat"] = category
        if query:
            ss_where.append("(s.name ILIKE :query OR s.description ILIKE :query)")
            params["query"] = f"%{query}%"

        ss_where_str = " AND ".join(ss_where)

        # ── Source 2: governance.authorized_resources (catalog-imported) ──
        ar_where = ["ar.resource_type = 'skill'", "ar.status = 'active'"]
        ar_join = ""
        if department and "dept" in params:
            ar_join = (
                " JOIN governance.department_resource_selections drs2"
                " ON drs2.resource_type = 'skill'"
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
        # to skills.skill_status vocabulary ('published'|'delisted') so clients
        # see a single consistent status field across both sources.
        union_sql = (
            f"SELECT s.id::text AS id, s.name, s.description, s.category,"
            f"       s.skill_type::text, s.source::text, s.owner_id::text,"
            f"       s.status::text, s.created_at"
            f" FROM skills.skills s{ss_join}"
            f" WHERE {ss_where_str}"
            f" UNION ALL"
            f" SELECT ar.resource_id AS id, ar.resource_name AS name,"
            f"        COALESCE(ar.description, '') AS description,"
            f"        COALESCE(ar.category, 'general') AS category,"
            f"        'tool_invocation' AS skill_type, 'organization' AS source,"
            f"        ar.authorized_by::text AS owner_id,"
            f"        CASE ar.status WHEN 'active' THEN 'published'"
            f"                       WHEN 'suspended' THEN 'delisted'"
            f"                       ELSE ar.status END AS status,"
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

        skills = []
        for r in result.mappings():
            skills.append({
                "id": str(r["id"]),
                "name": r["name"],
                "description": r["description"] or "",
                "category": r["category"] or "",
                "skill_type": r.get("skill_type", "tool_invocation"),
                "source": r.get("source", "organization"),
                "owner_id": str(r["owner_id"]) if r.get("owner_id") else None,
                "status": r.get("status", "active"),
                "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
            })
        return skills, total


def _skill_row_to_dict(row) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "description": row["description"] or "",
        "category": row["category"] or "",
        "skill_type": str(row["skill_type"]) if row["skill_type"] else "tool_invocation",
        "source": str(row["source"]) if row["source"] else "user",
        "owner_id": str(row["owner_id"]),
        "status": str(row["status"]) if row["status"] else "draft",
        "current_version_id": str(row["current_version_id"]) if row["current_version_id"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
