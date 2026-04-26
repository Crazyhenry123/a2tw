"""Department gateway manager.

One AgentCore gateway per department; shared by every deployed agent in the
dept. Dept admin owns the tool surface (MCP selections, skill selections,
Lambda-backed dept tools). This module:

- ensure_gateway(dept): lazily create + persist the dept's gateway
- sync_targets(dept): reconcile gateway targets with current selections/tools
- tool_impact_report(resource_kind, ref): count connected AI systems to warn
  dept admin before a removal
- remove_resource(...): apply removal with a chosen mitigation mode
"""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.clients.aws.agentcore_gateway import AgentCoreGatewayClient

logger = logging.getLogger(__name__)


MITIGATION_MODES = (
    "deprecate_with_window",
    "remove_now",
    "replace_with",
    "notify_users_and_hold",
)

RESOURCE_KINDS = ("mcp_selection", "skill_selection", "dept_tool")


def _safe_gateway_name(department: str) -> str:
    raw = f"a2tw-dept-{department}"
    clean = re.sub(r"[^a-zA-Z0-9-]", "-", raw).strip("-")
    return (clean[:48] or "a2tw-dept").lower()


class DeptGatewayManager:
    def __init__(
        self,
        session: AsyncSession,
        gateway_client: AgentCoreGatewayClient,
        gateway_role_arn: str,
    ) -> None:
        self._session = session
        self._gateway = gateway_client
        self._role_arn = gateway_role_arn

    # ---------------------------------------------------------------- gateway

    async def ensure_gateway(self, department: str, created_by: str) -> dict:
        """Return the dept gateway row, creating it on AgentCore if needed.

        Race-safe: takes a transaction-scoped advisory lock keyed on the
        department so two concurrent callers cannot both provision an
        AgentCore gateway and leak one of them.

        Exception semantics: any failure rolls back the session *before*
        re-raising, so the session is left in a clean state and the caller
        can continue using it (or the request boundary handler can dispose
        of it) without hitting "transaction is aborted" on the next query.
        """
        # Fast path, no lock: if an active row already exists, return it.
        existing = await self._session.execute(
            text(
                "SELECT id, department, agentcore_gateway_id, gateway_arn,"
                " role_arn, status, last_synced_at, created_at, updated_at"
                " FROM governance.department_gateways"
                " WHERE department = :dept AND status = 'active'"
            ),
            {"dept": department},
        )
        row = existing.mappings().first()
        if row:
            return dict(row)

        if not self._role_arn:
            raise RuntimeError(
                "agentcore_gateway_role_arn not configured; cannot create dept gateway"
            )

        try:
            # Serialize provisioning for this department across replicas.
            lock_key = _advisory_lock_key(department)
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:k)"),
                {"k": lock_key},
            )

            # Re-check inside the lock — someone else may have provisioned.
            rechecked = await self._session.execute(
                text(
                    "SELECT id, department, agentcore_gateway_id, gateway_arn,"
                    " role_arn, status, last_synced_at, created_at, updated_at"
                    " FROM governance.department_gateways"
                    " WHERE department = :dept AND status = 'active'"
                    " FOR UPDATE"
                ),
                {"dept": department},
            )
            row = rechecked.mappings().first()
            if row:
                await self._session.commit()
                return dict(row)

            # Call AgentCore only after we hold the row-lock equivalent.
            # Security H2: bind invocations to a user principal via IAM
            # so per-user OAuth / per-user secret modes can't be spoofed
            # by one user impersonating another's context.
            name = _safe_gateway_name(department)
            gw_id = await self._gateway.create_gateway(
                name=name,
                roleArn=self._role_arn,
                protocolType="MCP",
                authorizerType="AWS_IAM",
            )

            new_id = str(uuid.uuid4())
            await self._session.execute(
                text(
                    "INSERT INTO governance.department_gateways"
                    " (id, department, agentcore_gateway_id, role_arn, created_by)"
                    " VALUES (:id, :dept, :gwid, :role, :by)"
                    " ON CONFLICT (department) DO UPDATE SET"
                    "   status = 'active',"
                    "   role_arn = EXCLUDED.role_arn,"
                    "   updated_at = NOW()"
                ),
                {
                    "id": new_id, "dept": department, "gwid": gw_id,
                    "role": self._role_arn, "by": created_by,
                },
            )
            await self._session.commit()
        except Exception:
            logger.exception("ensure_gateway failed for dept=%s", department)
            try:
                await self._session.rollback()
            except Exception:
                logger.debug("rollback after ensure_gateway failure raised too", exc_info=True)
            raise

        result = await self._session.execute(
            text(
                "SELECT id, department, agentcore_gateway_id, gateway_arn,"
                " role_arn, status, last_synced_at, created_at, updated_at"
                " FROM governance.department_gateways WHERE department = :dept"
            ),
            {"dept": department},
        )
        return dict(result.mappings().first())

    async def get_gateway(self, department: str) -> dict | None:
        r = await self._session.execute(
            text(
                "SELECT id, department, agentcore_gateway_id, gateway_arn,"
                " role_arn, status, last_synced_at"
                " FROM governance.department_gateways WHERE department = :dept"
            ),
            {"dept": department},
        )
        row = r.mappings().first()
        return dict(row) if row else None

    # ---------------------------------------------------------------- sync

    async def sync_targets(self, department: str) -> dict:
        """Reconcile gateway targets with current dept selections + live tools.

        Returns { gateway_id, added, updated, removed, target_count,
                  errors: [{op, name, error}], ok: bool }.
        Individual target failures are logged and surfaced in errors[] so
        callers can distinguish "nothing changed" from "every call failed".
        """
        gw = await self.get_gateway(department)
        if not gw:
            raise LookupError(f"Department {department!r} has no gateway")

        gw_id = gw["agentcore_gateway_id"]
        desired = await self._collect_desired_targets(department)
        errors: list[dict] = []

        try:
            remote = await self._gateway.list_targets(gw_id)
        except Exception as e:
            logger.exception("list_targets failed for gw=%s", gw_id)
            errors.append({"op": "list_targets", "name": "", "error": str(e)})
            remote = []

        remote_by_name: dict[str, dict] = {
            (t.get("name") or t.get("gatewayTargetName") or ""): t for t in remote
        }

        added = updated = removed = 0
        desired_names = set()

        for target in desired:
            desired_names.add(target["name"])
            existing = remote_by_name.get(target["name"])
            try:
                if existing is None:
                    await self._gateway.create_target(
                        gateway_id=gw_id,
                        name=target["name"],
                        **target["params"],
                    )
                    added += 1
                else:
                    target_id = (
                        existing.get("gatewayTargetId")
                        or existing.get("id")
                        or target["name"]
                    )
                    await self._gateway.update_target(
                        gateway_id=gw_id,
                        target_id=target_id,
                        **target["params"],
                    )
                    updated += 1
            except Exception as e:
                logger.exception(
                    "target sync failed: dept=%s name=%s", department, target["name"]
                )
                errors.append({
                    "op": "create" if existing is None else "update",
                    "name": target["name"],
                    "error": str(e),
                })

        for name, existing in remote_by_name.items():
            if name in desired_names or not name:
                continue
            target_id = existing.get("gatewayTargetId") or existing.get("id") or name
            try:
                await self._gateway.delete_target(gw_id, target_id)
                removed += 1
            except Exception as e:
                logger.exception(
                    "delete_target failed: dept=%s name=%s", department, name
                )
                errors.append({"op": "delete", "name": name, "error": str(e)})

        await self._session.execute(
            text(
                "UPDATE governance.department_gateways"
                " SET last_synced_at = NOW(), updated_at = NOW()"
                " WHERE department = :dept"
            ),
            {"dept": department},
        )
        await self._session.commit()

        return {
            "gateway_id": gw_id,
            "added": added,
            "updated": updated,
            "removed": removed,
            "target_count": len(desired),
            "errors": errors,
            "ok": not errors,
        }

    async def _collect_desired_targets(self, department: str) -> list[dict]:
        """Assemble the list of {name, params} targets the gateway should expose."""
        targets: list[dict] = []

        mcp_rows = await self._session.execute(
            text(
                "SELECT dms.id, dms.credential_mode, dms.credential_config,"
                " dms.status,"
                " ar.resource_id, ar.resource_name, ar.source_metadata"
                " FROM governance.department_mcp_selections dms"
                " JOIN governance.authorized_resources ar"
                "   ON ar.id = dms.authorized_resource_id"
                " WHERE dms.department = :dept"
                "   AND dms.status IN ('live', 'deprecating')"
                "   AND ar.status = 'active'"
            ),
            {"dept": department},
        )
        for r in mcp_rows.mappings():
            desc = f"MCP server {r['resource_id']}"
            if r["status"] == "deprecating":
                desc = f"[DEPRECATING] {desc}"
            targets.append({
                "name": _unique_target_name(
                    "mcp", r["resource_name"] or r["resource_id"], str(r["id"]),
                ),
                "params": {
                    "description": desc,
                    "targetConfiguration": {
                        "mcp": {
                            "serverId": r["resource_id"],
                            "source": (r["source_metadata"] or {}).get("source_registry", ""),
                        }
                    },
                    "credentialProviderConfigurations": _credential_config(
                        r["credential_mode"], r["credential_config"] or {},
                    ),
                },
            })

        skill_rows = await self._session.execute(
            text(
                "SELECT dss.id, dss.status, s.id AS skill_id, s.name"
                " FROM governance.department_skill_selections dss"
                " JOIN skills.skills s ON s.id = dss.skill_id"
                " WHERE dss.department = :dept"
                "   AND dss.status IN ('live', 'deprecating')"
            ),
            {"dept": department},
        )
        for r in skill_rows.mappings():
            desc = f"Skill {r['skill_id']}"
            if r["status"] == "deprecating":
                desc = f"[DEPRECATING] {desc}"
            targets.append({
                "name": _unique_target_name("skill", r["name"], str(r["skill_id"])),
                "params": {
                    "description": desc,
                    "targetConfiguration": {
                        "skill": {"skillId": str(r["skill_id"])}
                    },
                },
            })

        tool_rows = await self._session.execute(
            text(
                "SELECT id, tool_name, display_name, description, lambda_arn,"
                " input_schema, output_schema, runtime_config, status"
                " FROM governance.department_tools"
                " WHERE department = :dept AND status IN ('live', 'deprecating')"
            ),
            {"dept": department},
        )
        for r in tool_rows.mappings():
            if not r["lambda_arn"]:
                continue
            desc = r["description"] or ""
            if r["status"] == "deprecating":
                desc = f"[DEPRECATING] {desc}".strip()
            targets.append({
                "name": _unique_target_name("tool", r["tool_name"], str(r["id"])),
                "params": {
                    "description": desc,
                    "targetConfiguration": {
                        "lambda": {
                            "lambdaArn": r["lambda_arn"],
                            "toolSchema": {
                                "inlinePayload": [
                                    {
                                        "name": r["tool_name"],
                                        "description": desc,
                                        "inputSchema": r["input_schema"] or {},
                                        "outputSchema": r["output_schema"] or {},
                                    }
                                ]
                            },
                        }
                    },
                },
            })

        return targets

    # ---------------------------------------------------------------- impact

    async def tool_impact_report(
        self,
        department: str,
        resource_kind: str,
        resource_ref: str,
    ) -> dict:
        """Build a removal-impact report for a dept selection or tool.

        Uses binding tables (mob_mcp_servers, agent_skill_bindings, mob_tools)
        and joins out to deployed system_proposals for a per-user system count.
        Falls back gracefully when a binding table doesn't carry the needed
        column (older deployments).
        """
        if resource_kind not in RESOURCE_KINDS:
            raise ValueError(f"Unknown resource_kind: {resource_kind}")

        meta = await self._resolve_resource_meta(department, resource_kind, resource_ref)
        if meta is None:
            raise LookupError(f"{resource_kind} {resource_ref} not found in department {department}")

        # ---- Resource-kind-specific binding lookups ------------------------
        #
        # For each kind, build:
        #   bound_mobs     — set of mob_ids that bind the resource
        #   bound_agents   — set of agent_ids that bind it (skills/tools)
        #   mobs_using     — |bound_mobs| scoped to dept
        #   agents_using   — |bound_agents| scoped to dept
        #
        # Then derive workspaces_using and connected_systems by joining
        # those sets to workspace_mobs → workspaces → system_proposals.
        mobs_using = 0
        agents_using = 0
        workspaces_using = 0
        connected_systems = 0
        by_user: list[dict] = []

        try:
            if resource_kind == "mcp_selection":
                binding_sql = (
                    "SELECT DISTINCT mms.mob_id"
                    " FROM mobs.mob_mcp_servers mms"
                    " JOIN mobs.mobs m ON m.id = mms.mob_id"
                    " JOIN identity.users u ON u.id = m.user_id"
                    " WHERE u.department = :dept AND mms.catalog_id = :ref"
                )
                agent_sql = None
            elif resource_kind == "skill_selection":
                binding_sql = None
                agent_sql = (
                    "SELECT DISTINCT asb.agent_id"
                    " FROM agents.agent_skill_bindings asb"
                    " JOIN agents.agents a ON a.id = asb.agent_id"
                    " JOIN identity.users u ON u.id = a.user_id"
                    " WHERE u.department = :dept AND asb.skill_id = :ref"
                )
            else:  # dept_tool
                binding_sql = (
                    "SELECT DISTINCT mt.mob_id"
                    " FROM mobs.mob_tools mt"
                    " JOIN mobs.mobs m ON m.id = mt.mob_id"
                    " JOIN identity.users u ON u.id = m.user_id"
                    " WHERE u.department = :dept AND mt.tool_id = :ref"
                )
                agent_sql = (
                    "SELECT DISTINCT atb.agent_id"
                    " FROM agents.agent_tool_bindings atb"
                    " JOIN agents.agents a ON a.id = atb.agent_id"
                    " JOIN identity.users u ON u.id = a.user_id"
                    " WHERE u.department = :dept AND atb.tool_id = :ref"
                )

            bind_params = {"dept": department, "ref": meta["match_uuid"]}

            # Join the bound-mob/agent set out to deployed system_proposals
            # and aggregate correctly: one CTE per binding path, UNION into
            # "affected workspaces", then DISTINCT-count deployed proposals.
            subqueries = []
            if binding_sql:
                subqueries.append(
                    "SELECT w.id AS workspace_id, w.user_id"
                    " FROM (" + binding_sql + ") bmobs"
                    " JOIN workspaces.workspace_mobs wm ON wm.mob_id = bmobs.mob_id"
                    " JOIN workspaces.workspaces w ON w.id = wm.workspace_id"
                )
            if agent_sql:
                # Agents have no direct FK to workspaces in the current
                # schema, so we approximate: if a bound agent's owner has
                # any deployed-workspace, that workspace is considered
                # affected. This over-counts in edge cases (user owns
                # multiple unrelated workspaces) but never under-counts —
                # which is the side to err on for a removal warning.
                subqueries.append(
                    "SELECT w.id AS workspace_id, w.user_id"
                    " FROM (" + agent_sql + ") bagents"
                    " JOIN agents.agents a ON a.id = bagents.agent_id"
                    " JOIN workspaces.workspaces w ON w.user_id = a.user_id"
                )

            affected_cte = " UNION ".join(subqueries) if subqueries else None

            if affected_cte:
                agg_q = text(
                    "WITH affected AS (" + affected_cte + ")"
                    " SELECT"
                    "   (SELECT COUNT(DISTINCT workspace_id) FROM affected) AS workspaces_using,"
                    "   (SELECT COUNT(DISTINCT sp.id) FROM affected a"
                    "      JOIN generator.system_proposals sp"
                    "        ON sp.workspace_id = a.workspace_id"
                    "       AND sp.status = 'deployed') AS connected_systems"
                )
                agg = await self._session.execute(agg_q, bind_params)
                agg_row = agg.mappings().first()
                if agg_row:
                    workspaces_using = int(agg_row.get("workspaces_using") or 0)
                    connected_systems = int(agg_row.get("connected_systems") or 0)

                # Raw mob/agent counts for the UI ("N mobs / M agents").
                if binding_sql:
                    r = await self._session.execute(
                        text("SELECT COUNT(*) FROM (" + binding_sql + ") b"),
                        bind_params,
                    )
                    mobs_using = int(r.scalar() or 0)
                if agent_sql:
                    r = await self._session.execute(
                        text("SELECT COUNT(*) FROM (" + agent_sql + ") b"),
                        bind_params,
                    )
                    agents_using = int(r.scalar() or 0)

                # Per-user breakdown: users who actually bind the resource
                # AND own a deployed system_proposal against the affected
                # workspace.
                by_user_q = text(
                    "WITH affected AS (" + affected_cte + ")"
                    " SELECT u.id AS user_id, u.display_name,"
                    "        COUNT(DISTINCT sp.id) AS system_count"
                    " FROM affected a"
                    " JOIN identity.users u ON u.id = a.user_id"
                    " JOIN generator.system_proposals sp"
                    "   ON sp.workspace_id = a.workspace_id"
                    "  AND sp.status = 'deployed'"
                    " GROUP BY u.id, u.display_name"
                    " ORDER BY system_count DESC"
                    " LIMIT 10"
                )
                by_user_rows = await self._session.execute(by_user_q, bind_params)
                by_user = [
                    {
                        "user_id": str(r["user_id"]),
                        "display_name": r["display_name"],
                        "system_count": int(r["system_count"]),
                    }
                    for r in by_user_rows.mappings()
                ]
        except Exception:
            logger.exception("impact aggregation failed")
        return {
            "resource_kind": resource_kind,
            "resource_ref": resource_ref,
            "resource_name": meta["name"],
            "impact": {
                "connected_systems": connected_systems,
                "connected_systems_by_user": by_user,
                "mobs_using": mobs_using,
                "agents_using": agents_using,
                "workspaces_using": workspaces_using,
            },
            "mitigation_options": list(MITIGATION_MODES),
            "recommended_mitigation": (
                "deprecate_with_window" if connected_systems > 0 else "remove_now"
            ),
        }

    async def _resolve_resource_meta(
        self,
        department: str,
        resource_kind: str,
        resource_ref: str,
    ) -> dict | None:
        """Return {name, match_uuid} where match_uuid is a proper UUID string
        we can bind against binding-table columns safely.
        """
        if resource_kind == "mcp_selection":
            r = await self._session.execute(
                text(
                    "SELECT ar.id::text AS match_uuid, ar.resource_name AS name"
                    " FROM governance.department_mcp_selections dms"
                    " JOIN governance.authorized_resources ar ON ar.id = dms.authorized_resource_id"
                    " WHERE dms.id = :id AND dms.department = :dept"
                ),
                {"id": resource_ref, "dept": department},
            )
        elif resource_kind == "skill_selection":
            r = await self._session.execute(
                text(
                    "SELECT s.id::text AS match_uuid, s.name AS name"
                    " FROM governance.department_skill_selections dss"
                    " JOIN skills.skills s ON s.id = dss.skill_id"
                    " WHERE dss.id = :id AND dss.department = :dept"
                ),
                {"id": resource_ref, "dept": department},
            )
        else:
            r = await self._session.execute(
                text(
                    "SELECT id::text AS match_uuid, display_name AS name"
                    " FROM governance.department_tools"
                    " WHERE id = :id AND department = :dept"
                ),
                {"id": resource_ref, "dept": department},
            )
        row = r.mappings().first()
        return dict(row) if row else None

    # ---------------------------------------------------------------- remove

    async def remove_resource(
        self,
        department: str,
        resource_kind: str,
        resource_ref: str,
        mitigation_mode: str,
        removed_by: str,
        deprecate_window_days: int | None = None,
    ) -> dict:
        """Remove a dept resource with the chosen mitigation strategy."""
        if mitigation_mode not in MITIGATION_MODES:
            raise ValueError(f"Unknown mitigation_mode: {mitigation_mode}")
        if resource_kind not in RESOURCE_KINDS:
            raise ValueError(f"Unknown resource_kind: {resource_kind}")

        impact = await self.tool_impact_report(department, resource_kind, resource_ref)

        if mitigation_mode == "notify_users_and_hold":
            # Caller is expected to dispatch notifications; we only record intent.
            await self._write_removal_audit(
                department, resource_kind, resource_ref, removed_by,
                mitigation_mode, deprecate_window_days, impact,
            )
            return {"status": "held", "impact": impact}

        # deprecate_with_window: same semantics across all three resource
        # kinds — flip status to 'deprecating', set deprecate_until, keep the
        # target live but tagged [DEPRECATING] so users see warnings.
        if mitigation_mode == "deprecate_with_window":
            days = max(1, deprecate_window_days or 7)
            table = {
                "dept_tool": "governance.department_tools",
                "mcp_selection": "governance.department_mcp_selections",
                "skill_selection": "governance.department_skill_selections",
            }[resource_kind]
            await self._session.execute(
                text(
                    f"UPDATE {table}"
                    " SET status = 'deprecating',"
                    "     deprecate_until = NOW() + (:days || ' days')::interval,"
                    "     updated_at = NOW()"
                    " WHERE id = :id AND department = :dept"
                ),
                {"id": resource_ref, "dept": department, "days": str(days)},
            )
            await self._session.commit()
            try:
                await self.sync_targets(department)
            except Exception:
                logger.exception("resync after deprecate failed")
            await self._write_removal_audit(
                department, resource_kind, resource_ref, removed_by,
                mitigation_mode, days, impact,
            )
            return {
                "status": "deprecating",
                "deprecate_until_days": days,
                "impact": impact,
            }

        # remove_now / replace_with → hard-remove row (or soft-remove for tools
        # to preserve approval history).
        if resource_kind == "mcp_selection":
            await self._session.execute(
                text("DELETE FROM governance.department_mcp_selections WHERE id = :id AND department = :dept"),
                {"id": resource_ref, "dept": department},
            )
        elif resource_kind == "skill_selection":
            await self._session.execute(
                text("DELETE FROM governance.department_skill_selections WHERE id = :id AND department = :dept"),
                {"id": resource_ref, "dept": department},
            )
        else:
            # L2: clear secret-bearing / resource-pointing fields so a stale
            # removed row can't leak a lambda_arn or credential config if
            # some future code path reads 'removed' tools.
            await self._session.execute(
                text(
                    "UPDATE governance.department_tools"
                    " SET status = 'removed',"
                    "     lambda_arn = NULL,"
                    "     lambda_source_s3_key = NULL,"
                    "     runtime_config = '{}'::jsonb,"
                    "     updated_at = NOW()"
                    " WHERE id = :id AND department = :dept"
                ),
                {"id": resource_ref, "dept": department},
            )

        await self._session.commit()

        try:
            await self.sync_targets(department)
        except Exception:
            logger.exception("resync after removal failed")

        await self._write_removal_audit(
            department, resource_kind, resource_ref, removed_by,
            mitigation_mode, deprecate_window_days, impact,
        )
        return {"status": "removed", "impact": impact}

    async def _write_removal_audit(
        self,
        department: str,
        resource_kind: str,
        resource_ref: str,
        removed_by: str,
        mitigation_mode: str,
        window_days: int | None,
        impact: dict,
    ) -> None:
        """Best-effort audit row. The removal is already committed by the
        caller, so a failure here must not rollback the removal — we just
        log and move on. Missing audit rows are noisy but acceptable.
        """
        import json as _json
        try:
            await self._session.execute(
                text(
                    "INSERT INTO governance.dept_tool_removal_audit"
                    " (department, resource_kind, resource_ref, resource_name,"
                    "  removed_by, mitigation_mode, deprecate_window_days,"
                    "  connected_systems_at_removal, impact_snapshot)"
                    " VALUES (:dept, :kind, :ref, :name, :by, :mode, :days, :cs,"
                    "         CAST(:snap AS jsonb))"
                ),
                {
                    "dept": department,
                    "kind": resource_kind,
                    "ref": resource_ref,
                    "name": impact.get("resource_name"),
                    "by": removed_by,
                    "mode": mitigation_mode,
                    "days": window_days,
                    "cs": impact["impact"]["connected_systems"],
                    "snap": _json.dumps(impact),
                },
            )
            await self._session.commit()
        except Exception:
            logger.exception(
                "removal audit write failed; removal already persisted "
                "(dept=%s kind=%s ref=%s)",
                department, resource_kind, resource_ref,
            )
            try:
                await self._session.rollback()
            except Exception:
                logger.debug("rollback after audit failure raised", exc_info=True)


# ------------------------------------------------------------------- helpers


def _sanitize_target_name(raw: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9-]", "-", raw).strip("-").lower()
    return clean[:48] or f"t-{uuid.uuid4().hex[:8]}"


def _hash_suffix(token: str, n: int = 8) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:n]


def _unique_target_name(prefix: str, pretty: str, uniq_token: str, max_len: int = 48) -> str:
    """Compose a gateway target name that truncates the pretty part but keeps
    a deterministic hash suffix so two entries with similar names can't collide.
    """
    suffix = _hash_suffix(uniq_token)
    # layout: <prefix>-<pretty-trunc>-<suffix> ; leave room for suffix+dashes
    head_budget = max_len - len(prefix) - 1 - len(suffix) - 1
    pretty_trunc = re.sub(r"[^a-zA-Z0-9-]", "-", pretty or "").strip("-").lower()
    pretty_trunc = pretty_trunc[: max(head_budget, 4)]
    return _sanitize_target_name(f"{prefix}-{pretty_trunc}-{suffix}")


def _advisory_lock_key(token: str) -> int:
    """Turn a string into a stable 63-bit int for pg_advisory_xact_lock."""
    h = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big", signed=False) & ((1 << 63) - 1)


def _credential_config(mode: str, cfg: dict[str, Any]) -> list[dict]:
    """Translate A2TW credential mode into AgentCore credential provider config.

    Kept minimal; the gateway client passes this through to bedrock-agentcore
    create_gateway_target. Modes map roughly to:
      - shared_service  → one credential provider, ApiKey/OAuth on dept scope
      - per_user_oauth  → WorkloadIdentity provider referencing user subject
      - per_user_secret → WorkloadIdentity with per-user secret ARN template
    """
    if mode == "shared_service":
        provider = {
            "credentialProviderType": "API_KEY",
            "credentialProvider": {"apiKeyCredentialProvider": cfg},
        }
    elif mode == "per_user_oauth":
        provider = {
            "credentialProviderType": "OAUTH",
            "credentialProvider": {"oauthCredentialProvider": cfg},
        }
    else:
        provider = {
            "credentialProviderType": "API_KEY",
            "credentialProvider": {"apiKeyCredentialProvider": cfg},
        }
    return [provider]
