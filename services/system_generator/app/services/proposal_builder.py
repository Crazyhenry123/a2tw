"""Proposal extraction and persistence.

ProposalV2 is the canonical contract. The JSONB ``architecture`` column on
``generator.system_proposals`` stores the full ProposalV2 dict (including
``agents``, ``topology``, ``runtime_config``, ``policies``). The sibling
``orchestration_plan`` / ``resource_estimate`` columns remain populated with
projections for backward-compatible consumers (legacy UI, Phase-2 builder).

Legacy v1-shaped proposals emitted by older Expert Agent prompts are
transparently upgraded via ``v1_to_v2`` before being persisted.
"""
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.proposals import ProposalV2, is_v2_payload, v1_to_v2


def extract_proposal(text_content: str) -> dict | None:
    """Parse ```proposal blocks from assistant response."""
    pattern = r"```proposal\s*\n(.*?)\n```"
    match = re.search(pattern, text_content, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _to_v2(
    proposal_data: dict,
    *,
    proposal_id: str,
    workspace_id: str,
    session_id: str,
    version: int,
) -> ProposalV2:
    """Coerce either a v2 payload or a v1 payload into a validated ProposalV2."""
    if is_v2_payload(proposal_data):
        # Authoritative v2 path — trust the agent but backfill the wrapper fields.
        payload = dict(proposal_data)
        payload.setdefault("id", proposal_id)
        payload.setdefault("workspace_id", workspace_id)
        payload.setdefault("session_id", session_id)
        payload.setdefault("version", version)
        payload.setdefault("status", "draft")
        return ProposalV2.model_validate(payload)
    return v1_to_v2(
        proposal_data,
        proposal_id=proposal_id,
        workspace_id=workspace_id,
        session_id=session_id,
        version=version,
    )


def _projected_orchestration(v2: ProposalV2) -> dict:
    """v1-compatible orchestration_plan projection for legacy readers."""
    return {
        "entry_point": v2.topology.entry_agent,
        "flow": list(v2.topology.connections),
        "max_iterations": 5,
    }


def _load_architecture(raw: Any) -> dict:
    """Decode the JSONB architecture column."""
    if raw is None:
        return {}
    return raw if isinstance(raw, dict) else json.loads(raw)


def _hydrate_row(row: dict) -> dict:
    """Return an API-friendly dict from a DB row, preserving v2 fields."""
    architecture = _load_architecture(row.get("architecture"))
    orchestration_plan = row.get("orchestration_plan") if isinstance(row.get("orchestration_plan"), dict) else (
        json.loads(row["orchestration_plan"]) if row.get("orchestration_plan") else {}
    )
    resource_estimate = row.get("resource_estimate") if isinstance(row.get("resource_estimate"), dict) else (
        json.loads(row["resource_estimate"]) if row.get("resource_estimate") else {}
    )
    return {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "session_id": str(row["session_id"]),
        "version": row["version"],
        "system_type": row["system_type"],
        "architecture": architecture,
        "orchestration_plan": orchestration_plan,
        "resource_estimate": resource_estimate,
        "status": row["status"],
        "created_at": row["created_at"],
        "confirmed_at": row.get("confirmed_at"),
    }


async def create_proposal(session: AsyncSession, workspace_id: str, session_id: str, proposal_data: dict) -> dict:
    """INSERT a new system proposal into generator.system_proposals.

    Always stores the ProposalV2 dict in the ``architecture`` JSONB column.
    """
    proposal_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    # Determine version by counting existing proposals for this session
    result = await session.execute(text(
        "SELECT COUNT(*) as cnt FROM generator.system_proposals WHERE session_id = :session_id"
    ), {"session_id": session_id})
    row = result.mappings().first()
    version = (row["cnt"] if row else 0) + 1

    v2 = _to_v2(
        proposal_data,
        proposal_id=proposal_id,
        workspace_id=workspace_id,
        session_id=session_id,
        version=version,
    )

    # Keep legacy enum-constrained `system_type` column sane. The enum has
    # 3 values; store a well-known value there and keep the rich string
    # inside the v2 payload itself.
    enum_system_type = proposal_data.get("enum_system_type") or _infer_enum_system_type(v2)

    architecture_payload = v2.model_dump(mode="json")
    orchestration_payload = _projected_orchestration(v2)
    resource_estimate_payload = dict(v2.resource_estimate or {})

    await session.execute(text(
        "INSERT INTO generator.system_proposals"
        " (id, workspace_id, session_id, version, system_type, architecture, orchestration_plan, resource_estimate, status, created_at)"
        " VALUES (:id, :workspace_id, :session_id, :version, CAST(:system_type AS generator.system_type),"
        " CAST(:architecture AS jsonb), CAST(:orchestration_plan AS jsonb),"
        " CAST(:resource_estimate AS jsonb), CAST(:status AS generator.proposal_status), :created_at)"
    ), {
        "id": proposal_id, "workspace_id": workspace_id, "session_id": session_id,
        "version": version,
        "system_type": enum_system_type,
        "architecture": json.dumps(architecture_payload),
        "orchestration_plan": json.dumps(orchestration_payload),
        "resource_estimate": json.dumps(resource_estimate_payload),
        "status": "draft", "created_at": now,
    })
    await session.commit()

    return {
        "id": proposal_id, "workspace_id": workspace_id, "session_id": session_id,
        "version": version, "system_type": enum_system_type,
        "architecture": architecture_payload,
        "orchestration_plan": orchestration_payload,
        "resource_estimate": resource_estimate_payload,
        "status": "draft", "created_at": now, "confirmed_at": None,
    }


def _infer_enum_system_type(v2: ProposalV2) -> str:
    """Collapse the free-form v2 system_type string onto the legacy enum."""
    st = (v2.system_type or "").lower()
    if "workflow" in st:
        return "workflow"
    if "hybrid" in st:
        return "hybrid"
    return "multi_agent"


async def confirm_proposal(session: AsyncSession, proposal_id: str) -> dict | None:
    """UPDATE status to 'confirmed' for a given proposal."""
    now = datetime.now(timezone.utc)
    result = await session.execute(text(
        "UPDATE generator.system_proposals SET status = 'confirmed', confirmed_at = :now"
        " WHERE id = :id AND status = 'draft'"
    ), {"id": proposal_id, "now": now})
    await session.commit()
    if result.rowcount == 0:
        return None

    # Fetch and return updated record
    result = await session.execute(text(
        "SELECT id, workspace_id, session_id, version, system_type, architecture,"
        " orchestration_plan, resource_estimate, status, created_at, confirmed_at"
        " FROM generator.system_proposals WHERE id = :id"
    ), {"id": proposal_id})
    row = result.mappings().first()
    if not row:
        return None
    return _hydrate_row(dict(row))


async def fetch_proposal(session: AsyncSession, proposal_id: str) -> dict | None:
    """Fetch a proposal row and hydrate the ProposalV2 dict from architecture column."""
    result = await session.execute(text(
        "SELECT id, workspace_id, session_id, version, system_type, architecture,"
        " orchestration_plan, resource_estimate, status, created_at, confirmed_at"
        " FROM generator.system_proposals WHERE id = :id"
    ), {"id": proposal_id})
    row = result.mappings().first()
    if not row:
        return None
    return _hydrate_row(dict(row))


def load_v2_from_row(row: dict) -> ProposalV2 | None:
    """Parse a ProposalV2 from an API dict (as returned by ``_hydrate_row``)."""
    architecture = row.get("architecture") or {}
    if not is_v2_payload(architecture):
        # Legacy row — upgrade on read.
        try:
            return v1_to_v2(
                architecture,
                proposal_id=row["id"],
                workspace_id=row["workspace_id"],
                session_id=row["session_id"],
                version=row.get("version", 1),
            )
        except Exception:
            return None
    try:
        return ProposalV2.model_validate(architecture)
    except Exception:
        return None
