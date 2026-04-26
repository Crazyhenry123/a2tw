"""Tool belts for expert_engine personas.

The proposal-authoring persona continues to use ``app.services.agent_tools``
(the legacy module) unchanged — that is the catalog-read belt.

This directory introduces the new belt for the package-repair
persona in Phase 5.1:

    from app.services.expert_engine.tools.package_write import ...

Keeping the two belts in separate modules means:
  - The proposal-authoring persona never gets accidental write tools.
  - Phase 5 tool surface is the diff of ``package_write.py`` alone.
"""
