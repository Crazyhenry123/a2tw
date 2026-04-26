"""Persona registry.

Each persona module exposes a small public surface used by routers
and tests. We deliberately keep the two public names short and
task-named (``proposal_author``, ``package_repair``) so callers read
as intent: ``proposal_author.run(...)`` is authoring a proposal;
``package_repair.run(...)`` is repairing a built package.
"""

from app.services.expert_engine.personas import package_repair, proposal_author

__all__ = ["proposal_author", "package_repair"]
