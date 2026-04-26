"""Guardrail config CRUD using raw SQL on guardrails.guardrail_configs."""
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

class GuardrailService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_guardrail(self, owner_id: str, data: dict) -> dict:
        guardrail_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        # Pack all Bedrock policy configs into rules JSONB
        rules = _pack_rules(data)
        await self.session.execute(text(
            "INSERT INTO guardrails.guardrail_configs (id, owner_id, name, scope_type, rules, is_mandatory, created_at, updated_at)"
            " VALUES (:id, :owner_id, :name, :scope_type, :rules, :is_mandatory, :created_at, :updated_at)"
        ), {
            "id": guardrail_id, "owner_id": owner_id, "name": data["name"],
            "scope_type": data.get("scope_type", "input"), "rules": json.dumps(rules),
            "is_mandatory": data.get("is_mandatory", False), "created_at": now, "updated_at": now,
        })
        await self.session.commit()
        return await self.get_guardrail(guardrail_id)

    async def list_guardrails(self, owner_id: str, role_level: int = 2) -> list[dict]:
        base = (
            "SELECT gc.id, gc.owner_id, gc.name, gc.scope_type, gc.rules, gc.is_mandatory,"
            " gc.created_at, gc.updated_at,"
            " bm.bedrock_guardrail_id, bm.bedrock_version, bm.synced_at"
            " FROM guardrails.guardrail_configs gc"
            " LEFT JOIN harness.bedrock_guardrail_mappings bm ON bm.a2tw_guardrail_id = gc.id"
        )
        if role_level <= 0:
            # Global admin sees all guardrails (synced and unsynced)
            result = await self.session.execute(text(
                base + " ORDER BY gc.is_mandatory DESC, gc.created_at DESC"
            ))
        else:
            # Dept admins and users only see guardrails synced to Bedrock (effective)
            result = await self.session.execute(text(
                base + " WHERE bm.bedrock_guardrail_id IS NOT NULL"
                " AND (gc.is_mandatory = TRUE OR gc.owner_id = :owner_id)"
                " ORDER BY gc.is_mandatory DESC, gc.created_at DESC"
            ), {"owner_id": owner_id})
        return [_unpack_guardrail(r) for r in result.mappings()]

    async def get_guardrail(
        self,
        guardrail_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict | None:
        q = (
            "SELECT gc.id, gc.owner_id, gc.name, gc.scope_type, gc.rules, gc.is_mandatory,"
            " gc.created_at, gc.updated_at,"
            " bm.bedrock_guardrail_id, bm.bedrock_version, bm.synced_at"
            " FROM guardrails.guardrail_configs gc"
            " LEFT JOIN harness.bedrock_guardrail_mappings bm ON bm.a2tw_guardrail_id = gc.id"
            " WHERE gc.id = :id"
        )
        params: dict = {"id": guardrail_id}
        if role_level is not None and role_level > 0:
            # Non-superadmin users can only see synced guardrails
            q += " AND bm.bedrock_guardrail_id IS NOT NULL"
        if user_id is not None and role_level is not None and role_level > 1:
            q += " AND (gc.is_mandatory = TRUE OR gc.owner_id = :owner_id)"
            params["owner_id"] = user_id
        result = await self.session.execute(text(q), params)
        r = result.mappings().first()
        if not r:
            return None
        return _unpack_guardrail(r)

    async def update_guardrail(
        self,
        guardrail_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
        **kwargs,
    ) -> dict | None:
        # Verify ownership before updating
        if user_id is not None and role_level is not None and role_level > 1:
            from a2tw_common.ownership import verify_ownership
            await verify_ownership(
                self.session,
                table="guardrails.guardrail_configs",
                id_column="id",
                resource_id=guardrail_id,
                user_id=user_id,
                role_level=role_level,
                owner_column="owner_id",
            )

        existing = await self.get_guardrail(guardrail_id)
        if not existing:
            return None
        updates = {k: v for k, v in kwargs.items() if v is not None}
        if not updates:
            return existing

        # Pack Bedrock policy fields into rules JSONB
        current_rules = dict(existing.get("rules", {}))
        policy_update = False
        for key in BEDROCK_POLICY_KEYS:
            if key in updates:
                current_rules[key] = updates.pop(key)
                policy_update = True
        if "description" in updates:
            current_rules["description"] = updates.pop("description")
            policy_update = True
        if policy_update:
            updates["rules"] = current_rules

        set_clauses = []
        params: dict[str, Any] = {"id": guardrail_id, "updated_at": datetime.now(timezone.utc)}
        for key, value in updates.items():
            if key == "rules":
                params[key] = json.dumps(value)
            else:
                params[key] = value
            set_clauses.append(f"{key} = :{key}")
        set_clauses.append("updated_at = :updated_at")
        await self.session.execute(text(
            f"UPDATE guardrails.guardrail_configs SET {', '.join(set_clauses)} WHERE id = :id"
        ), params)
        await self.session.commit()
        return await self.get_guardrail(guardrail_id)

    async def delete_guardrail(
        self,
        guardrail_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> bool:
        q = "DELETE FROM guardrails.guardrail_configs WHERE id = :id"
        params: dict = {"id": guardrail_id}
        if user_id is not None and role_level is not None and role_level > 1:
            q += " AND owner_id = :owner_id"
            params["owner_id"] = user_id
        result = await self.session.execute(text(q), params)
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # Agent-Guardrail Bindings
    # ------------------------------------------------------------------

    async def bind_to_agent(self, guardrail_id: str, agent_id: str) -> bool:
        await self.session.execute(text(
            "INSERT INTO guardrails.agent_guardrail_bindings (agent_id, guardrail_id)"
            " VALUES (:aid, :gid) ON CONFLICT DO NOTHING"
        ), {"aid": agent_id, "gid": guardrail_id})
        await self.session.commit()
        return True

    async def unbind_from_agent(self, guardrail_id: str, agent_id: str) -> bool:
        result = await self.session.execute(text(
            "DELETE FROM guardrails.agent_guardrail_bindings"
            " WHERE agent_id = :aid AND guardrail_id = :gid"
        ), {"aid": agent_id, "gid": guardrail_id})
        await self.session.commit()
        return result.rowcount > 0

    async def get_agent_guardrails(self, agent_id: str) -> list[dict]:
        result = await self.session.execute(text(
            "SELECT gc.id, gc.name, gc.scope_type, gc.is_mandatory, agb.bound_at"
            " FROM guardrails.agent_guardrail_bindings agb"
            " JOIN guardrails.guardrail_configs gc ON agb.guardrail_id = gc.id"
            " WHERE agb.agent_id = :aid"
            " ORDER BY agb.bound_at"
        ), {"aid": agent_id})
        return [
            {
                "guardrail_id": str(r["id"]),
                "name": r["name"],
                "scope_type": r["scope_type"],
                "is_mandatory": r["is_mandatory"],
                "bound_at": r["bound_at"].isoformat() if r["bound_at"] else "",
            }
            for r in result.mappings()
        ]

    # ------------------------------------------------------------------
    # Violation Recording
    # ------------------------------------------------------------------

    async def record_violation(
        self,
        guardrail_id: str,
        agent_id: str | None,
        scope_type: str,
        violation_detail: dict[str, Any],
    ) -> str:
        """Persist a guardrail violation to the database. Returns violation ID."""
        vid = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        await self.session.execute(text(
            "INSERT INTO guardrails.guardrail_violations"
            " (id, guardrail_id, agent_id, scope_type, violation_detail, occurred_at, created_at)"
            " VALUES (:id, :gid, :aid, :scope, :detail, :occurred, :created)"
        ), {
            "id": vid, "gid": guardrail_id, "aid": agent_id,
            "scope": scope_type, "detail": json.dumps(violation_detail),
            "occurred": now, "created": now,
        })
        await self.session.commit()
        logger.info("Recorded guardrail violation: id=%s guardrail=%s", vid, guardrail_id)
        return vid

    async def list_violations(
        self,
        guardrail_id: str | None = None,
        agent_id: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """List violations, optionally filtered by guardrail or agent."""
        conditions = []
        params: dict[str, Any] = {"limit": limit}
        if guardrail_id:
            conditions.append("guardrail_id = :gid")
            params["gid"] = guardrail_id
        if agent_id:
            conditions.append("agent_id = :aid")
            params["aid"] = agent_id

        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        result = await self.session.execute(text(
            f"SELECT id, guardrail_id, agent_id, scope_type, violation_detail, occurred_at"
            f" FROM guardrails.guardrail_violations{where}"
            f" ORDER BY occurred_at DESC LIMIT :limit"
        ), params)
        return [
            {
                "id": str(r["id"]),
                "guardrail_id": str(r["guardrail_id"]),
                "agent_id": str(r["agent_id"]) if r["agent_id"] else None,
                "scope_type": r["scope_type"],
                "violation_detail": r["violation_detail"] if isinstance(r["violation_detail"], dict)
                    else json.loads(r["violation_detail"]),
                "occurred_at": r["occurred_at"],
            }
            for r in result.mappings()
        ]

    # ------------------------------------------------------------------
    # Mandatory (org-level) Guardrails
    # ------------------------------------------------------------------

    async def get_mandatory_guardrails(self, role_level: int = 2) -> list[dict]:
        """Get all organization-level mandatory guardrails.

        For non-superadmin users, only returns guardrails synced to Bedrock.
        """
        q = (
            "SELECT gc.id, gc.owner_id, gc.name, gc.scope_type, gc.rules, gc.is_mandatory,"
            " gc.created_at, gc.updated_at,"
            " bm.bedrock_guardrail_id, bm.bedrock_version, bm.synced_at"
            " FROM guardrails.guardrail_configs gc"
            " LEFT JOIN harness.bedrock_guardrail_mappings bm ON bm.a2tw_guardrail_id = gc.id"
            " WHERE gc.is_mandatory = TRUE"
        )
        if role_level > 0:
            q += " AND bm.bedrock_guardrail_id IS NOT NULL"
        q += " ORDER BY gc.created_at"
        result = await self.session.execute(text(q))
        return [_unpack_guardrail(r) for r in result.mappings()]

    # ------------------------------------------------------------------
    # Bedrock Sync
    # ------------------------------------------------------------------

    async def sync_to_bedrock(self, guardrail_id: str) -> dict:
        """Sync a guardrail to AWS Bedrock. Creates or updates using boto3 directly."""
        import re
        import asyncio
        import boto3
        from botocore.config import Config as BotoConfig
        from app.config import settings

        guardrail = await self.get_guardrail(guardrail_id)
        if not guardrail:
            raise ValueError("Guardrail not found")

        rules = guardrail.get("rules", {})
        bedrock_name = re.sub(r'[^0-9a-zA-Z_-]', '_', guardrail["name"])[:50]

        # Build boto3 create_guardrail params with correct API names
        params: dict[str, Any] = {
            "name": bedrock_name,
            "description": guardrail.get("description", "") or f"Synced from A2TW: {guardrail['name']}",
            "blockedInputMessaging": "This request has been blocked by a safety guardrail.",
            "blockedOutputsMessaging": "This response has been blocked by a safety guardrail.",
        }

        if rules.get("content_filters"):
            params["contentPolicyConfig"] = {
                "filtersConfig": [
                    {
                        "type": f["type"],
                        "inputStrength": f.get("input_strength", "MEDIUM"),
                        # PROMPT_ATTACK output strength must be NONE per Bedrock API
                        "outputStrength": "NONE" if f["type"] == "PROMPT_ATTACK" else f.get("output_strength", "MEDIUM"),
                    }
                    for f in rules["content_filters"]
                ]
            }
        if rules.get("denied_topics"):
            topics = []
            for t in rules["denied_topics"]:
                if not t.get("name") or not t.get("definition"):
                    continue
                topic_name = re.sub(r'[^0-9a-zA-Z_ !?.-]', '_', t["name"])[:100]
                topic_def = t["definition"][:200]
                examples = [str(e)[:100] for e in (t.get("examples") or [])[:5]]
                topics.append({"name": topic_name, "definition": topic_def, "examples": examples, "type": "DENY"})
            if topics:
                params["topicPolicyConfig"] = {"topicsConfig": topics}
        if rules.get("sensitive_info_filters"):
            pii = rules["sensitive_info_filters"].get("pii_entities", [])
            if pii:
                params["sensitiveInformationPolicyConfig"] = {
                    "piiEntitiesConfig": [{"type": e["type"], "action": e.get("action", "ANONYMIZE")} for e in pii]
                }
        if rules.get("word_filters"):
            wf = rules["word_filters"]
            wpc: dict[str, Any] = {}
            if wf.get("managed_word_lists"):
                wpc["managedWordListsConfig"] = [{"type": w} for w in wf["managed_word_lists"]]
            if wf.get("custom_words"):
                wpc["wordsConfig"] = [{"text": w} for w in wf["custom_words"]]
            if wpc:
                params["wordPolicyConfig"] = wpc

        # Bedrock requires at least one policy
        has_policy = any(k in params for k in ["contentPolicyConfig", "topicPolicyConfig", "sensitiveInformationPolicyConfig", "wordPolicyConfig"])
        if not has_policy:
            params["contentPolicyConfig"] = {
                "filtersConfig": [{"type": "PROMPT_ATTACK", "inputStrength": "HIGH", "outputStrength": "NONE"}]
            }

        loop = asyncio.get_running_loop()
        bedrock = boto3.client("bedrock", region_name=settings.bedrock_region, config=BotoConfig(retries={"max_attempts": 2}))

        existing_bedrock_id = guardrail.get("bedrock_guardrail_id")

        if existing_bedrock_id:
            update_params = {k: v for k, v in params.items()}
            update_params["guardrailIdentifier"] = existing_bedrock_id
            await loop.run_in_executor(None, lambda: bedrock.update_guardrail(**update_params))
            resp = await loop.run_in_executor(None, lambda: bedrock.create_guardrail_version(guardrailIdentifier=existing_bedrock_id, description="Synced from A2TW"))
            version = resp.get("version", "1")
        else:
            resp = await loop.run_in_executor(None, lambda: bedrock.create_guardrail(**params))
            existing_bedrock_id = resp["guardrailId"]
            resp2 = await loop.run_in_executor(None, lambda: bedrock.create_guardrail_version(guardrailIdentifier=existing_bedrock_id, description="Initial sync"))
            version = resp2.get("version", "1")

        # Upsert mapping
        now = datetime.now(timezone.utc)
        await self.session.execute(text(
            "INSERT INTO harness.bedrock_guardrail_mappings (a2tw_guardrail_id, bedrock_guardrail_id, bedrock_version, synced_at)"
            " VALUES (:aid, :bid, :ver, :now)"
            " ON CONFLICT (a2tw_guardrail_id) DO UPDATE SET"
            " bedrock_guardrail_id = :bid, bedrock_version = :ver, synced_at = :now"
        ), {"aid": guardrail_id, "bid": existing_bedrock_id, "ver": version, "now": now})
        await self.session.commit()

        return await self.get_guardrail(guardrail_id)


# ── Helpers ────────────────────────────────────────────────────────

BEDROCK_POLICY_KEYS = ["content_filters", "denied_topics", "word_filters", "sensitive_info_filters", "contextual_grounding"]


def _pack_rules(data: dict) -> dict:
    """Pack structured Bedrock policy fields into a single rules dict."""
    rules = dict(data.get("rules", {})) if "rules" in data else {}
    for key in BEDROCK_POLICY_KEYS:
        val = data.get(key)
        if val is not None:
            if hasattr(val, "model_dump"):
                rules[key] = val.model_dump()
            elif isinstance(val, list):
                rules[key] = [v.model_dump() if hasattr(v, "model_dump") else v for v in val]
            else:
                rules[key] = val
    if data.get("description"):
        rules["description"] = data["description"]
    return rules


def _unpack_guardrail(r) -> dict:
    """Convert a DB row (with optional Bedrock mapping join) to response dict."""
    rules = r["rules"] if isinstance(r["rules"], dict) else json.loads(r["rules"])
    synced_at = r.get("synced_at")
    bedrock_id = r.get("bedrock_guardrail_id")

    return {
        "id": str(r["id"]),
        "owner_id": str(r["owner_id"]),
        "name": r["name"],
        "scope_type": r["scope_type"],
        "is_mandatory": r["is_mandatory"],
        "description": rules.get("description", ""),
        "rules": rules,
        # Structured fields extracted from rules
        "content_filters": rules.get("content_filters"),
        "denied_topics": rules.get("denied_topics"),
        "word_filters": rules.get("word_filters"),
        "sensitive_info_filters": rules.get("sensitive_info_filters"),
        "contextual_grounding": rules.get("contextual_grounding"),
        # Bedrock sync info
        "bedrock_guardrail_id": str(bedrock_id) if bedrock_id else None,
        "bedrock_version": str(r.get("bedrock_version")) if r.get("bedrock_version") else None,
        "sync_status": "synced" if bedrock_id else None,
        "last_synced_at": synced_at.isoformat() if synced_at else None,
        # Timestamps
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }
