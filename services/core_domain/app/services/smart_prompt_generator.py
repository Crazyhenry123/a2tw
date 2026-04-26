"""Smart system prompt generator for agents."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_PROMPT_TEMPLATE = (
    "You are a {role_type} AI assistant working in the {department} department. "
    "Your name is {agent_name}. "
    "Your capabilities include: {skill_descriptions}. "
    "Always respond in {output_format} format."
)


def generate_system_prompt(
    role_type: str,
    agent_name: str,
    department: str = "general",
    skill_descriptions: str = "general task execution",
    output_format: str = "text",
) -> str:
    """Generate a system prompt from template variables."""
    return _PROMPT_TEMPLATE.format(
        role_type=role_type.replace("_", " ").title(),
        department=department,
        agent_name=agent_name,
        skill_descriptions=skill_descriptions,
        output_format=output_format,
    )
