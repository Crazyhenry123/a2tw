"""Skill resolution with dept-admin authorization enforcement.

Extracts the skill-resolution pipeline from PackageBuilder so the
authorization join (skills ⋈ skill_approvals ⋈ department_skill_selections)
is a single testable unit. Replaces the pre-Phase-1 "silent stub" behavior:
any unauthorized skill reference now raises a structured error.

Callers pick strict vs. tolerant at the call site:
  - build context  → strict=True  (raises PackageBuildError on any failure)
  - scan context   → strict=False (returns errors alongside resolved skills)

Skill reference shape
---------------------
Phase 0 P.3 confirmed production proposals carry slug references
(e.g. "pdf", "pptx") because the skills.skills catalog was empty.
Decision logged in docs/decisions/2026-04-25-phase0-preflight.md:
proposal authors normalize to UUIDs at drafting time (Option C).
This resolver therefore accepts UUIDs only — slugs produce a
``not_uuid`` error with a hint asking the author persona to
re-resolve against the authorized catalog.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def _builtin_skill_body(slug: str, description: str) -> str:
    """Render a prescriptive SKILL.md body for a catalog-only skill.

    Catalog entries don't carry a full prompt template (DB description
    is capped at ~200 chars and source_metadata is usually empty), so
    the generated agent otherwise has no guidance on *how* to invoke
    the skill. This helper synthesizes a minimal but actionable body:
    tool name (deterministic from the slug), when-to-use description,
    and an invocation example.

    Platform admins can override by setting
    ``source_metadata.prompt_template`` on the catalog row.
    """
    ident = re.sub(r"[^0-9A-Za-z_]", "_", slug)
    tool_name = f"use_{ident}"
    return (
        f"{description}\n\n"
        "## When to use\n\n"
        f"Invoke `{tool_name}` whenever the user's request involves "
        f"`{slug}` files or the capability described above. If the "
        "request doesn't involve this skill, don't invoke it.\n\n"
        "## Invocation\n\n"
        f"```\n{tool_name}(task=\"<plain-English description of what "
        "the user wants>\", input_refs=[...], output_ref=...)\n```\n\n"
        "The runtime SDK dispatches this tool to the platform's built-in "
        f"implementation for `{slug}`. The built-in handles format "
        "parsing, safe file I/O, and returns structured results the "
        "agent can chain into downstream steps.\n\n"
        "## Notes\n\n"
        f"- This skill was authorized by the department admin from the "
        "global catalog.\n"
        "- Inputs must reference files already in the agent's working "
        "set (e.g. from a prior tool call or upload).\n"
        "- Prefer a single invocation per logical task; the runtime "
        "handles internal batching for multi-file operations."
    )


class SkillFailureReason(str, Enum):
    """Why a skill reference could not be resolved + authorized."""

    NOT_UUID = "not_uuid"                    # ref is a slug, not a UUID
    NOT_FOUND = "not_found"                  # UUID has no row in skills.skills
    NOT_APPROVED = "not_approved"            # current version lacks approved approval
    NOT_LIVE_IN_DEPT = "not_live_in_dept"   # no live dept_skill_selection for workspace dept
    DEPT_UNKNOWN = "dept_unknown"            # workspace has no resolvable owning department
    INCOMPLETE_DEFINITION = "incomplete_definition"  # authorized but prompt_template is empty


SkillKind = Literal["md", "lambda", "mcp"]


@dataclass(frozen=True)
class SkillAuthorizationError:
    """A structured resolution failure carried back to the caller.

    The proposal repair persona keys on ``reason`` to pick its next
    action (e.g. swap_skill for NOT_LIVE_IN_DEPT; escalate_to_admin
    for NOT_APPROVED). Humans see ``hint`` in the PackageReviewPage.
    """

    skill_ref: str
    reason: SkillFailureReason
    hint: str
    agent_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_ref": self.skill_ref,
            "reason": self.reason.value,
            "hint": self.hint,
            "agent_name": self.agent_name,
        }


@dataclass(frozen=True)
class CompanionFile:
    """A file accompanying a SKILL.md (scripts/*, references/*)."""

    path: str                   # relative to the skill's artifact dir
    content: bytes
    content_type: str


@dataclass(frozen=True)
class ResolvedSkill:
    """Everything the template pack needs to render one skill.

    One shape for all three skill kinds; renderers inspect ``kind``
    to decide whether to inline SKILL.md or reference a gateway target.
    """

    id: str
    name: str
    version: int | None
    status: str
    kind: SkillKind

    # md kind: the SKILL.md body and any companion files
    skill_md: str | None = None
    companion_files: tuple[CompanionFile, ...] = field(default_factory=tuple)

    # network kinds (lambda / mcp): gateway-target pointer
    gateway_target_name: str | None = None
    gateway_target_kind: Literal["skill", "lambda", "mcp"] | None = None

    # optional code artifact (lambda-backed skills)
    code_artifact_s3_key: str | None = None


class PackageBuildError(Exception):
    """Raised in strict mode when a build fails authorization OR
    static validation.

    Callers (routers) convert this to HTTP 422. Two error kinds are
    carried separately so the UI can group them under different cards:
      - ``errors`` — skill authorization failures (Phase 1)
      - ``validation_errors`` — per-file static-check failures (Phase 4)
    """

    def __init__(
        self,
        errors: list[SkillAuthorizationError] | None = None,
        validation_errors: list | None = None,
    ):
        self.errors = errors or []
        self.validation_errors = validation_errors or []
        parts: list[str] = []
        if self.errors:
            parts.append(
                f"{len(self.errors)} skill(s) failed authorization: "
                + ", ".join(
                    f"{e.skill_ref}({e.reason.value})" for e in self.errors
                )
            )
        if self.validation_errors:
            parts.append(
                f"{len(self.validation_errors)} file(s) failed validation"
            )
        super().__init__("; ".join(parts) or "Package build failed")


@dataclass
class SkillResolutionResult:
    """Output of ``SkillResolver.resolve()``."""

    resolved: list[ResolvedSkill]
    errors: list[SkillAuthorizationError]

    @property
    def ok(self) -> bool:
        return not self.errors


class SkillResolver:
    """Resolve + authorize skill references for a proposal."""

    def __init__(self, session: AsyncSession):
        self._session = session

    async def resolve(
        self,
        *,
        skill_refs_by_agent: list[tuple[str, list[str]]],
        workspace_id: str,
    ) -> SkillResolutionResult:
        """Resolve every skill reference, joining authorization tables.

        Parameters
        ----------
        skill_refs_by_agent
            List of ``(agent_name, [skill_ref, ...])`` so errors can be
            blamed on a specific agent in the proposal. Agents with no
            skills produce no rows.
        workspace_id
            Used to resolve the owning department — the authorization
            gate keys department-skill-selection on the workspace's dept.
        """
        first_agent: dict[str, str] = {}
        refs_in_order: list[str] = []
        for agent_name, refs in skill_refs_by_agent:
            for r in refs or ():
                if r and r not in first_agent:
                    first_agent[r] = agent_name
                    refs_in_order.append(r)

        if not refs_in_order:
            return SkillResolutionResult(resolved=[], errors=[])

        department = await self._resolve_department(workspace_id)
        if department is None:
            errors = [
                SkillAuthorizationError(
                    skill_ref=r,
                    reason=SkillFailureReason.DEPT_UNKNOWN,
                    hint=(
                        f"Cannot authorize skills for workspace {workspace_id!r} "
                        "because it has no resolvable owning department. "
                        "Check workspaces.workspaces → identity.users.department."
                    ),
                    agent_name=first_agent[r],
                )
                for r in refs_in_order
            ]
            return SkillResolutionResult(resolved=[], errors=errors)

        uuid_refs: list[str] = []
        slug_refs: list[str] = []
        for r in refs_in_order:
            (uuid_refs if _UUID_RE.match(r) else slug_refs).append(r)

        errors: list[SkillAuthorizationError] = []
        resolved: list[ResolvedSkill] = []

        # Slug refs resolve through the global catalog:
        #   governance.authorized_resources (resource_type='skill',
        #     resource_id='pdf'|'docx'|...)  ⋈
        #   governance.department_resource_selections (department=...)
        # The dept admin's "Department Resources" panel writes to the
        # selections table with slug string ids (not UUIDs), so slug refs
        # in a proposal are a legitimate authorization shape, not a bug.
        # Only slugs that aren't catalog-authorized for this department
        # become NOT_UUID errors (legacy name kept for repair-persona
        # backward-compat; hint explains the actual cause).
        if slug_refs:
            catalog_rows = await self._fetch_catalog_authorization(
                slug_refs, department,
            )
            catalog_by_slug = {r["resource_id"]: r for r in catalog_rows}
            for ref in slug_refs:
                row = catalog_by_slug.get(ref)
                if row is None or not row["selected_in_dept"]:
                    errors.append(
                        SkillAuthorizationError(
                            skill_ref=ref,
                            reason=SkillFailureReason.NOT_UUID,
                            hint=(
                                f"Skill reference {ref!r} is not authorized "
                                f"for department {department!r}. Either (a) "
                                "a dept admin must enable it from the global "
                                "catalog via the Department Resources panel, "
                                "or (b) swap the ref in the proposal for a "
                                "skill that is already enabled."
                            ),
                            agent_name=first_agent[ref],
                        )
                    )
                    continue
                resolved.append(self._catalog_row_to_resolved_skill(row))

        if uuid_refs:
            rows = await self._fetch_authorization_rows(uuid_refs, department)
            rows_by_id = {str(r["id"]): r for r in rows}
            for ref in uuid_refs:
                row = rows_by_id.get(ref)
                if row is None:
                    errors.append(
                        SkillAuthorizationError(
                            skill_ref=ref,
                            reason=SkillFailureReason.NOT_FOUND,
                            hint=(
                                f"No row in skills.skills for id {ref!r}. "
                                "The skill may have been deleted, or this "
                                "UUID was never valid."
                            ),
                            agent_name=first_agent[ref],
                        )
                    )
                    continue

                if not row["approved"]:
                    errors.append(
                        SkillAuthorizationError(
                            skill_ref=ref,
                            reason=SkillFailureReason.NOT_APPROVED,
                            hint=(
                                f"Skill {row['name']!r} (version "
                                f"{row['version_number']}) has no approved "
                                "record in skills.skill_approvals. Ask the "
                                "skill owner to submit it for approval."
                            ),
                            agent_name=first_agent[ref],
                        )
                    )
                    continue

                if not row["selected_in_dept"]:
                    errors.append(
                        SkillAuthorizationError(
                            skill_ref=ref,
                            reason=SkillFailureReason.NOT_LIVE_IN_DEPT,
                            hint=(
                                f"Skill {row['name']!r} is approved but not "
                                f"selected live for department {department!r}. "
                                "The dept admin must add it via the Tool "
                                "Studio dept-workstation."
                            ),
                            agent_name=first_agent[ref],
                        )
                    )
                    continue

                rs = self._build_resolved_skill(row)
                # Authorization passed but the definition is unusable —
                # an md skill with an empty prompt_template has nothing
                # for the agent to load. The repair persona can't fix
                # this (it's a Tool Studio authoring gap); escalate to
                # the admin persona via the structured error.
                if rs.kind == "md" and not (rs.skill_md or "").strip():
                    errors.append(
                        SkillAuthorizationError(
                            skill_ref=ref,
                            reason=SkillFailureReason.INCOMPLETE_DEFINITION,
                            hint=(
                                f"Skill {row['name']!r} is approved and "
                                "selected live, but its current version "
                                f"({row['version_number']}) has no "
                                "prompt_template. The skill owner must "
                                "populate it in Tool Studio before this "
                                "agent can use it."
                            ),
                            agent_name=first_agent[ref],
                        )
                    )
                    continue

                resolved.append(rs)

        return SkillResolutionResult(resolved=resolved, errors=errors)

    async def _resolve_department(self, workspace_id: str) -> str | None:
        if not workspace_id or not _UUID_RE.match(workspace_id):
            return None
        try:
            result = await self._session.execute(
                text(
                    "SELECT u.department FROM workspaces.workspaces w"
                    " JOIN identity.users u ON u.id = w.user_id"
                    " WHERE w.id = :wid"
                ),
                {"wid": workspace_id},
            )
            row = result.mappings().first()
            return row["department"] if row else None
        except Exception as e:
            logger.warning(
                "Workspace→department lookup failed for %s: %s", workspace_id, e,
            )
            return None

    async def _fetch_authorization_rows(
        self, skill_ids: list[str], department: str,
    ) -> list[dict]:
        """One round-trip for the full authorization join.

        Returns rows for skill_ids that exist in skills.skills. Missing
        ids do not appear in the result — callers detect via ``rows_by_id.get()``.

        DB exceptions propagate on purpose. Swallowing here would make a
        connection failure look like "every skill is NOT_FOUND", hiding
        the real cause. The caller (package_builder.build → router)
        converts unexpected exceptions into HTTP 500.
        """
        result = await self._session.execute(
            text(
                "SELECT s.id, s.name, s.status::text AS status,"
                "       s.skill_type::text AS skill_type,"
                "       sv.id AS version_id, sv.version_number,"
                "       sv.definition, sv.input_schema, sv.output_schema,"
                "       (sa.id IS NOT NULL) AS approved,"
                "       (dss.id IS NOT NULL) AS selected_in_dept,"
                "       dss.id AS selection_id"
                "  FROM skills.skills s"
                "  LEFT JOIN skills.skill_versions sv"
                "       ON sv.id = s.current_version_id"
                "  LEFT JOIN skills.skill_approvals sa"
                "       ON sa.skill_id = s.id"
                "      AND sa.version_id = s.current_version_id"
                "      AND sa.status = 'approved'"
                "  LEFT JOIN governance.department_skill_selections dss"
                "       ON dss.skill_id = s.id"
                "      AND dss.department = :dept"
                "      AND dss.status = 'live'"
                " WHERE s.id = ANY(CAST(:sids AS uuid[]))"
            ),
            {"sids": skill_ids, "dept": department},
        )
        return [dict(r) for r in result.mappings()]

    async def _fetch_catalog_authorization(
        self, slugs: list[str], department: str,
    ) -> list[dict]:
        """Resolve slug refs against the global catalog + dept selections.

        Returns one row per slug that exists in
        ``governance.authorized_resources`` with ``resource_type='skill'``,
        carrying a ``selected_in_dept`` boolean indicating whether the
        department has enabled it via
        ``governance.department_resource_selections``. Non-existent slugs
        do not appear in the result — callers detect missing ones and
        emit NOT_UUID errors.

        DB exceptions propagate on purpose; see ``_fetch_authorization_rows``
        for the same rationale.
        """
        result = await self._session.execute(
            text(
                "SELECT ar.id, ar.resource_id, ar.resource_name,"
                "       ar.description, ar.category, ar.status,"
                "       ar.source_metadata,"
                "       (drs.id IS NOT NULL) AS selected_in_dept"
                "  FROM governance.authorized_resources ar"
                "  LEFT JOIN governance.department_resource_selections drs"
                "       ON drs.resource_type = 'skill'"
                "      AND drs.resource_id = ar.resource_id"
                "      AND drs.department = :dept"
                " WHERE ar.resource_type = 'skill'"
                "   AND ar.resource_id = ANY(CAST(:slugs AS text[]))"
            ),
            {"slugs": slugs, "dept": department},
        )
        return [dict(r) for r in result.mappings()]

    def _catalog_row_to_resolved_skill(self, row: dict) -> ResolvedSkill:
        """Build a ResolvedSkill from a global-catalog authorization row.

        Catalog skills (slug-identified) don't live in skills.skills so
        they have no prompt_template + version history. The template
        pack still needs *something* to emit as SKILL.md, so we
        synthesize a minimal one from the catalog metadata. This keeps
        the package well-formed and the deployed agent loads the skill
        by slug the same way dept-admin-authored skills do.
        """
        metadata = row.get("source_metadata") or {}
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except json.JSONDecodeError:
                metadata = {}
        slug = row["resource_id"]
        name = row.get("resource_name") or slug
        description = (
            row.get("description")
            or metadata.get("description")
            or f"Authorized {slug} skill from the department catalog."
        )
        # Prefer an explicit prompt_template the global admin attached
        # via source_metadata; fall back to a stub that tells the
        # generated agent how to call the runtime's builtin handler.
        #
        # SKILL.md must open with YAML frontmatter or the Phase 4
        # CodeValidator rejects the package (skill_md:frontmatter rule).
        #
        # The stub body is intentionally prescriptive: the agent sees
        # tool name, when-to-use heuristics, and an example. The
        # runtime SDK (packages/a2tw_runtime/a2tw_runtime/skills/md_loader.py)
        # maps these `use_<slug>` tool names onto built-in implementations
        # via frontmatter.tool_name. Platform admins can override by
        # setting source_metadata.prompt_template on the catalog row.
        body = (
            metadata.get("prompt_template")
            or metadata.get("skill_md")
            or _builtin_skill_body(slug, description)
        )
        # Only wrap with synthesized frontmatter when the catalog didn't
        # already supply its own (prompt_template authors may include it).
        if body.lstrip().startswith("---"):
            skill_md = body
        else:
            # CodeValidator's skill_md:frontmatter rule only accepts
            # ``name`` and ``description`` keys, AND requires ``name``
            # to be a Python identifier (letters/digits/underscore,
            # starting with a letter or underscore). Catalog slugs like
            # ``frontend-design`` have dashes, so normalize by swapping
            # to underscores for the identifier; the human-readable slug
            # stays in the description.
            ident_name = re.sub(r"[^0-9A-Za-z_]", "_", str(name))
            if not ident_name or not ident_name[0].isalpha() and ident_name[0] != "_":
                ident_name = f"skill_{ident_name}"
            safe_name = ident_name.replace('"', '\\"')
            safe_desc = str(description).replace('"', '\\"').replace("\n", " ")
            skill_md = (
                "---\n"
                f'name: "{safe_name}"\n'
                f'description: "{safe_desc}"\n'
                "---\n\n"
                f"{body}\n"
            )
        return ResolvedSkill(
            id=str(row["id"]),
            name=slug,                 # keep the slug as the runtime key
            version=None,
            status=row.get("status") or "active",
            kind="md",
            skill_md=skill_md,
            companion_files=(),
            gateway_target_name=None,  # md skills inline at build time
            gateway_target_kind="skill",
            code_artifact_s3_key=None,
        )

    def _build_resolved_skill(self, row: dict) -> ResolvedSkill:
        definition = row.get("definition") or {}
        # Most drivers (asyncpg via SQLAlchemy 2.x) decode JSONB into a
        # dict. Keep the string-decode path for legacy rows + the raw
        # asyncpg codec used by some tests.
        if isinstance(definition, str):
            try:
                definition = json.loads(definition)
            except json.JSONDecodeError:
                logger.warning(
                    "Skill %s has malformed definition JSON; using empty",
                    row["id"],
                )
                definition = {}

        kind: SkillKind = self._classify_kind(row.get("skill_type"), definition)
        skill_md: str | None = None
        if kind == "md":
            # Prefer explicit prompt_template; fall back to skill_md alias.
            skill_md = (
                definition.get("prompt_template")
                or definition.get("skill_md")
                or ""
            )

        return ResolvedSkill(
            id=str(row["id"]),
            name=row["name"],
            version=row.get("version_number"),
            status=row.get("status") or "",
            kind=kind,
            skill_md=skill_md,
            companion_files=(),
            gateway_target_name=self._gateway_target_name(row, kind),
            gateway_target_kind="skill" if kind in ("md", "lambda") else "mcp",
            code_artifact_s3_key=definition.get("code_artifact_s3_key"),
        )

    @staticmethod
    def _classify_kind(skill_type: str | None, definition: dict) -> SkillKind:
        """Map skills.skill_type + definition shape to runtime kind.

        skill_type enum values per 03-skills.sql:
          - knowledge_retrieval → md (prompt-backed)
          - tool_invocation     → mcp if api_config, else lambda
          - code_execution      → lambda
          - composite           → md (orchestrates other skills via prompt)
        """
        t = (skill_type or "").lower()
        if t == "code_execution":
            return "lambda"
        if t == "tool_invocation":
            if definition.get("api_config"):
                return "mcp"
            return "lambda"
        if t in ("knowledge_retrieval", "composite", ""):
            return "md"
        return "md"

    @staticmethod
    def _gateway_target_name(row: dict, kind: SkillKind) -> str | None:
        """Pin the deterministic gateway-target name.

        Must match core_domain._unique_target_name conventions so the
        deployed agent's allowlist actually matches existing targets.
        MD skills are not gateway-backed — they inline at package time —
        so they have no target name.
        """
        if kind == "md":
            return None
        sid = str(row["id"])
        name = (row.get("name") or "skill").lower().replace(" ", "-")
        short = sid.split("-")[0]
        return f"{kind}_{name}__{short}"
