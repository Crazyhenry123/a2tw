"""Tool Coding Agent engine — dept-admin authoring of Lambda-backed tools.

Distinct from the Expert Agent: this one writes code into a per-session S3
workspace, can be driven by NLP (chat) or by manual Monaco edits, and can
accept a full zip upload. It commits artifacts to ``tools.tool_code_artifacts``
once the dept admin says "ship it" — downstream Phase 4 picks up the artifact
and runs CodeBuild.

Session lifecycle:
  1. dept admin POSTs ``/tool-coder/sessions`` with a ``tool_id`` → we create
     a row in ``tools.tool_coding_sessions`` and allocate an S3 workspace
     ``s3://{bucket}/tool-coder/{session_id}/``.
  2. dept admin streams chat via SSE — Claude uses the CODING_AGENT_TOOLS to
     read/write files in that S3 workspace.
  3. OR dept admin PUTs a single file via Monaco (``PATCH /sessions/{id}/files``).
  4. OR dept admin uploads a zip (``POST /sessions/{id}/upload-zip``).
  5. When ready, dept admin commits the workspace to a
     ``tools.tool_code_artifacts`` row (``POST /sessions/{id}/commit``).
     Phase 4's CodeBuild picks up from there.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import re
import uuid
import zipfile
from typing import AsyncGenerator

import boto3
from botocore.config import Config
from sqlalchemy import text

from a2tw_common.aws_arn_guard import sanitize_aws_error
from sqlalchemy.ext.asyncio import AsyncSession
from strands import Agent
from strands.agent.conversation_manager import SlidingWindowConversationManager

from app.config import settings
from app.services.bedrock_client import create_model
from app.services.coding_agent_tools import (
    CODING_AGENT_TOOLS,
    MAX_FILE_BYTES,
    MAX_WORKSPACE_FILES,
    set_workspace_context,
    validate_workspace_path,
    workspace_s3_key,
)

logger = logging.getLogger(__name__)

# Lambda unzipped code size limit is 250 MiB. Use the binary value everywhere
# so the engine cap and the DB CHECK constraint align exactly.
MAX_ARTIFACT_BYTES = 250 * 1024 * 1024  # 262144000

# Per-entry zip decompression ratio: compressed files that expand > 200× raise
# suspicion. Defends against zip bombs even within our aggregate-size cap.
MAX_ZIP_DECOMPRESSION_RATIO = 200

# Lambda handler must be `<module>.<func>` (dots in module path allowed).
# Reject anything else so it can't be used for injection downstream.
_LAMBDA_HANDLER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,254}\.[A-Za-z0-9_]+$")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

CODING_AGENT_SYSTEM_PROMPT = """You are the Tool Coding Agent, helping a department admin build AWS Lambda-backed tools.

You have a private S3 workspace for this session. Use the available tools to:
  * list_files — see what's in the workspace
  * read_file — inspect a file
  * write_file — create or overwrite a file (prefer minimal surgical edits)
  * delete_file — remove a file
  * run_static_check — verify Python syntax before finishing

Target runtimes: python3.11/3.12/3.13 or nodejs20.x/22.x. The dept admin will
supply the runtime at commit time. Keep handlers pure, idempotent, and log to
stdout/stderr only (no file writes). For Python, the entry signature is:

    def handler(event, context):  # AWS Lambda conventions
        return {"ok": True, ...}

If you need dependencies, add them to ``requirements.txt`` (Python) or
``package.json`` (Node) — CodeBuild will install them before zipping.

Workspace caps: 512 KB per file, 200 files per workspace. Stay well under both.
Keep secrets out of code — instruct the dept admin to use Secrets Manager/
Parameter Store ARNs via Lambda env vars.

When finished, tell the admin to click **Commit** to snapshot the workspace.
"""

SUPPORTED_RUNTIMES = {
    "python3.11", "python3.12", "python3.13", "nodejs20.x", "nodejs22.x",
}


# ---------------------------------------------------------------------------
# S3 workspace helpers
# ---------------------------------------------------------------------------


def _tool_coder_bucket() -> str:
    """Resolve the bucket that holds per-session workspaces.

    Reads ``settings.tool_coder_bucket``. In dev this can be a shared bucket
    (e.g. ``a2tw-dev-source-<account>``) — per-session prefix keeps isolation.
    Falls back to ``deployment_artifacts_bucket`` so dev only needs one bucket.
    """
    return (settings.tool_coder_bucket or settings.deployment_artifacts_bucket or "").strip()


def _workspace_prefix_for(session_id: str) -> str:
    return f"tool-coder/{session_id}"


def _s3_client():
    return boto3.client(
        "s3",
        region_name=settings.bedrock_region,
        config=Config(retries={"max_attempts": 3, "mode": "adaptive"}),
    )


async def _s3_run(fn, *args, **kwargs):
    """Run a blocking boto3 call on the default executor to avoid stalling
    the uvicorn event loop. All S3 I/O in this module goes through here.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))


# ---------------------------------------------------------------------------
# Session CRUD
# ---------------------------------------------------------------------------


async def create_session(
    db: AsyncSession, *, tool_id: str, created_by: str
) -> dict:
    """Create a new coding session row + allocate its S3 workspace prefix.

    Fresh sessions start empty; the dept admin either chats, edits, or uploads.
    """
    bucket = _tool_coder_bucket()
    if not bucket:
        raise CodingAgentError(
            "tool_coder_bucket not configured; set A2TW_TOOL_CODER_BUCKET "
            "(or A2TW_DEPLOYMENT_ARTIFACTS_BUCKET) on the system-generator service"
        )

    session_id = str(uuid.uuid4())
    prefix = _workspace_prefix_for(session_id)

    await db.execute(
        text(
            "INSERT INTO tools.tool_coding_sessions"
            " (id, tool_id, created_by, status,"
            "  workspace_s3_bucket, workspace_s3_prefix)"
            " VALUES (:id, :tid, :cb, 'active', :bkt, :px)"
        ),
        {"id": session_id, "tid": tool_id, "cb": created_by, "bkt": bucket, "px": prefix},
    )
    await db.commit()
    return {
        "id": session_id,
        "tool_id": tool_id,
        "status": "active",
        "workspace_s3_bucket": bucket,
        "workspace_s3_prefix": prefix,
    }


async def get_session(db: AsyncSession, session_id: str) -> dict | None:
    row = (
        await db.execute(
            text(
                "SELECT id, tool_id, created_by, status,"
                " workspace_s3_bucket, workspace_s3_prefix, committed_artifact_id,"
                " last_message_at, created_at, updated_at"
                " FROM tools.tool_coding_sessions WHERE id = :id"
            ),
            {"id": session_id},
        )
    ).mappings().first()
    if not row:
        return None
    return {
        "id": str(row["id"]),
        "tool_id": str(row["tool_id"]),
        "created_by": str(row["created_by"]),
        "status": row["status"],
        "workspace_s3_bucket": row["workspace_s3_bucket"],
        "workspace_s3_prefix": row["workspace_s3_prefix"],
        "committed_artifact_id": str(row["committed_artifact_id"]) if row["committed_artifact_id"] else None,
        "last_message_at": row["last_message_at"].isoformat() if row["last_message_at"] else None,
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


async def list_messages(db: AsyncSession, session_id: str) -> list[dict]:
    rows = (
        await db.execute(
            text(
                "SELECT id, role, content, tool_use_id, input_tokens, output_tokens, created_at"
                " FROM tools.tool_coding_messages"
                " WHERE session_id = :sid ORDER BY created_at ASC"
            ),
            {"sid": session_id},
        )
    ).mappings().all()
    return [
        {
            "id": str(r["id"]),
            "role": r["role"],
            "content": r["content"],
            "tool_use_id": r["tool_use_id"],
            "input_tokens": r["input_tokens"],
            "output_tokens": r["output_tokens"],
            "created_at": r["created_at"].isoformat(),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Chat streaming
# ---------------------------------------------------------------------------


class CodingAgentError(Exception):
    pass


def _build_agent(model_id: str) -> Agent:
    return Agent(
        model=create_model(model_id),
        system_prompt=CODING_AGENT_SYSTEM_PROMPT,
        tools=CODING_AGENT_TOOLS,
        conversation_manager=SlidingWindowConversationManager(window_size=30),
        callback_handler=None,
    )


async def stream_message(
    db: AsyncSession, *, session_id: str, content: str, model_id: str | None = None
) -> AsyncGenerator[dict, None]:
    """Run a single agent turn, streaming chunks to the caller.

    Yields events shaped like {"event": "chunk"|"done"|"error", "data": ...}
    matching the existing SSE convention in routers/sessions.py.
    """
    sess = await get_session(db, session_id)
    if not sess:
        yield {"event": "error", "data": "Session not found"}
        return
    if sess["status"] != "active":
        yield {"event": "error", "data": f"Session is {sess['status']}; cannot accept new messages"}
        return

    # Persist the user message immediately so SSE disconnects don't lose it.
    await db.execute(
        text(
            "INSERT INTO tools.tool_coding_messages (session_id, role, content)"
            " VALUES (:sid, 'user', CAST(:c AS jsonb))"
        ),
        {"sid": session_id, "c": json.dumps({"text": content})},
    )
    await db.commit()

    set_workspace_context(
        bucket=sess["workspace_s3_bucket"],
        prefix=sess["workspace_s3_prefix"],
        region=settings.bedrock_region,
    )

    mid = model_id or settings.default_model_id
    agent = _build_agent(mid)

    # Restore prior conversation into the agent (text-only — tool-use turns
    # replay from the log would require reconstructing tool_result payloads
    # which we don't need for a follow-up; sliding window keeps context fresh).
    prior = await list_messages(db, session_id)
    for m in prior[:-1]:  # exclude the just-inserted user message
        if m["role"] == "user":
            agent.messages.append({"role": "user", "content": [{"text": m["content"].get("text", "")}]})
        elif m["role"] == "assistant":
            agent.messages.append({"role": "assistant", "content": [{"text": m["content"].get("text", "")}]})

    full_text = ""
    input_tokens = 0
    output_tokens = 0
    try:
        async for event in agent.stream_async(content):
            if "data" in event:
                chunk = event["data"]
                full_text += chunk
                yield {"event": "chunk", "data": chunk}
    except Exception as e:
        # Log sanitized traceback server-side (boto3/Strands exceptions can
        # embed ARNs + account IDs that we don't want in CloudWatch where
        # dept admins may have read access); surface only a generic message
        # to the client.
        logger.error(
            "Coding agent streaming failed for session %s: %s",
            session_id, sanitize_aws_error(f"{type(e).__name__}: {e}"),
        )
        err = "Coding agent error — see server logs"
        yield {"event": "error", "data": err}
        full_text = full_text or err

    # Crude token estimate if Bedrock didn't return usage
    usage = getattr(agent, "_last_usage", None) or {}
    if isinstance(usage, dict):
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
    if not input_tokens:
        input_tokens = len(content) // 4
        output_tokens = len(full_text) // 4

    await db.execute(
        text(
            "INSERT INTO tools.tool_coding_messages"
            " (session_id, role, content, input_tokens, output_tokens)"
            " VALUES (:sid, 'assistant', CAST(:c AS jsonb), :inp, :out)"
        ),
        {"sid": session_id, "c": json.dumps({"text": full_text}), "inp": input_tokens, "out": output_tokens},
    )
    await db.execute(
        text(
            "UPDATE tools.tool_coding_sessions"
            " SET last_message_at = NOW() WHERE id = :sid"
        ),
        {"sid": session_id},
    )
    await db.commit()

    yield {"event": "done", "data": json.dumps({"session_id": session_id, "tokens": {"input": input_tokens, "output": output_tokens}})}


# ---------------------------------------------------------------------------
# Manual edit + zip upload
# ---------------------------------------------------------------------------


async def write_file(db: AsyncSession, *, session_id: str, path: str, content: str) -> dict:
    """Monaco save: dept admin edits a single file in the UI, we persist to S3."""
    sess = await get_session(db, session_id)
    if not sess:
        raise CodingAgentError("Session not found")
    set_workspace_context(
        bucket=sess["workspace_s3_bucket"],
        prefix=sess["workspace_s3_prefix"],
        region=settings.bedrock_region,
    )

    rel = validate_workspace_path(path)
    data = content.encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise CodingAgentError(f"content exceeds {MAX_FILE_BYTES} bytes")

    s3 = _s3_client()
    await _s3_run(
        s3.put_object,
        Bucket=sess["workspace_s3_bucket"],
        Key=workspace_s3_key(rel),
        Body=data,
        ContentType="text/plain; charset=utf-8",
    )
    return {"path": rel, "size_bytes": len(data)}


async def upload_zip(
    db: AsyncSession, *, session_id: str, zip_bytes: bytes
) -> dict:
    """Accept a pre-verified zip upload. Replaces the entire workspace.

    Validates every entry against the same path/extension rules as the agent
    tools, then streams each file up to S3. Rejects the entire upload on any
    single bad entry so partial-broken workspaces don't reach CodeBuild.
    """
    sess = await get_session(db, session_id)
    if not sess:
        raise CodingAgentError("Session not found")

    if len(zip_bytes) > 50 * 1024 * 1024:  # 50 MB upload cap
        raise CodingAgentError("zip exceeds 50 MB")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as e:
        raise CodingAgentError(f"invalid zip: {e}") from e

    entries: list[tuple[str, bytes]] = []
    total_bytes = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        # Reject zip-slip: absolute paths or .. traversal.
        if info.filename.startswith("/") or ".." in info.filename.split("/"):
            raise CodingAgentError(f"unsafe path in zip: {info.filename}")
        if info.file_size > MAX_FILE_BYTES:
            raise CodingAgentError(
                f"{info.filename} exceeds per-file cap ({MAX_FILE_BYTES} bytes)"
            )
        # Zip-bomb defense: reject entries whose declared uncompressed size
        # is > MAX_ZIP_DECOMPRESSION_RATIO× the compressed size. Do this
        # BEFORE calling zf.read() so we never decompress the bomb.
        if info.compress_size > 0 and info.file_size / info.compress_size > MAX_ZIP_DECOMPRESSION_RATIO:
            raise CodingAgentError(
                f"{info.filename} has suspicious compression ratio "
                f"({info.file_size}/{info.compress_size} > {MAX_ZIP_DECOMPRESSION_RATIO}×)"
            )
        try:
            rel = validate_workspace_path(info.filename)
        except ValueError as e:
            raise CodingAgentError(f"rejected {info.filename}: {e}") from e
        body = zf.read(info.filename)
        total_bytes += len(body)
        entries.append((rel, body))

    if len(entries) > MAX_WORKSPACE_FILES:
        raise CodingAgentError(
            f"zip contains {len(entries)} files; max {MAX_WORKSPACE_FILES}"
        )
    if total_bytes > 100 * 1024 * 1024:  # 100 MB aggregate
        raise CodingAgentError(f"zip aggregate size {total_bytes} exceeds 100 MB")

    bucket = sess["workspace_s3_bucket"]
    prefix = sess["workspace_s3_prefix"].rstrip("/") + "/"
    s3 = _s3_client()

    # Wipe the existing workspace first so the zip replaces rather than merges.
    await _wipe_prefix(s3, bucket, prefix)

    for rel, body in entries:
        await _s3_run(s3.put_object, Bucket=bucket, Key=f"{prefix}{rel}", Body=body)

    return {"files_uploaded": len(entries), "bytes": total_bytes}


async def _wipe_prefix(s3, bucket: str, prefix: str) -> None:
    """Delete every object under prefix (bounded by our workspace caps)."""
    # list_objects_v2 paginator is sync; pull all pages, collect keys, batch
    # delete off the event loop.
    def _list_all() -> list[dict]:
        paginator = s3.get_paginator("list_objects_v2")
        keys: list[dict] = []
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                keys.append({"Key": obj["Key"]})
        return keys

    keys = await _s3_run(_list_all)
    # Batch-delete in 1000-key chunks (S3 API limit).
    for i in range(0, len(keys), 1000):
        chunk = keys[i : i + 1000]
        if chunk:
            await _s3_run(s3.delete_objects, Bucket=bucket, Delete={"Objects": chunk})


# ---------------------------------------------------------------------------
# Commit → tools.tool_code_artifacts
# ---------------------------------------------------------------------------


async def commit_artifact(
    db: AsyncSession,
    *,
    session_id: str,
    runtime: str,
    handler: str,
    source: str,  # 'coding_agent', 'manual_edit', or 'zip_upload'
    uploaded_by: str,
    version_id: str | None = None,
) -> dict:
    """Snapshot the workspace into a single zip, persist a tool_code_artifacts row.

    Phase 4 (CodeBuild) will pick up this artifact and build/deploy.
    """
    if runtime not in SUPPORTED_RUNTIMES:
        raise CodingAgentError(
            f"unsupported runtime {runtime!r}; pick one of {sorted(SUPPORTED_RUNTIMES)}"
        )
    if source not in {"coding_agent", "manual_edit", "zip_upload"}:
        raise CodingAgentError(f"invalid source {source!r}")
    # Handler must match Lambda's `<module>.<function>` convention with safe
    # characters only. This value later flows into CodeBuild env + Lambda
    # CreateFunction; treating it as free text is an injection risk.
    if not _LAMBDA_HANDLER_RE.match(handler):
        raise CodingAgentError(
            f"invalid handler {handler!r}; must match module.function format "
            f"(e.g. handler.handler) with [A-Za-z0-9_./-] only"
        )

    sess = await get_session(db, session_id)
    if not sess:
        raise CodingAgentError("Session not found")
    if sess["status"] != "active":
        raise CodingAgentError(f"session is {sess['status']}; cannot commit")

    bucket = sess["workspace_s3_bucket"]
    prefix = sess["workspace_s3_prefix"].rstrip("/") + "/"
    s3 = _s3_client()

    # List workspace objects (paginator is sync; run off-loop).
    def _collect_files() -> tuple[list[tuple[str, bytes]], int]:
        paginator = s3.get_paginator("list_objects_v2")
        collected: list[tuple[str, bytes]] = []
        tot = 0
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                rel = key[len(prefix):] if key.startswith(prefix) else key
                if not rel:
                    continue
                body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
                collected.append((rel, body))
                tot += len(body)
        return collected, tot

    files, total = await _s3_run(_collect_files)
    if not files:
        raise CodingAgentError("workspace is empty; nothing to commit")
    if total > MAX_ARTIFACT_BYTES:
        raise CodingAgentError(
            "workspace exceeds 250 MiB (Lambda unzipped size limit)"
        )

    # Build the artifact zip in-memory
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, body in files:
            zf.writestr(rel, body)
    zip_bytes = buf.getvalue()
    sha = hashlib.sha256(zip_bytes).hexdigest()

    artifact_id = str(uuid.uuid4())
    artifact_key = f"tool-artifacts/{artifact_id}/source.zip"
    await _s3_run(
        s3.put_object,
        Bucket=bucket,
        Key=artifact_key,
        Body=zip_bytes,
        ContentType="application/zip",
    )

    # Pull requirements.txt (if present) for display later
    requirements = None
    for rel, body in files:
        if rel == "requirements.txt":
            try:
                requirements = body.decode("utf-8")
            except UnicodeDecodeError:
                pass
            break

    manifest = [{"path": rel, "size": len(body)} for rel, body in files]

    # If the caller didn't supply a version_id, auto-create a new
    # ``tools.tool_versions`` row for this commit. The Phase 4 deploy flow
    # requires a NOT NULL version_id, so committing without one would leave
    # the artifact undeployable.
    effective_version_id = version_id
    if effective_version_id is None:
        ver_row = (
            await db.execute(
                text(
                    "SELECT COALESCE(MAX(version_number), 0) + 1 AS next_num"
                    " FROM tools.tool_versions WHERE tool_id = :tid"
                ),
                {"tid": sess["tool_id"]},
            )
        ).mappings().first()
        next_num = ver_row["next_num"] if ver_row else 1
        effective_version_id = str(uuid.uuid4())
        await db.execute(
            text(
                "INSERT INTO tools.tool_versions"
                " (id, tool_id, version_number, definition, input_schema, output_schema)"
                " VALUES (:id, :tid, :vn,"
                "  CAST(:defn AS jsonb),"
                "  '{}'::jsonb, '{}'::jsonb)"
            ),
            {
                "id": effective_version_id,
                "tid": sess["tool_id"],
                "vn": next_num,
                "defn": json.dumps({"runtime": runtime, "handler": handler, "source": source}),
            },
        )

    await db.execute(
        text(
            "INSERT INTO tools.tool_code_artifacts"
            " (id, tool_id, version_id, source, runtime, handler,"
            "  s3_bucket, s3_key, source_sha256, size_bytes,"
            "  file_manifest, requirements_txt, uploaded_by)"
            " VALUES (:id, :tid, :vid,"
            "  CAST(:src AS tools.code_artifact_source),"
            "  :rt, :h, :bkt, :key, :sha, :sz,"
            "  CAST(:mf AS jsonb), :req, :ub)"
        ),
        {
            "id": artifact_id,
            "tid": sess["tool_id"],
            "vid": effective_version_id,
            "src": source,
            "rt": runtime,
            "h": handler,
            "bkt": bucket,
            "key": artifact_key,
            "sha": sha,
            "sz": len(zip_bytes),
            "mf": json.dumps(manifest),
            "req": requirements,
            "ub": uploaded_by,
        },
    )
    await db.execute(
        text(
            "UPDATE tools.tool_coding_sessions"
            " SET status = 'committed',"
            "     committed_artifact_id = :aid"
            " WHERE id = :sid"
        ),
        {"aid": artifact_id, "sid": session_id},
    )
    await db.commit()

    return {
        "artifact_id": artifact_id,
        "version_id": effective_version_id,
        "s3_bucket": bucket,
        "s3_key": artifact_key,
        "source_sha256": sha,
        "size_bytes": len(zip_bytes),
        "file_count": len(files),
    }
