"""Package Builder — turns a confirmed ProposalV2 into a versioned,
reviewable deployment package stored in S3.

Responsibilities:
  1. Resolve every binding in the proposal (skills, MCPs, KBs, data sources,
     guardrails, policies) into materialized artifacts on disk.
  2. Generate per-agent source files + an AgentCore entry_point via the
     framework adapter.
  3. Emit JSON configs for runtime, gateway, memory, resources and guardrails.
  4. Compile Cedar policies (inline + DB-backed) into policy.cedar.
  5. Produce human-readable docs (README, architecture, agent cards,
     deployment plan) alongside a machine-readable manifest.json.
  6. Upload the complete package to S3 under ``packages/{pkg_id}/``.

The output is a ``DeploymentPackage`` object — the orchestrator's step 6
loads a *signed* package from S3 instead of regenerating.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import mimetypes
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, urlunparse

from sqlalchemy import text

from app.services.code_validator import CodeValidator, ValidationError
from app.services.framework_adapters import get_adapter
from app.services.skill_resolver import (
    PackageBuildError,
    ResolvedSkill,
    SkillAuthorizationError,
    SkillResolver,
)

logger = logging.getLogger(__name__)


# ── Data classes ──────────────────────────────────────────────────────


@dataclass
class PackageFile:
    """A single file in the deployment package."""

    path: str                      # relative to package root
    content: bytes
    content_type: str              # MIME type, e.g. "text/x-python"
    checksum: str                  # sha256 hex digest


@dataclass
class DeploymentPackage:
    """Full deployment package with manifest and all materialized files."""

    pkg_id: str
    workspace_id: str
    proposal_id: str
    files: list[PackageFile]
    manifest: dict
    s3_prefix: str                 # s3://bucket/packages/{pkg_id}/
    content_hash: str = ""         # sha256 over all file checksums

    def file_by_path(self, path: str) -> PackageFile | None:
        for f in self.files:
            if f.path == path:
                return f
        return None


# ── Content-type helpers ──────────────────────────────────────────────

_CONTENT_TYPES = {
    ".py": "text/x-python",
    ".json": "application/json",
    ".md": "text/markdown",
    ".cedar": "text/plain",
    ".zip": "application/zip",
    ".txt": "text/plain",
}


def _content_type_for(path: str) -> str:
    for suffix, mime in _CONTENT_TYPES.items():
        if path.endswith(suffix):
            return mime
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sanitize_endpoint(endpoint: str | None) -> str | None:
    """Strip query strings and fragments from an endpoint URL.

    Some MCP endpoints carry credentials inline (e.g. `?api_key=...`).
    Those must not be embedded in the package manifest — at runtime the
    deployed agent should read credentials from `secrets_ref` env vars.
    Returns the input unchanged if it isn't a parseable URL.
    """
    if not endpoint or not isinstance(endpoint, str):
        return endpoint
    try:
        parsed = urlparse(endpoint)
    except ValueError:
        return endpoint
    if not parsed.scheme or not parsed.netloc:
        # Non-URL values (e.g. plain resource names) pass through untouched.
        return endpoint
    return urlunparse(parsed._replace(query="", fragment=""))


def _make_file(path: str, content: bytes | str) -> PackageFile:
    if isinstance(content, str):
        content = content.encode("utf-8")
    return PackageFile(
        path=path,
        content=content,
        content_type=_content_type_for(path),
        checksum=_sha256(content),
    )


def _safe_skill_frontmatter_name(raw: str) -> str:
    """Coerce a skill display name to a Python-identifier-safe slug so
    the SKILL.md frontmatter ``name:`` field passes the runtime SDK's
    ``parse_frontmatter`` strict check.

    Whitespace + hyphens → underscores; anything else non-alnum
    dropped. Empty result → ``skill``.
    """
    import re
    s = re.sub(r"[\s\-]+", "_", raw.strip())
    s = re.sub(r"[^A-Za-z0-9_]", "", s)
    if not s or not (s[0].isalpha() or s[0] == "_"):
        s = "skill_" + s if s else "skill"
    return s


# ── PackageBuilder ────────────────────────────────────────────────────


class PackageBuilder:
    """Builds, manifests, and uploads a DeploymentPackage.

    Dependencies are injected to keep the class unit-testable:
      - ``s3_client``: boto3 S3 client (sync) or a stub exposing ``put_object``
      - ``session_factory``: async SQLAlchemy session factory
      - ``skill_service`` / ``mcp_service`` / ``guardrail_service``: optional
        façades; when ``None`` the builder falls back to direct DB reads.
    """

    def __init__(
        self,
        s3_client,
        session_factory,
        skill_service=None,
        mcp_service=None,
        guardrail_service=None,
        bucket: str = "",
        region: str = "us-east-1",
        framework: str = "strands",
    ):
        self._s3 = s3_client
        self._session_factory = session_factory
        self._skills = skill_service
        self._mcps = mcp_service
        self._guardrails = guardrail_service
        self._bucket = bucket
        self._region = region
        self._adapter = get_adapter(framework)

    async def build(
        self,
        proposal: dict,
        workspace_context: dict | None = None,
        *,
        strict: bool = True,
    ) -> DeploymentPackage:
        """Resolve every binding, materialize files, upload to S3.

        Parameters
        ----------
        strict
            True (default, build context): raise ``PackageBuildError`` if
            any skill reference fails authorization. No S3 upload occurs.
            False (scan context): collect errors on the manifest under
            ``skill_authorization_errors`` so the UI can render findings
            without aborting the render.
        """
        workspace_context = workspace_context or {}
        # Use a UUID so the DB PK can store it; keep format stable.
        pkg_id = str(uuid.uuid4())
        proposal_id = proposal.get("id", "")
        workspace_id = proposal.get("workspace_id", "")
        built_at = datetime.now(timezone.utc).isoformat()

        agents: list[dict] = proposal.get("agents", []) or []
        topology: dict = proposal.get("topology", {}) or {}
        runtime_config: dict = proposal.get("runtime_config", {}) or {}
        policies: list = proposal.get("policies", []) or []
        resource_estimate: dict = proposal.get("resource_estimate", {}) or {}

        # Collect binding IDs
        mcp_ids = self._collect_unique(agents, "mcp_servers")
        kb_ids = self._collect_unique(agents, "knowledge_bases")
        ds_ids = self._collect_unique(agents, "data_sources")
        guardrail_ids = self._collect_unique(agents, "guardrails")

        files: list[PackageFile] = []

        # 1. Skills → SkillResolver enforces dept-admin authorization before
        #    any file is materialized. Strict mode raises; scan mode returns
        #    the errors for UI display.
        skill_refs, skill_errors, gateway_allowlist_by_agent = (
            await self._resolve_and_materialize_skills(
                agents=agents, workspace_id=workspace_id, files=files, strict=strict,
            )
        )
        # Thread the per-agent gateway allowlist into the proposal so
        # the adapter can read it when building the RenderContext.
        # Note: __a2tw_gateway_allowlist is an internal-only key;
        # ProposalV2 callers never set it. Scoped with __ prefix to
        # make that obvious to a reader.
        proposal["__a2tw_gateway_allowlist"] = gateway_allowlist_by_agent

        # 2. MCPs -> artifacts/mcps/{mcp_id}.json
        mcp_refs = await self._resolve_mcps(mcp_ids, files)

        # 3. KB + data source refs -> configs/resources.json
        resources_doc = await self._resolve_resources(kb_ids, ds_ids)
        files.append(_make_file(
            "configs/resources.json",
            json.dumps(resources_doc, indent=2),
        ))

        # 4. Cedar policies -> configs/policy.cedar
        policy_refs, cedar_text = await self._resolve_policies(policies)
        files.append(_make_file("configs/policy.cedar", cedar_text))

        # 5. Guardrails -> configs/guardrails.json
        guardrail_refs, guardrails_doc = await self._resolve_guardrails(
            guardrail_ids, agents,
        )
        files.append(_make_file(
            "configs/guardrails.json",
            json.dumps(guardrails_doc, indent=2),
        ))

        # 6 + 7. Generate entry_point + per-agent source files
        try:
            v2_sources = self._adapter.generate_v2_bundle(proposal, self._region)
        except NotImplementedError:
            v2_sources = {}
        for path, content in v2_sources.items():
            files.append(_make_file(path, content))

        # 8. runtime.json — AgentCore create_agent_runtime params
        runtime_doc = self._build_runtime_config(
            pkg_id=pkg_id,
            runtime_config=runtime_config,
            workspace_id=workspace_id,
        )
        files.append(_make_file(
            "configs/runtime.json",
            json.dumps(runtime_doc, indent=2),
        ))

        # 9. gateway.json — gateway + target definitions per MOB/MCP
        gateway_doc = self._build_gateway_config(mcp_refs, workspace_id)
        files.append(_make_file(
            "configs/gateway.json",
            json.dumps(gateway_doc, indent=2),
        ))

        # 10. memory.json
        memory_doc = self._build_memory_config(agents, runtime_config)
        files.append(_make_file(
            "configs/memory.json",
            json.dumps(memory_doc, indent=2),
        ))

        # 12. Docs
        files.append(_make_file("README.md", self._render_readme(
            pkg_id=pkg_id, proposal=proposal, skill_refs=skill_refs,
            mcp_refs=mcp_refs, guardrail_refs=guardrail_refs,
        )))
        files.append(_make_file("docs/architecture.md", self._render_architecture(
            agents=agents, topology=topology,
        )))
        files.append(_make_file("docs/agent_cards.md", self._render_agent_cards(
            agents=agents, skill_refs=skill_refs, mcp_refs=mcp_refs,
            guardrail_refs=guardrail_refs, resource_estimate=resource_estimate,
        )))
        files.append(_make_file("docs/deployment_plan.md", self._render_deployment_plan(
            proposal=proposal,
            resource_estimate=resource_estimate,
        )))

        # 11. Manifest (computed last since it lists all other files).
        # Append a placeholder entry for manifest.json so its checksum is
        # reserved in the files list, then finalize after hash computation.
        placeholder = PackageFile(
            path="manifest.json",
            content=b"",
            content_type="application/json",
            checksum="",
        )
        files.append(placeholder)

        manifest = self._build_manifest(
            pkg_id=pkg_id,
            proposal_id=proposal_id,
            workspace_id=workspace_id,
            built_at=built_at,
            files=files,
            skill_refs=skill_refs,
            mcp_refs=mcp_refs,
            guardrail_refs=guardrail_refs,
            policy_refs=policy_refs,
            resource_estimate=resource_estimate,
            skill_authorization_errors=skill_errors,
        )

        s3_prefix = (
            f"s3://{self._bucket}/packages/{pkg_id}/" if self._bucket
            else f"packages/{pkg_id}/"
        )

        # Content hash: sha256 over the sorted list of (path, checksum) pairs,
        # excluding manifest.json itself (which would be self-referential).
        content_hash = self._compute_content_hash(files)
        manifest["content_hash"] = f"sha256:{content_hash}"

        # Serialize the manifest + fill placeholder + update its entry
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
        placeholder.content = manifest_bytes
        placeholder.checksum = _sha256(manifest_bytes)
        for entry in manifest["files"]:
            if entry["path"] == "manifest.json":
                entry["checksum"] = f"sha256:{placeholder.checksum}"
                break
        # Re-serialize so the on-disk manifest has its own checksum.
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
        placeholder.content = manifest_bytes
        placeholder.checksum = _sha256(manifest_bytes)

        pkg = DeploymentPackage(
            pkg_id=pkg_id,
            workspace_id=workspace_id,
            proposal_id=proposal_id,
            files=files,
            manifest=manifest,
            s3_prefix=s3_prefix,
            content_hash=content_hash,
        )

        # Phase 4: static validation gate. Runs after manifest finalization
        # so the manifest itself is checked (it's a .json file). Strict
        # mode raises PackageBuildError → HTTP 422; scan mode attaches
        # findings to the manifest. Package never reaches S3 on failure.
        validator = CodeValidator()
        vresult = validator.validate(files)
        if vresult.errors:
            logger.info(
                "CodeValidator found %d error(s) on pkg=%s",
                len(vresult.errors), pkg_id,
            )
            if strict:
                raise PackageBuildError(validation_errors=vresult.errors)
            # Scan mode: attach to manifest so UI renders per-file cards.
            # content_hash stays correct: it's computed over the OTHER
            # files (see _compute_content_hash), not over manifest.json
            # itself, so mutating the manifest body doesn't invalidate
            # the package identity. Only placeholder.checksum needs a
            # refresh to match the new manifest bytes.
            manifest["validation_errors"] = [
                e.to_dict() for e in vresult.errors
            ]
            manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
            placeholder.content = manifest_bytes
            placeholder.checksum = _sha256(manifest_bytes)

        await self._upload(pkg)
        logger.info(
            "Built package %s (%d files, content_hash=%s) → %s",
            pkg_id, len(files), content_hash, s3_prefix,
        )
        return pkg

    # ── Resolvers ─────────────────────────────────────────────────────

    @staticmethod
    def _collect_unique(agents: list[dict], key: str) -> list[str]:
        seen: list[str] = []
        for a in agents:
            for v in (a.get(key) or []):
                if v and v not in seen:
                    seen.append(v)
        return seen

    async def _resolve_and_materialize_skills(
        self,
        *,
        agents: list[dict],
        workspace_id: str,
        files: list[PackageFile],
        strict: bool,
    ) -> tuple[
        list[dict],
        list[SkillAuthorizationError],
        dict[str, list[str]],
    ]:
        """Delegate to SkillResolver; materialize artifacts for resolved skills.

        In strict mode, any authorization failure raises PackageBuildError
        before any SKILL.md is emitted — guarantees we never ship a package
        referencing an unauthorized skill.

        In scan mode, failures are returned for the UI to render; resolved
        skills are still materialized so the package tree is useful to
        browse.

        Returns a 3-tuple:
            (manifest_refs, errors, gateway_allowlist_by_agent_safe_name)

        gateway_allowlist_by_agent keys are agent safe_names (same
        convention as ``framework_adapters.StrandsAdapter._safe_name``).
        Values are deterministic gateway-target names suitable for
        ``a2tw_runtime.load_gateway_tools(allowlist=...)``.
        """
        skill_refs_by_agent: list[tuple[str, list[str]]] = [
            (a.get("name", f"agent_{i}"), list(a.get("skills") or []))
            for i, a in enumerate(agents)
        ]
        async with self._session_scope() as session:
            resolver = SkillResolver(session)
            result = await resolver.resolve(
                skill_refs_by_agent=skill_refs_by_agent,
                workspace_id=workspace_id,
            )

            if strict and result.errors:
                # Never materialize anything on a failed build.
                raise PackageBuildError(result.errors)

            refs: list[dict] = []
            # Map skill_id → gateway_target_name (None for md skills).
            target_by_skill: dict[str, str | None] = {}
            for rs in result.resolved:
                target_by_skill[rs.id] = rs.gateway_target_name
                refs.append({
                    "id": rs.id,
                    "name": rs.name,
                    "version": rs.version,
                    "kind": rs.kind,
                    "s3_key": rs.code_artifact_s3_key,
                    "gateway_target": rs.gateway_target_name,
                    "resolved": True,
                })
                await self._materialize_resolved_skill(rs, files)

            # Soft-fail (scan): reference unauthorized skills so the UI can
            # show them alongside resolved ones. Manifest renderer separates
            # them via the `resolved` flag.
            if not strict:
                for err in result.errors:
                    refs.append({
                        "id": err.skill_ref,
                        "resolved": False,
                        "reason": err.reason.value,
                        "hint": err.hint,
                        "agent_name": err.agent_name,
                    })

        # Build per-agent gateway allowlists from the skill → target
        # map. Agents are keyed by safe_name (same slug the Jinja
        # templates use for import paths). MD skills contribute no
        # gateway entry (they're inlined on disk). MCPs reuse the
        # skill→target pattern but we don't resolve MCPs through the
        # resolver yet — Phase 3 scope is skills-only. MCP target
        # discovery at build time is a later phase.
        # StrandsAdapter owns the safe_name rule — reuse it so the
        # allowlist keys match the import symbols the Jinja pack emits.
        from app.services.framework_adapters import StrandsAdapter
        gateway_allowlist_by_agent: dict[str, list[str]] = {}
        for i, a in enumerate(agents):
            raw_name = a.get("name", f"agent_{i}")
            try:
                safe_name = StrandsAdapter._safe_name(raw_name)
            except ValueError:
                # Invalid agent names will fail at generate_v2_bundle
                # too; skip allowlist here so we don't duplicate the
                # error, the caller will surface it.
                continue
            allowlist: list[str] = []
            for sid in a.get("skills") or []:
                target = target_by_skill.get(sid)
                if target:
                    allowlist.append(target)
            gateway_allowlist_by_agent[safe_name] = sorted(set(allowlist))

        return refs, result.errors, gateway_allowlist_by_agent

    async def _materialize_resolved_skill(
        self, rs: ResolvedSkill, files: list[PackageFile],
    ) -> None:
        """Emit SKILL.md (+ code.zip if present) for one resolved skill."""
        # SKILL.md is mandatory for every resolved skill. MD skills carry
        # their real content (prompt_template); network skills (lambda/mcp)
        # get a metadata stub pointing at the gateway target.
        if rs.kind == "md":
            body = rs.skill_md or ""
            if not body.strip():
                # Authoring gap — surface loudly instead of shipping empty.
                body = (
                    f"# {rs.name}\n\n"
                    "_This skill has no prompt_template in its current "
                    f"version ({rs.version}). The dept admin must fill "
                    "it in via Tool Studio._\n"
                )
            md_content = body
        else:
            # Network-kind skills (lambda / mcp) are NOT loaded by
            # load_md_skills — they come in via load_gateway_tools.
            # But we still emit a SKILL.md stub for auditability.
            # Include frontmatter so the runtime's enumerate-all loop
            # and the static validator both accept it; a well-formed
            # description >= 20 chars is the hard contract.
            safe_name = _safe_skill_frontmatter_name(rs.name)
            md_content = (
                "---\n"
                f"name: {safe_name}\n"
                f"description: {rs.kind.capitalize()}-backed skill "
                f"{rs.name!r} invoked via gateway target "
                f"{rs.gateway_target_name}.\n"
                "---\n"
                f"# {rs.name}\n\n"
                f"- Skill ID: `{rs.id}`\n"
                f"- Kind: {rs.kind}\n"
                f"- Version: {rs.version}\n"
                f"- Gateway target: `{rs.gateway_target_name}`\n"
                f"- Code artifact: `{rs.code_artifact_s3_key or 'n/a'}`\n"
            )
        files.append(_make_file(
            f"artifacts/skills/{rs.id}/SKILL.md", md_content,
        ))

        # Pull code.zip for lambda-backed skills when we have an S3 key.
        if rs.code_artifact_s3_key and self._bucket:
            blob = await self._s3_get(self._bucket, rs.code_artifact_s3_key)
            if blob is not None:
                files.append(PackageFile(
                    path=f"artifacts/skills/{rs.id}/code.zip",
                    content=blob,
                    content_type="application/zip",
                    checksum=_sha256(blob),
                ))

    async def _resolve_mcps(
        self, mcp_ids: list[str], files: list[PackageFile],
    ) -> list[dict]:
        refs: list[dict] = []
        if not mcp_ids:
            return refs
        # Batched lookup: one round-trip instead of N. Rows missing from
        # the result map become `resolved=False` stubs below.
        rows_by_id: dict[str, dict] = {}
        async with self._session_scope() as session:
            try:
                result = await session.execute(text(
                    "SELECT mms.catalog_id, mms.resource_name, "
                    "       ar.resource_id, ar.resource_name AS catalog_name, ar.description "
                    "  FROM mobs.mob_mcp_servers mms "
                    "  LEFT JOIN governance.authorized_resources ar "
                    "    ON ar.id = mms.catalog_id "
                    " WHERE mms.catalog_id = ANY(CAST(:ids AS uuid[]))"
                ), {"ids": list(mcp_ids)})
                for r in result.mappings():
                    rows_by_id[str(r["catalog_id"])] = dict(r)
            except Exception as e:
                logger.warning("Batched MCP lookup failed: %s", e)

        for mid in mcp_ids:
            config: dict[str, Any] = {
                "id": mid,
                "resource_name": None,
                "endpoint": None,
                "transport": "http",
                "secrets_ref": [],  # secrets go through env var references
                "resolved": False,
            }
            row = rows_by_id.get(mid)
            if row:
                config["resource_name"] = row["resource_name"] or row["catalog_name"]
                config["endpoint"] = _sanitize_endpoint(row["resource_id"])
                config["description"] = row["description"]
                config["resolved"] = True

            # Redact: secret values never go into the package; reference by name
            config["secrets_ref"] = [
                f"A2TW_MCP_{mid.replace('-', '_').upper()}_TOKEN",
            ]
            files.append(_make_file(
                f"artifacts/mcps/{mid}.json",
                json.dumps(config, indent=2),
            ))
            refs.append({
                "id": mid,
                "resource_name": config["resource_name"],
                "endpoint": config["endpoint"],
                "resolved": config["resolved"],
            })
        return refs

    async def _resolve_resources(
        self, kb_ids: list[str], ds_ids: list[str],
    ) -> dict:
        kb_refs: list[dict] = [
            {"id": kid, "type": "knowledge_base", "arn": None, "resolved": False}
            for kid in kb_ids
        ]
        ds_refs: list[dict] = []
        if not ds_ids:
            return {"knowledge_bases": kb_refs, "data_sources": ds_refs}

        rows_by_id: dict[str, dict] = {}
        async with self._session_scope() as session:
            try:
                result = await session.execute(text(
                    "SELECT id, name, source_type, discovered_resource_arn "
                    "  FROM data_sources.data_sources "
                    " WHERE id = ANY(CAST(:ids AS uuid[]))"
                ), {"ids": list(ds_ids)})
                for r in result.mappings():
                    rows_by_id[str(r["id"])] = dict(r)
            except Exception as e:
                logger.warning("Batched data source lookup failed: %s", e)

        for did in ds_ids:
            ref = {"id": did, "type": "data_source", "arn": None, "resolved": False}
            row = rows_by_id.get(did)
            if row:
                ref.update({
                    "name": row["name"],
                    "source_type": row["source_type"],
                    "arn": row["discovered_resource_arn"],
                    "resolved": True,
                })
            ds_refs.append(ref)
        return {"knowledge_bases": kb_refs, "data_sources": ds_refs}

    async def _resolve_policies(
        self, policies: list,
    ) -> tuple[list[dict], str]:
        """Compile Cedar policies: inline strings pass through; IDs resolve.

        ID refs are batched in one round-trip; inline Cedar strings bypass
        the DB entirely.
        """
        refs: list[dict] = []
        blocks: list[str] = []
        seen_texts: set[str] = set()

        # Split inline Cedar from DB-backed refs in one pass.
        inline_cedar: list[str] = []
        db_ids: list[str] = []
        for p in policies:
            if not isinstance(p, str):
                continue
            if _looks_like_cedar(p):
                inline_cedar.append(p)
            else:
                db_ids.append(p)

        rows_by_id: dict[str, dict] = {}
        if db_ids:
            async with self._session_scope() as session:
                try:
                    result = await session.execute(text(
                        "SELECT id, cedar_text, status, version "
                        "  FROM harness.cedar_policies "
                        " WHERE id = ANY(CAST(:ids AS uuid[]))"
                    ), {"ids": db_ids})
                    for r in result.mappings():
                        rows_by_id[str(r["id"])] = dict(r)
                except Exception as e:
                    logger.warning("Batched Cedar policy lookup failed: %s", e)

        for p in policies:
            if not isinstance(p, str):
                continue
            text_val: str | None = None
            policy_ref: dict
            if _looks_like_cedar(p):
                text_val = p
                policy_ref = {"source": "inline", "length": len(p)}
            else:
                row = rows_by_id.get(p)
                if row:
                    text_val = row["cedar_text"]
                    policy_ref = {
                        "source": "db",
                        "id": str(row["id"]),
                        "status": row["status"],
                        "version": row["version"],
                    }
                else:
                    continue

            if text_val:
                key = text_val.strip()
                if key not in seen_texts:
                    seen_texts.add(key)
                    blocks.append(key)
                    refs.append(policy_ref)

        if not blocks:
            blocks.append("// No Cedar policies attached to this proposal.\n")
        return refs, "\n\n".join(blocks) + "\n"

    async def _resolve_guardrails(
        self, guardrail_ids: list[str], agents: list[dict],
    ) -> tuple[list[dict], dict]:
        refs: list[dict] = []
        per_agent: dict[str, list[str]] = {
            a.get("name", ""): list(a.get("guardrails") or []) for a in agents
        }
        rows_by_id: dict[str, dict] = {}
        if guardrail_ids:
            async with self._session_scope() as session:
                try:
                    result = await session.execute(text(
                        "SELECT id, name, scope_type, is_mandatory, rules "
                        "  FROM guardrails.guardrail_configs "
                        " WHERE id = ANY(CAST(:ids AS uuid[]))"
                    ), {"ids": list(guardrail_ids)})
                    for r in result.mappings():
                        rows_by_id[str(r["id"])] = dict(r)
                except Exception as e:
                    logger.warning("Batched guardrail lookup failed: %s", e)

        for gid in guardrail_ids:
            ref = {"id": gid, "bedrock_guardrail_id": None, "resolved": False}
            row = rows_by_id.get(gid)
            if row:
                rules = row["rules"] or {}
                if isinstance(rules, str):
                    try:
                        rules = json.loads(rules)
                    except Exception:
                        rules = {}
                ref.update({
                    "name": row["name"],
                    "scope_type": row["scope_type"],
                    "is_mandatory": row["is_mandatory"],
                    "bedrock_guardrail_id": rules.get("bedrock_guardrail_id"),
                    "resolved": True,
                })
            refs.append(ref)

        doc = {
            "guardrails": refs,
            "agent_bindings": per_agent,
        }
        return refs, doc

    # ── Builders for configs ──────────────────────────────────────────

    def _build_runtime_config(
        self, pkg_id: str, runtime_config: dict, workspace_id: str,
    ) -> dict:
        return {
            "agentRuntimeName": f"a2tw-rt-{workspace_id[:8]}-{pkg_id[-8:]}",
            "networkConfiguration": {
                "networkMode": runtime_config.get("network_mode", "PUBLIC"),
            },
            "timeoutSeconds": runtime_config.get("timeout_seconds", 900),
            "maxConcurrentSessions": runtime_config.get(
                "max_concurrent_sessions", 10,
            ),
            "environmentVariables": runtime_config.get("environment_variables", {}),
            "entrypoint": "src/entry_point.py",
        }

    def _build_gateway_config(self, mcp_refs: list[dict], workspace_id: str) -> dict:
        targets = []
        for m in mcp_refs:
            targets.append({
                "id": m["id"],
                "name": m.get("resource_name") or m["id"],
                "type": "mcp_server",
                "endpoint": m.get("endpoint"),
            })
        return {
            "gatewayName": f"a2tw-gw-{workspace_id[:8]}",
            "targets": targets,
        }

    def _build_memory_config(self, agents: list[dict], runtime_config: dict) -> dict:
        entries = []
        for a in agents:
            m = a.get("memory_config") or {}
            if m:
                entries.append({"agent": a.get("name"), **m})
        return {
            "memoryName": "a2tw-memory",
            "agents": entries,
            "defaults": runtime_config.get("memory_defaults", {"ttl_days": 30}),
        }

    def _build_manifest(
        self,
        pkg_id: str,
        proposal_id: str,
        workspace_id: str,
        built_at: str,
        files: list[PackageFile],
        skill_refs: list[dict],
        mcp_refs: list[dict],
        guardrail_refs: list[dict],
        policy_refs: list[dict],
        resource_estimate: dict,
        skill_authorization_errors: list[SkillAuthorizationError] | None = None,
    ) -> dict:
        manifest: dict[str, Any] = {
            "pkg_id": pkg_id,
            "proposal_id": proposal_id,
            "workspace_id": workspace_id,
            "schema_version": "v2",
            "built_at": built_at,
            "built_by": "system_generator",
            "content_hash": "",  # filled in after files are finalized
            "files": [
                {"path": f.path, "checksum": f"sha256:{f.checksum}"}
                for f in files
            ],
            "sources": {
                "skills": skill_refs,
                "mcps": mcp_refs,
                "guardrails": guardrail_refs,
                "policies": policy_refs,
            },
            "deployment_plan": {
                "agentcore_resources": [
                    "identity", "gateway", "memory", "policy", "runtime", "endpoint",
                ],
                "estimated_cost_per_invocation_usd": resource_estimate.get(
                    "cost_per_invocation_usd",
                    resource_estimate.get("cost", 0.0),
                ),
            },
        }
        if skill_authorization_errors:
            manifest["skill_authorization_errors"] = [
                e.to_dict() for e in skill_authorization_errors
            ]
        return manifest

    @staticmethod
    def _compute_content_hash(files: list[PackageFile]) -> str:
        h = hashlib.sha256()
        # Deterministic ordering by path; exclude manifest.json (self-ref)
        for f in sorted(files, key=lambda x: x.path):
            if f.path == "manifest.json":
                continue
            h.update(f.path.encode("utf-8"))
            h.update(b"\x00")
            h.update(f.checksum.encode("ascii"))
            h.update(b"\n")
        return h.hexdigest()

    # ── Doc rendering ─────────────────────────────────────────────────

    def _render_readme(
        self,
        pkg_id: str,
        proposal: dict,
        skill_refs: list[dict],
        mcp_refs: list[dict],
        guardrail_refs: list[dict],
    ) -> str:
        agents = proposal.get("agents", []) or []
        topology = proposal.get("topology", {}) or {}
        lines = [
            f"# Deployment Package `{pkg_id}`",
            "",
            f"- Proposal: `{proposal.get('id', '')}`",
            f"- Workspace: `{proposal.get('workspace_id', '')}`",
            f"- Schema: {proposal.get('schema_version', 'v2')}",
            f"- Topology: **{topology.get('type', 'single')}** (entry: `{topology.get('entry_agent', '')}`)",
            "",
            "## What this system does",
            "",
            f"This package deploys a {topology.get('type', 'single')}-style AI system",
            f"composed of {len(agents)} agent(s) to AgentCore.",
            "",
            "## Entry point",
            "",
            "`src/entry_point.py` wires each AgentBinding into a BedrockAgentCoreApp.",
            "",
            "## Agents",
            "",
        ]
        for a in agents:
            lines.append(f"- `{a.get('name')}` — {a.get('role', '')}")
        lines += [
            "",
            f"## Resources",
            f"- Skills: {len(skill_refs)}",
            f"- MCP servers: {len(mcp_refs)}",
            f"- Guardrails: {len(guardrail_refs)}",
            "",
            "See `docs/architecture.md`, `docs/agent_cards.md`, and `docs/deployment_plan.md`",
            "for a full review.",
        ]
        return "\n".join(lines) + "\n"

    def _render_architecture(self, agents: list[dict], topology: dict) -> str:
        ttype = topology.get("type", "single")
        entry = topology.get("entry_agent", "")
        lines = [
            "# Architecture",
            "",
            f"Topology: **{ttype}**",
            f"Entry agent: `{entry}`",
            "",
            "```",
        ]
        if ttype == "supervisor_executor":
            executors = [a["name"] for a in agents if a.get("name") != entry]
            lines.append(f"  [{entry}]  (supervisor)")
            lines.append("    │")
            for ex in executors:
                lines.append(f"    ├── [{ex}]")
        elif ttype == "serial_pipeline":
            names = [a.get("name", "") for a in agents]
            lines.append("  " + " → ".join(f"[{n}]" for n in names))
        else:
            for a in agents:
                lines.append(f"  [{a.get('name')}]  ({a.get('role', '')})")
        lines += ["```", "", "## Responsibilities", ""]
        for a in agents:
            prompt_lines = (a.get("system_prompt", "") or "").splitlines()
            summary = prompt_lines[0][:120] if prompt_lines else "(no prompt set)"
            lines.append(f"- **{a.get('name')}** ({a.get('role', '')}): {summary}")
        return "\n".join(lines) + "\n"

    def _render_agent_cards(
        self,
        agents: list[dict],
        skill_refs: list[dict],
        mcp_refs: list[dict],
        guardrail_refs: list[dict],
        resource_estimate: dict,
    ) -> str:
        skill_map = {r["id"]: r for r in skill_refs}
        mcp_map = {r["id"]: r for r in mcp_refs}
        gr_map = {r["id"]: r for r in guardrail_refs}
        per_agent_cost = resource_estimate.get("cost_per_invocation_usd", 0.0) / max(len(agents), 1)
        lines = ["# Agent Cards", ""]
        for a in agents:
            lines.append(f"## {a.get('name')} ({a.get('role', '')})")
            lines.append(f"- Model: `{a.get('model_id', '')}`")
            prompt = (a.get("system_prompt") or "").strip()
            if prompt:
                lines.append("- System prompt:")
                lines.append("```")
                lines.append(prompt[:1000])
                lines.append("```")
            lines.append(f"- Skills: {', '.join(skill_map.get(s, {}).get('name', s) for s in a.get('skills', [])) or 'none'}")
            lines.append(f"- MCP servers: {', '.join(mcp_map.get(m, {}).get('resource_name', m) or m for m in a.get('mcp_servers', [])) or 'none'}")
            lines.append(f"- Guardrails: {', '.join(gr_map.get(g, {}).get('name', g) or g for g in a.get('guardrails', [])) or 'none'}")
            lines.append(f"- Est. cost per invocation: ${per_agent_cost:.4f}")
            lines.append("")
        return "\n".join(lines) + "\n"

    def _render_deployment_plan(self, proposal: dict, resource_estimate: dict) -> str:
        return "\n".join([
            "# Deployment Plan",
            "",
            "The orchestrator executes the following AgentCore steps in order:",
            "",
            "1. **Identity** — `create_workload_identity` for the workspace.",
            "2. **Gateway** — `create_gateway` + one `create_target` per MCP server",
            "   (see `configs/gateway.json`).",
            "3. **Memory** — `create_memory` per `configs/memory.json`.",
            "4. **Policy** — `create_policy_engine` + push Cedar from `configs/policy.cedar`.",
            "5. **Runtime** — `create_agent_runtime` with params from `configs/runtime.json`,",
            "   code from `src/`, artifacts from `artifacts/`.",
            "6. **Endpoint** — `create_agent_runtime_endpoint` and wait for ACTIVE.",
            "",
            f"Estimated cost per invocation: ${resource_estimate.get('cost_per_invocation_usd', resource_estimate.get('cost', 0.0))}",
            "",
        ]) + "\n"

    # ── I/O helpers ───────────────────────────────────────────────────

    def _session_scope(self):
        builder = self

        class _Ctx:
            async def __aenter__(self_inner):
                self_inner.session = builder._session_factory()
                return self_inner.session

            async def __aexit__(self_inner, exc_type, exc, tb):
                await self_inner.session.close()

        return _Ctx()

    async def _upload(self, pkg: DeploymentPackage) -> None:
        if not self._bucket or self._s3 is None:
            logger.info("Skipping S3 upload (no bucket or client configured)")
            return
        loop = asyncio.get_running_loop()
        for f in pkg.files:
            key = f"packages/{pkg.pkg_id}/{f.path}"
            await loop.run_in_executor(
                None,
                lambda k=key, body=f.content, ct=f.content_type: self._s3.put_object(
                    Bucket=self._bucket,
                    Key=k,
                    Body=body,
                    ContentType=ct,
                ),
            )

    async def _s3_get(self, bucket: str, key: str) -> bytes | None:
        if self._s3 is None:
            return None
        loop = asyncio.get_running_loop()
        try:
            resp = await loop.run_in_executor(
                None, lambda: self._s3.get_object(Bucket=bucket, Key=key),
            )
            body = resp.get("Body")
            if body is None:
                return None
            return body.read()
        except Exception as e:
            logger.warning("S3 get_object failed s3://%s/%s: %s", bucket, key, e)
            return None


def _looks_like_cedar(s: str) -> bool:
    """Rough heuristic: inline Cedar contains `permit` or `forbid` keywords.

    If the string is a UUID-like identifier, treat it as a DB reference instead.
    """
    stripped = s.strip()
    if len(stripped) == 36 and stripped.count("-") == 4:
        return False
    return "permit" in stripped.lower() or "forbid" in stripped.lower()


# ── Load helper: hydrate a DeploymentPackage from S3 ──────────────────


async def load_package_from_s3(
    s3_client,
    bucket: str,
    pkg_id: str,
    file_paths: list[str],
) -> dict[str, bytes]:
    """Fetch the listed relative paths from ``packages/{pkg_id}/`` in S3."""
    loop = asyncio.get_running_loop()
    out: dict[str, bytes] = {}
    for p in file_paths:
        key = f"packages/{pkg_id}/{p}"
        try:
            resp = await loop.run_in_executor(
                None, lambda k=key: s3_client.get_object(Bucket=bucket, Key=k),
            )
            out[p] = resp["Body"].read()
        except Exception as e:
            logger.warning("Failed to load %s: %s", key, e)
    return out
