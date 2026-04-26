"""Tool Coding Agent routes — dept-admin workstation.

All routes require dept-admin scope and verify the target tool belongs to the
admin's department. The session → tool → owner → user.department chain is the
authorization spine.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dept_scope import assert_owner_dept_scope
from a2tw_common.dependencies import require_dept_admin
from app.dependencies import get_session
from app.services import coding_agent_engine as engine
from app.services.coding_agent_engine import CodingAgentError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tool-coder", tags=["tool-coder"])


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


class SessionCreateBody(BaseModel):
    tool_id: str = Field(..., description="tools.tools row this session edits")


class MessageBody(BaseModel):
    content: str = Field(..., min_length=1, max_length=32000)
    model_id: str | None = None


class FileWriteBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=256)
    content: str = Field(..., max_length=524288)  # 512 KB


class CommitBody(BaseModel):
    runtime: str = Field(..., description="python3.12 | nodejs20.x | ...")
    handler: str = Field(..., min_length=1, max_length=255, description="e.g. handler.handler")
    source: str = Field(..., description="coding_agent | manual_edit | zip_upload")
    version_id: str | None = None


# ---------------------------------------------------------------------------
# Helpers: dept scoping via tool ownership
# ---------------------------------------------------------------------------


async def _assert_tool_dept_scope(
    session: AsyncSession, admin: dict, tool_id: str
) -> None:
    """Confirm the admin can touch this tool based on tool_owner.department."""
    await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT u.department"
            " FROM tools.tools t"
            " JOIN identity.users u ON u.id = t.owner_id"
            " WHERE t.id = :tid"
        ),
        params={"tid": tool_id},
        not_found_detail="Tool not found",
        forbidden_detail="Not permitted for this department's tools",
    )


async def _assert_session_dept_scope(
    session: AsyncSession, admin: dict, session_id: str
) -> dict:
    """Confirm scope + return the session row (includes tool_id + department)."""
    return await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT cs.id, cs.tool_id, u.department"
            " FROM tools.tool_coding_sessions cs"
            " JOIN tools.tools t ON t.id = cs.tool_id"
            " JOIN identity.users u ON u.id = t.owner_id"
            " WHERE cs.id = :sid"
        ),
        params={"sid": session_id},
        not_found_detail="Coding session not found",
        forbidden_detail="Not permitted for this session",
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/sessions", status_code=201)
async def create_coding_session(
    body: SessionCreateBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    await _assert_tool_dept_scope(session, admin, body.tool_id)
    try:
        return await engine.create_session(session, tool_id=body.tool_id, created_by=admin["id"])
    except CodingAgentError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/sessions/{session_id}")
async def get_coding_session(
    session_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    await _assert_session_dept_scope(session, admin, session_id)
    result = await engine.get_session(session, session_id)
    if not result:
        raise HTTPException(status_code=404, detail="Coding session not found")
    return result


@router.get("/sessions/{session_id}/messages")
async def list_coding_messages(
    session_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    await _assert_session_dept_scope(session, admin, session_id)
    return await engine.list_messages(session, session_id)


@router.post("/sessions/{session_id}/stream")
async def stream_coding_message(
    session_id: str,
    body: MessageBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """SSE streaming endpoint for the coding agent."""
    await _assert_session_dept_scope(session, admin, session_id)

    async def event_generator():
        async for chunk in engine.stream_message(
            session, session_id=session_id, content=body.content, model_id=body.model_id
        ):
            event_type = chunk.get("event", "chunk")
            data = chunk.get("data", "")
            if event_type == "chunk":
                yield f"event: chunk\ndata: {json.dumps(data)}\n\n"
            else:
                yield f"event: {event_type}\ndata: {data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.patch("/sessions/{session_id}/files")
async def write_coding_file(
    session_id: str,
    body: FileWriteBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Monaco save path — writes a single file to the workspace."""
    await _assert_session_dept_scope(session, admin, session_id)
    try:
        return await engine.write_file(
            session, session_id=session_id, path=body.path, content=body.content
        )
    except (CodingAgentError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/sessions/{session_id}/upload-zip", status_code=201)
async def upload_coding_zip(
    session_id: str,
    file: UploadFile = File(...),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Pre-verified zip upload. Replaces the entire workspace."""
    await _assert_session_dept_scope(session, admin, session_id)
    # Hard-cap here too in case body reader fills memory.
    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="zip exceeds 50 MB")
    try:
        return await engine.upload_zip(session, session_id=session_id, zip_bytes=data)
    except CodingAgentError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/sessions/{session_id}/commit", status_code=201)
async def commit_coding_session(
    session_id: str,
    body: CommitBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Snapshot the workspace → tools.tool_code_artifacts."""
    await _assert_session_dept_scope(session, admin, session_id)
    try:
        return await engine.commit_artifact(
            session,
            session_id=session_id,
            runtime=body.runtime,
            handler=body.handler,
            source=body.source,
            uploaded_by=admin["id"],
            version_id=body.version_id,
        )
    except CodingAgentError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
