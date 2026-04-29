"""Expert Agent engine powered by Strands Agents SDK.

Replaces the mock implementation with real LLM-driven multi-turn conversation
using Bedrock via Strands, with workspace context injection and tool use.
"""

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

from a2tw_common.audit import AuditLogger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from strands import Agent
from strands.agent.conversation_manager import SlidingWindowConversationManager

from app.config import settings
from app.services.bedrock_client import create_model
from app.services.prompt_assembler import build_system_prompt
from app.services.resource_analyzer import build_workspace_context
from app.services.agent_tools import (
    set_tool_context,
    scan_workspace_resources,
    list_available_agents,
    list_available_mobs,
    list_available_skills,
    list_available_tools,
    list_workspace_data_sources,
    estimate_system_cost,
    # ProposalV2 resource-aware tools (DB-sourced, via resource_analyzer)
    list_workspace_mcp_servers,
    list_workspace_knowledge_bases,
    list_workspace_guardrails,
    list_cedar_policies,
    get_skill_detail,
)
from app.services.proposal_builder import extract_proposal, create_proposal
from app.services.multilevel_memory import MultiLevelMemoryManager
from app.services.guardrail_checker import check_guardrails
from app.services.budget_tracker import init_budget, record_usage
from app.services.harness_runtime import HarnessRuntime

logger = logging.getLogger(__name__)

# ── Audit configuration ────────────────────────────────────────────────────
# When True, an ``llm.invocation`` audit-write failure raises and fails the
# turn. When False (default), the failure is logged at WARNING and swallowed
# so the turn still completes — matching the fire-and-forget semantics used
# by every other AuditLogger call site in the repo.
LLM_INVOCATION_AUDIT_MANDATORY = (
    os.getenv("A2TW_LLM_AUDIT_MANDATORY", "false").lower() == "true"
)


async def _emit_llm_invocation_audit(
    session: AsyncSession,
    user: dict | None,
    session_id: str,
    details: dict,
) -> None:
    """Emit one ``llm.invocation`` audit row for an Expert Agent turn.

    Called immediately after ``record_usage`` so token counts are final.
    In the default fire-and-forget mode any exception raised by
    ``AuditLogger.log`` is logged at WARNING and swallowed; when
    ``LLM_INVOCATION_AUDIT_MANDATORY=True`` the exception propagates so
    the turn fails loudly (for strict-compliance environments that must
    not drop audit rows).

    ``AuditLogger._redact()`` strips secret-ish keys from ``details``
    before INSERT, so workspace / mob / deployment IDs can be passed
    through without additional scrubbing here.
    """
    actor = user or {"id": None, "email": "", "role_name": "", "department": ""}
    try:
        await AuditLogger(session).log(
            actor,
            "llm.invocation",
            "session",
            session_id,
            details=details,
        )
    except Exception:
        if LLM_INVOCATION_AUDIT_MANDATORY:
            raise
        logger.warning(
            "llm.invocation audit write failed for session %s (non-fatal)",
            session_id,
            exc_info=True,
        )

EXPERT_TOOLS = [
    # Summary / discovery
    scan_workspace_resources,
    list_available_agents,
    list_available_mobs,
    list_available_skills,
    list_available_tools,
    list_workspace_data_sources,
    estimate_system_cost,
    # Resource-aware exploration for ProposalV2
    list_workspace_mcp_servers,
    list_workspace_knowledge_bases,
    list_workspace_guardrails,
    list_cedar_policies,
    get_skill_detail,
]


def _summarize_violations(violations: list[dict]) -> str:
    """Collapse repeated guardrail violations into a single summary.

    18 matches of the same subtype render as ``credit_card (×18)`` rather
    than 18 comma-separated tokens. Preserves insertion order of first-
    seen subtypes so the output is deterministic.
    """
    counts: dict[str, int] = {}
    for v in violations:
        key = v.get("subtype") or v.get("type") or "policy violation"
        counts[key] = counts.get(key, 0) + 1
    return ", ".join(
        f"{k} (×{n})" if n > 1 else k for k, n in counts.items()
    )


async def _apply_harness(
    db_session: AsyncSession,
    agent_id: str,
    session_id: str | None,
    content: str,
    response_text: str,
) -> dict:
    """Apply harness enforcement around agent execution.

    Returns dict with 'blocked' (bool), optional 'reason', and 'output_warnings'.
    """
    try:
        harness = HarnessRuntime(db_session, agent_id, session_id)
        await harness.load_harness()

        # Validate input
        input_result = await harness.validate_input(content)
        if not input_result.valid:
            logger.warning("Harness input validation failed: %s", input_result.errors)
            return {"blocked": True, "reason": "; ".join(input_result.errors)}

        # Validate output
        output_result = await harness.validate_output(response_text)
        if output_result.warnings:
            logger.warning("Harness output validation warnings: %s", output_result.warnings)

        return {
            "blocked": False,
            "output_warnings": output_result.warnings,
        }
    except Exception as exc:
        logger.warning("Harness enforcement error (non-fatal): %s", exc)
        return {"blocked": False}


def _build_agent(model_id: str, system_prompt: str) -> Agent:
    """Create a Strands Agent with the Expert Agent configuration."""
    return Agent(
        model=create_model(model_id),
        system_prompt=system_prompt,
        tools=EXPERT_TOOLS,
        conversation_manager=SlidingWindowConversationManager(window_size=20),
        callback_handler=None,  # We handle output ourselves
    )


def _session_factory_from(session: AsyncSession) -> async_sessionmaker | None:
    """Derive an async_sessionmaker from a live session so DB-sourced tools
    can open their own short-lived sessions on the same engine. Returns None
    if the session has no bound engine (e.g. tests with AsyncMock); tools
    then fall back to their own lazy engine.
    """
    try:
        engine = session.bind or session.get_bind()
        if engine is None:
            return None
        return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    except Exception:
        return None


async def _load_expert_config(session: AsyncSession, workspace_id: str) -> dict:
    """Load the expert agent config for a workspace, or return defaults."""
    try:
        result = await session.execute(
            text(
                "SELECT model_id, system_prompt, temperature, max_tokens"
                " FROM generator.expert_agent_configs"
                " WHERE workspace_id = :wid"
            ),
            {"wid": workspace_id},
        )
        row = result.mappings().first()
        if row:
            return {
                "model_id": row["model_id"] or settings.default_model_id,
                "custom_prompt": row["system_prompt"],
                "temperature": row["temperature"] or 0.7,
                "max_tokens": row["max_tokens"] or 4096,
            }
    except Exception as e:
        logger.debug("No expert config for workspace %s: %s", workspace_id, e)

    return {
        "model_id": settings.default_model_id,
        "custom_prompt": None,
        "temperature": 0.7,
        "max_tokens": 4096,
    }


# ---------------------------------------------------------------------------
# Session Management
# ---------------------------------------------------------------------------

async def create_session(
    session: AsyncSession,
    user_id: str,
    workspace_id: str,
    initial_message: str = "",
    redis_client=None,
) -> dict:
    """Create a new generation session. If initial_message provided, run first turn."""
    session_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    messages = []
    proposal_id = None
    status = "active"

    if initial_message:
        messages.append({"role": "user", "content": initial_message, "timestamp": now.isoformat()})

        # Run first turn through the Expert Agent
        try:
            config = await _load_expert_config(session, workspace_id)
            context = await build_workspace_context(workspace_id, user_id, redis_client)
            memory_mgr = MultiLevelMemoryManager(session, redis_client)
            memories = await memory_mgr.get_all_relevant_memories(user_id, workspace_id)
            system_prompt = build_system_prompt(context, config.get("custom_prompt"), memories=memories)

            # agent_id="" → Expert Agent is not a runtime-governed actor; skip policy gate.
            set_tool_context(user_id, workspace_id, agent_id="", session_id=session_id, session_factory=_session_factory_from(session))
            agent = _build_agent(config["model_id"], system_prompt)

            result = agent(initial_message)
            assistant_text = str(result)

            messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})

            # Check for proposal
            proposal_data = extract_proposal(assistant_text)
            if proposal_data:
                proposal = await create_proposal(session, workspace_id, session_id, proposal_data)
                proposal_id = proposal["id"]
                status = "proposal_ready"

        except Exception as e:
            logger.exception("Expert Agent failed on initial message")
            messages.append({
                "role": "assistant",
                "content": f"I encountered an issue while processing your request. Please try again. (Error: {type(e).__name__})",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    await session.execute(
        text(
            "INSERT INTO generator.generation_sessions"
            " (id, workspace_id, user_id, status, messages, proposal_id, created_at)"
            " VALUES (:id, :workspace_id, :user_id, CAST(:status AS generator.session_status),"
            " :messages, :proposal_id, :created_at)"
        ),
        {
            "id": session_id, "workspace_id": workspace_id, "user_id": user_id,
            "status": status, "messages": json.dumps(messages),
            "proposal_id": proposal_id, "created_at": now,
        },
    )
    await session.commit()

    # Initialize token budget for this session
    await init_budget(session, session_id, agent_id=session_id, workspace_id=workspace_id, user_id=user_id)

    return {
        "id": session_id, "workspace_id": workspace_id, "user_id": user_id,
        "status": status, "messages": messages,
        "proposal_id": str(proposal_id) if proposal_id else None,
        "created_at": now,
    }


async def send_message(
    session: AsyncSession,
    session_id: str,
    content: str,
    redis_client=None,
    user: dict | None = None,
) -> dict | None:
    """Process a user message through the Expert Agent (synchronous response).

    After the LLM turn completes and ``record_usage`` has recorded the
    token spend, this function emits an ``llm.invocation`` audit event
    into ``governance.audit_events``. Behaviour is governed by
    ``LLM_INVOCATION_AUDIT_MANDATORY`` (env var ``A2TW_LLM_AUDIT_MANDATORY``):

    - ``False`` (default) — fire-and-forget. A failed audit write is
      logged at WARNING and the turn returns normally.
    - ``True`` — strict mode. A failed audit write re-raises and fails
      the turn, so downstream callers see an error response instead of
      a silently-unaudited LLM invocation.

    ``user`` should be the router's ``get_current_user`` dict so the
    ``actor_id`` / ``actor_email`` / ``actor_role`` / ``department``
    columns are populated. If ``None`` (e.g. in legacy call sites that
    haven't been updated yet) the audit row is still written with the
    session's ``user_id`` but with blank email/role/department.
    """
    result = await session.execute(
        text(
            "SELECT id, workspace_id, user_id, status, messages, proposal_id, created_at"
            " FROM generator.generation_sessions WHERE id = :id"
        ),
        {"id": session_id},
    )
    row = result.mappings().first()
    if not row:
        return None

    workspace_id = str(row["workspace_id"])
    user_id = str(row["user_id"])
    messages = row["messages"] if isinstance(row["messages"], list) else json.loads(row["messages"])
    now = datetime.now(timezone.utc)

    messages.append({"role": "user", "content": content, "timestamp": now.isoformat()})

    # ── Guardrail: check user input ──
    guardrail_meta = {}
    input_check = await check_guardrails(
        content, scope_type="input", workspace_id=workspace_id,
    )
    if not input_check["safe"]:
        logger.info("Input blocked by guardrail for session %s", session_id)
        # Coalesce duplicate subtypes so the user sees "credit_card (×5)"
        # instead of five identical tokens in a row.
        assistant_text = (
            "Your message was blocked by a safety guardrail.\n\n"
            f"**Reason:** {_summarize_violations(input_check['violations'])}"
        )
        guardrail_meta = {"input_blocked": True, "violations": input_check["violations"]}
        messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})
        # Skip agent call, go straight to DB update
        proposal_id = row["proposal_id"]
        status = "proposal_ready" if proposal_id else "active"
        await session.execute(
            text(
                "UPDATE generator.generation_sessions"
                " SET messages = :messages, status = CAST(:status AS generator.session_status),"
                " proposal_id = :proposal_id WHERE id = :id"
            ),
            {"messages": json.dumps(messages), "status": status, "proposal_id": proposal_id, "id": session_id},
        )
        await session.commit()
        return {
            "id": session_id, "workspace_id": workspace_id, "user_id": user_id,
            "status": status, "messages": messages,
            "proposal_id": str(proposal_id) if proposal_id else None,
            "created_at": row["created_at"], "guardrail": guardrail_meta,
        }

    # ── Harness: validate input ──
    harness_meta = {}
    harness_result = await _apply_harness(session, session_id, session_id, content, "")
    if harness_result.get("blocked"):
        logger.info("Input blocked by harness for session %s", session_id)
        assistant_text = (
            "Your message was blocked by an agent harness rule.\n\n"
            f"**Reason:** {harness_result.get('reason', 'validation failed')}"
        )
        harness_meta = {"input_blocked": True, "reason": harness_result.get("reason")}
        messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})
        proposal_id = row["proposal_id"]
        status = "proposal_ready" if proposal_id else "active"
        await session.execute(
            text(
                "UPDATE generator.generation_sessions"
                " SET messages = :messages, status = CAST(:status AS generator.session_status),"
                " proposal_id = :proposal_id WHERE id = :id"
            ),
            {"messages": json.dumps(messages), "status": status, "proposal_id": proposal_id, "id": session_id},
        )
        await session.commit()
        return {
            "id": session_id, "workspace_id": workspace_id, "user_id": user_id,
            "status": status, "messages": messages,
            "proposal_id": str(proposal_id) if proposal_id else None,
            "created_at": row["created_at"], "harness": harness_meta,
        }

    # Run through Expert Agent
    token_usage = {}
    input_tokens = 0
    output_tokens = 0
    model_id_used = ""
    llm_started_at = time.monotonic()
    try:
        config = await _load_expert_config(session, workspace_id)
        model_id_used = config.get("model_id", "")
        context = await build_workspace_context(workspace_id, user_id, redis_client)
        memory_mgr = MultiLevelMemoryManager(session, redis_client)
        memories = await memory_mgr.get_all_relevant_memories(user_id, workspace_id)
        system_prompt = build_system_prompt(context, config.get("custom_prompt"), memories=memories)

        # agent_id="" → Expert Agent is not a runtime-governed actor; skip policy gate.
        set_tool_context(user_id, workspace_id, agent_id="", session_id=session_id, session_factory=_session_factory_from(session))
        agent = _build_agent(config["model_id"], system_prompt)

        # Restore conversation history into the agent
        for msg in messages[:-1]:
            if msg["role"] == "user":
                agent.messages.append({"role": "user", "content": [{"text": msg["content"]}]})
            elif msg["role"] == "assistant":
                agent.messages.append({"role": "assistant", "content": [{"text": msg["content"]}]})

        result = agent(content)
        assistant_text = str(result)

        # ── Token tracking ──
        usage = getattr(result, "usage", None) or {}
        if isinstance(usage, dict):
            input_tokens = usage.get("input_tokens", 0) or usage.get("inputTokens", 0)
            output_tokens = usage.get("output_tokens", 0) or usage.get("outputTokens", 0)
        else:
            input_tokens = getattr(usage, "input_tokens", 0)
            output_tokens = getattr(usage, "output_tokens", 0)
        if input_tokens or output_tokens:
            token_usage = await record_usage(session, session_id, input_tokens, output_tokens)

    except Exception as e:
        logger.exception("Expert Agent failed on message")
        assistant_text = f"I encountered an issue while processing your request. Please try again. (Error: {type(e).__name__})"

    llm_latency_ms = int((time.monotonic() - llm_started_at) * 1000)

    # ── Harness: validate output ──
    harness_output = await _apply_harness(session, session_id, session_id, content, assistant_text)
    if harness_output.get("output_warnings"):
        harness_meta["output_warnings"] = harness_output["output_warnings"]

    # ── Guardrail: check assistant output ──
    output_check = await check_guardrails(
        assistant_text, scope_type="output", workspace_id=workspace_id,
    )
    if not output_check["safe"]:
        logger.info("Output blocked by guardrail for session %s", session_id)
        assistant_text = (
            "The AI response was filtered by a safety guardrail. "
            "Please rephrase your question or contact an administrator."
        )
        guardrail_meta["output_blocked"] = True
        guardrail_meta["output_violations"] = output_check["violations"]

    # ── Audit: emit llm.invocation ──
    # Fire-and-forget by default; see ``LLM_INVOCATION_AUDIT_MANDATORY``.
    await _emit_llm_invocation_audit(
        session,
        user,
        session_id,
        {
            "model_id": model_id_used,
            "input_tokens": int(input_tokens or 0),
            "output_tokens": int(output_tokens or 0),
            "workspace_id": workspace_id,
            "session_id": session_id,
            "latency_ms": llm_latency_ms,
            "had_guardrail_block": bool(guardrail_meta.get("output_blocked"))
            or bool(guardrail_meta.get("input_blocked")),
            "had_harness_block": bool(harness_meta.get("input_blocked"))
            or bool(harness_meta.get("output_warnings")),
        },
    )

    messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})

    # Check for proposal
    proposal_id = row["proposal_id"]
    proposal_data = extract_proposal(assistant_text)
    if proposal_data:
        proposal = await create_proposal(session, workspace_id, session_id, proposal_data)
        proposal_id = proposal["id"]

    # Extract memories every 3rd turn or when proposal generated
    if len(messages) % 6 == 0 or proposal_data:
        try:
            memory_mgr = MultiLevelMemoryManager(session, redis_client)
            await memory_mgr.extract_and_store(user_id, workspace_id, messages, session_id, config.get("model_id", ""))
        except Exception:
            logger.warning("Memory extraction failed (non-fatal)")

    status = "proposal_ready" if proposal_id else "active"

    await session.execute(
        text(
            "UPDATE generator.generation_sessions"
            " SET messages = :messages, status = CAST(:status AS generator.session_status),"
            " proposal_id = :proposal_id"
            " WHERE id = :id"
        ),
        {"messages": json.dumps(messages), "status": status, "proposal_id": proposal_id, "id": session_id},
    )
    await session.commit()

    return {
        "id": session_id, "workspace_id": workspace_id,
        "user_id": user_id, "status": status,
        "messages": messages, "proposal_id": str(proposal_id) if proposal_id else None,
        "created_at": row["created_at"],
        "guardrail": guardrail_meta or None,
        "token_usage": token_usage or None,
        "harness": harness_meta or None,
    }


# ---------------------------------------------------------------------------
# SSE Streaming
# ---------------------------------------------------------------------------

async def stream_message(
    session: AsyncSession,
    session_id: str,
    content: str,
    redis_client=None,
    user: dict | None = None,
) -> AsyncGenerator[dict, None]:
    """Stream the Expert Agent response via SSE events.

    Emits an ``llm.invocation`` audit row after ``record_usage`` completes.
    See :func:`send_message` for the full audit-hook contract — same
    fire-and-forget default, same strict mode via
    ``A2TW_LLM_AUDIT_MANDATORY=true``.
    """
    result = await session.execute(
        text(
            "SELECT id, workspace_id, user_id, status, messages, proposal_id, created_at"
            " FROM generator.generation_sessions WHERE id = :id"
        ),
        {"id": session_id},
    )
    row = result.mappings().first()
    if not row:
        yield {"event": "error", "data": "Session not found"}
        return

    workspace_id = str(row["workspace_id"])
    user_id = str(row["user_id"])
    messages = row["messages"] if isinstance(row["messages"], list) else json.loads(row["messages"])
    now = datetime.now(timezone.utc)

    messages.append({"role": "user", "content": content, "timestamp": now.isoformat()})

    # ── Guardrail: check user input ──
    input_check = await check_guardrails(
        content, scope_type="input", workspace_id=workspace_id,
    )
    if not input_check["safe"]:
        violations_str = ", ".join(v.get("subtype", v.get("type", "policy")) for v in input_check["violations"])
        yield {"event": "guardrail_blocked", "data": json.dumps({"scope": "input", "violations": input_check["violations"]})}
        assistant_text = f"Your message was blocked by a safety guardrail.\n\n**Reason:** {violations_str}"
        messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})
        # Save and return
        await session.execute(
            text("UPDATE generator.generation_sessions SET messages = :messages WHERE id = :id"),
            {"messages": json.dumps(messages), "id": session_id},
        )
        await session.commit()
        yield {"event": "done", "data": json.dumps({"session_id": session_id, "proposal_id": str(row["proposal_id"]) if row["proposal_id"] else None})}
        return

    # ── Harness: validate input ──
    harness_result = await _apply_harness(session, session_id, session_id, content, "")
    if harness_result.get("blocked"):
        yield {"event": "harness_blocked", "data": json.dumps({"scope": "input", "reason": harness_result.get("reason")})}
        assistant_text = f"Your message was blocked by an agent harness rule.\n\n**Reason:** {harness_result.get('reason', 'validation failed')}"
        messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})
        await session.execute(
            text("UPDATE generator.generation_sessions SET messages = :messages WHERE id = :id"),
            {"messages": json.dumps(messages), "id": session_id},
        )
        await session.commit()
        yield {"event": "done", "data": json.dumps({"session_id": session_id, "proposal_id": str(row["proposal_id"]) if row["proposal_id"] else None})}
        return

    config = {}
    input_tokens = 0
    output_tokens = 0
    model_id_used = ""
    llm_started_at = time.monotonic()
    try:
        config = await _load_expert_config(session, workspace_id)
        model_id_used = config.get("model_id", "")
        context = await build_workspace_context(workspace_id, user_id, redis_client)
        memory_mgr = MultiLevelMemoryManager(session, redis_client)
        memories = await memory_mgr.get_all_relevant_memories(user_id, workspace_id)
        system_prompt = build_system_prompt(context, config.get("custom_prompt"), memories=memories)

        # agent_id="" → Expert Agent is not a runtime-governed actor; skip policy gate.
        set_tool_context(user_id, workspace_id, agent_id="", session_id=session_id, session_factory=_session_factory_from(session))
        agent = _build_agent(config["model_id"], system_prompt)

        # Restore history
        for msg in messages[:-1]:
            if msg["role"] == "user":
                agent.messages.append({"role": "user", "content": [{"text": msg["content"]}]})
            elif msg["role"] == "assistant":
                agent.messages.append({"role": "assistant", "content": [{"text": msg["content"]}]})

        # Stream the response
        full_text = ""
        async for event in agent.stream_async(content):
            if "data" in event:
                chunk = event["data"]
                full_text += chunk
                yield {"event": "chunk", "data": chunk}

        assistant_text = full_text or str(agent.messages[-1].get("content", [{}])[0].get("text", ""))

        # ── Token tracking ──
        usage = getattr(agent, "_last_usage", None) or {}
        input_tokens = usage.get("input_tokens", 0) if isinstance(usage, dict) else 0
        output_tokens = usage.get("output_tokens", 0) if isinstance(usage, dict) else 0
        # Estimate from text length if no metadata available
        if not input_tokens:
            input_tokens = len(content) // 4
            output_tokens = len(assistant_text) // 4
        token_usage = await record_usage(session, session_id, input_tokens, output_tokens)
        yield {"event": "budget", "data": json.dumps(token_usage)}

    except Exception as e:
        logger.exception("Expert Agent streaming failed")
        assistant_text = f"I encountered an issue. Please try again. (Error: {type(e).__name__})"
        yield {"event": "error", "data": assistant_text}

    llm_latency_ms = int((time.monotonic() - llm_started_at) * 1000)

    # ── Harness: validate output ──
    harness_output = await _apply_harness(session, session_id, session_id, content, assistant_text)
    had_harness_block = False
    if harness_output.get("output_warnings"):
        yield {"event": "harness_warning", "data": json.dumps({"scope": "output", "warnings": harness_output["output_warnings"]})}
        had_harness_block = True

    # ── Guardrail: check output ──
    output_check = await check_guardrails(
        assistant_text, scope_type="output", workspace_id=workspace_id,
    )
    had_guardrail_block = False
    if not output_check["safe"]:
        assistant_text = "The AI response was filtered by a safety guardrail. Please rephrase your question."
        yield {"event": "guardrail_blocked", "data": json.dumps({"scope": "output", "violations": output_check["violations"]})}
        had_guardrail_block = True

    # ── Audit: emit llm.invocation ──
    # Fire-and-forget by default; see ``LLM_INVOCATION_AUDIT_MANDATORY``.
    await _emit_llm_invocation_audit(
        session,
        user,
        session_id,
        {
            "model_id": model_id_used,
            "input_tokens": int(input_tokens or 0),
            "output_tokens": int(output_tokens or 0),
            "workspace_id": workspace_id,
            "session_id": session_id,
            "latency_ms": llm_latency_ms,
            "had_guardrail_block": had_guardrail_block,
            "had_harness_block": had_harness_block,
        },
    )

    messages.append({"role": "assistant", "content": assistant_text, "timestamp": datetime.now(timezone.utc).isoformat()})

    # Check for proposal
    proposal_id = row["proposal_id"]
    proposal_data = extract_proposal(assistant_text)
    if proposal_data:
        proposal = await create_proposal(session, workspace_id, session_id, proposal_data)
        proposal_id = proposal["id"]
        yield {"event": "proposal", "data": json.dumps({"proposal_id": str(proposal_id)})}

    # Extract memories
    if len(messages) % 6 == 0 or proposal_data:
        try:
            memory_mgr = MultiLevelMemoryManager(session, redis_client)
            await memory_mgr.extract_and_store(user_id, workspace_id, messages, session_id, config.get("model_id", ""))
        except Exception:
            logger.warning("Memory extraction failed (non-fatal)")

    status = "proposal_ready" if proposal_id else "active"

    await session.execute(
        text(
            "UPDATE generator.generation_sessions"
            " SET messages = :messages, status = CAST(:status AS generator.session_status),"
            " proposal_id = :proposal_id"
            " WHERE id = :id"
        ),
        {"messages": json.dumps(messages), "status": status, "proposal_id": proposal_id, "id": session_id},
    )
    await session.commit()

    yield {"event": "done", "data": json.dumps({"session_id": session_id, "proposal_id": str(proposal_id) if proposal_id else None})}


# ---------------------------------------------------------------------------
# Session Retrieval
# ---------------------------------------------------------------------------

async def list_sessions(session: AsyncSession, user_id: str, workspace_id: str | None = None) -> list[dict]:
    """List sessions for a user, optionally filtered by workspace. Most recent first."""
    query = (
        "SELECT id, workspace_id, user_id, status, messages, proposal_id, created_at"
        " FROM generator.generation_sessions"
        " WHERE user_id = :uid"
    )
    params: dict = {"uid": user_id}
    if workspace_id:
        query += " AND workspace_id = :wid"
        params["wid"] = workspace_id
    query += " ORDER BY created_at DESC LIMIT 20"

    result = await session.execute(text(query), params)
    items = []
    for row in result.mappings():
        messages = row["messages"] if isinstance(row["messages"], list) else json.loads(row["messages"])
        items.append({
            "id": str(row["id"]), "workspace_id": str(row["workspace_id"]),
            "user_id": str(row["user_id"]), "status": row["status"],
            "messages": messages,
            "proposal_id": str(row["proposal_id"]) if row["proposal_id"] else None,
            "created_at": row["created_at"],
        })
    return items


async def get_session(session: AsyncSession, session_id: str) -> dict | None:
    """Retrieve a generation session by ID."""
    result = await session.execute(
        text(
            "SELECT id, workspace_id, user_id, status, messages, proposal_id, created_at"
            " FROM generator.generation_sessions WHERE id = :id"
        ),
        {"id": session_id},
    )
    row = result.mappings().first()
    if not row:
        return None
    messages = row["messages"] if isinstance(row["messages"], list) else json.loads(row["messages"])
    return {
        "id": str(row["id"]), "workspace_id": str(row["workspace_id"]),
        "user_id": str(row["user_id"]), "status": row["status"],
        "messages": messages,
        "proposal_id": str(row["proposal_id"]) if row["proposal_id"] else None,
        "created_at": row["created_at"],
    }
