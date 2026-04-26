"""expert_engine — shared agent runtime + task-specific personas.

The legacy module ``app.services.expert_agent_engine`` remains the
source of truth for the session/message/streaming flow that powers
proposal authoring today. This package is a Phase-5 addition that
gives us named personas on top of the same runtime:

    from app.services.expert_engine.personas import proposal_author
    from app.services.expert_engine.personas import package_repair

Both personas share the underlying ``expert_agent_engine`` runtime,
so any improvements to prompt caching, memory, budget tracking, or
tool-invocation loops flow to both automatically. The split is
policy: each persona has its own system prompt, tool belt, and
budget — proposal authoring remains expansive, package repair is
constrained.

Phase 5.0 scope: shell + re-exports only. Phase 5.1 populates
``package_repair``'s tool belt. Phase 5.2 fills its prompt + loop.
"""

from app.services.expert_engine.personas import proposal_author, package_repair

__all__ = ["proposal_author", "package_repair"]
