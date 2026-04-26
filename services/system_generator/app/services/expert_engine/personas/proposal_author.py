"""Proposal-authoring persona — thin wrapper over the legacy engine.

Phase 5.0 intent: give proposal authoring a named module path
(``expert_engine.personas.proposal_author``) without changing any
behavior. All call-throughs hit the existing ``expert_agent_engine``
module so the byte-identical regression check passes.

When a future phase moves session/message state management out of
the legacy module, this wrapper gets updated in one place and
routers never notice.
"""

from __future__ import annotations

from typing import Any, AsyncIterator

from app.services import expert_agent_engine as _legacy


async def list_sessions(session, user_id: str, workspace_id: str | None = None) -> list[dict]:
    return await _legacy.list_sessions(session, user_id, workspace_id=workspace_id)


async def create_session(*args: Any, **kwargs: Any) -> Any:
    return await _legacy.create_session(*args, **kwargs)


async def get_session(session, session_id: str) -> dict | None:
    return await _legacy.get_session(session, session_id)


async def send_message(*args: Any, **kwargs: Any) -> Any:
    return await _legacy.send_message(*args, **kwargs)


def stream_message(*args: Any, **kwargs: Any) -> AsyncIterator[Any]:
    return _legacy.stream_message(*args, **kwargs)
